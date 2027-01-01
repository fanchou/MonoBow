"""No access to future sound, revised pressure gates or extra bow travel."""

import json
import unittest
from dataclasses import replace

from monobow.fundamental import Fundamental, approach, choose_risk
from monobow.landing import land
from monobow.listener import GATES
from monobow.physics import smooth
from monobow.transfer import gesture
from tools.field_audit import run
from tools.fundamental_fit import BASE, MODEL, NOTES, POLICY, SEEDS, TRAIN, fit
from tools.fundamental_report import Check, runs


def sample(f=0.62, pad=0.5):
    return dict(
        audio=dict(fundamental=f, stable=1, p95=1),
        grip=True,
        unloaded=0,
        slip_mm=0.8,
        load_N=pad,
        peak_N=0.2,
        passed=True,
    )


def distance(b):
    return (
        b.stroke.speed
        * sum(
            smooth((k / 1000 - b.onset) / b.stroke.attack)
            * smooth((b.duration - k / 1000 - b.cutoff) / 0.106)
            for k in range(round(b.duration * 1000))
        )
        / 1000
    )


class FundamentalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = json.loads(MODEL.read_bytes())
        cls.phrase = json.loads(POLICY.read_bytes())
        data = json.loads((BASE / "recital.json").read_bytes())
        cls.plan = [gesture(r["bow"]) for r in data["rows"] if r["run"]]

    def setUp(self):
        self.player = Fundamental(self.phrase, self.model)

    def test_rebuild_model(self):
        self.assertEqual(self.model, fit(TRAIN))
        self.assertTrue(set(SEEDS) <= set(self.model["development"]))
        self.assertTrue(set(range(67000, 67006)) <= set(self.model["development"]))

    def test_unchanged_requirements(self):
        with self.assertRaises(ValueError):
            Fundamental(
                self.phrase, dict(self.model, gate=dict(GATES, stable_min=0.94))
            )

    def test_forbid_development_seed(self):
        with self.assertRaisesRegex(ValueError, "leakage"):
            run(
                SEEDS[0],
                lesson=BASE / "recital.json",
                out=BASE,
                mode="debut",
                clear_rack=True,
                profile=BASE / "adaptation-profile.json",
                policy=BASE / "selection-policy.json",
                tone=BASE / "resonance-policy.json",
                debut=BASE / "debut-revised.json",
                phrase=POLICY,
                traction=BASE / "traction-policy.json",
                settle=True,
                coordination=MODEL,
            )

    def test_numerical_travel(self):
        for b in self.plan:
            base = distance(b)
            for code in range(1, 9):
                after = approach(b, code)
                self.assertEqual(
                    (b.stop, b.finger, b.direction, b.duration, b.angle),
                    (
                        after.stop,
                        after.finger,
                        after.direction,
                        after.duration,
                        after.angle,
                    ),
                )
                self.assertAlmostEqual(distance(after), base, places=11)

    def test_clocks_with_fractional_cutoff(self):
        b = replace(self.plan[0], duration=0.5, cutoff=0.0376, onset=0.1338)
        for k in range(16):
            self.assertAlmostEqual(distance(land(b, k)), distance(b), places=11)

    def test_reject_bad_codes(self):
        for code in (True, -1, 9, 1.5):
            with self.assertRaises(ValueError):
                approach(self.plan[0], code)

    def test_avoid_unmeasured_action(self):
        self.assertEqual(self.player.choose(NOTES[:3], self.plan[:3])[0], self.plan[0])

    def test_previous_grip_loss(self):
        self.player.observe(sample(pad=0))
        self.assertEqual(
            self.player.choose(NOTES[1:4], self.plan[1:4])[1]["reason"], "grip"
        )

    def test_window(self):
        for i in range(8):
            self.player.observe(sample(f=i / 10))
        self.assertEqual([x[2] for x in self.player.history], [0.5, 0.6, 0.7])

    def test_nonfinite(self):
        with self.assertRaises(ValueError):
            self.player.observe(sample(float("nan")))

    def test_no_backfill_from_future(self):
        self.player.observe(sample())
        start = self.player.choose(NOTES[1:4], self.plan[1:4])
        self.assertEqual(start, self.player.choose(NOTES[1:], self.plan[1:]))

    def test_count_spread(self):
        v = runs([False, True, True, False, False, True, False, True, True, False])
        self.assertEqual(v["isolated"], [1, 10])
        self.assertEqual(v["cascade_starts"], [4, 5])
        self.assertEqual(v["triples"], 0)

    def test_empty_and_single(self):
        self.assertEqual(runs([])["isolated"], [])
        self.assertEqual(runs([False])["isolated"], [1])
        self.assertEqual(runs([True] * 94)["triples"], 92)

    def test_downstream_cost(self):
        opts = [
            dict(code=k, pooled=0, samples=[[[], [1, 0.6, 1, n]]] * 4)
            for k, n in ((1, 1), (2, 0))
        ]
        self.assertEqual(choose_risk([], opts)[0], 2)

    def test_signal_conditioning(self):
        for col, flag in ((1, "sound"), (4, "touch")):
            a = [1, 0.6, 1, 0.7, 0.8, 0.2]
            b = a.copy()
            b[col] = 0.1
            x, y = [[a], [1, 0.6, 1, 0]], [[b], [1, 0.6, 1, 1]]
            z, q = [[a], [1, 0.6, 1, 1]], [[b], [1, 0.6, 1, 0]]
            opts = [
                dict(code=1, pooled=0, samples=[x, y] * 2),
                dict(code=2, pooled=0, samples=[z, q] * 2),
            ]
            self.assertEqual(choose_risk([b], opts)[0], 2)
            self.assertEqual(choose_risk([b], opts, **{flag: False})[0], 1)

    def test_replay_forged_decision(self):
        with self.assertRaisesRegex(ValueError, "sensor history"):
            Check().replay([dict(phrase={})], self.plan, self.phrase)


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tools.recovery_fit import REVISED

        cls.policy = json.loads(REVISED.read_bytes())
        cls.phrase = json.loads(POLICY.read_bytes())
        cls.b = next(
            gesture(r["bow"])
            for r in json.loads((BASE / "recital.json").read_bytes())["rows"]
            if r["run"]
        )

    def test_match_revised_policy(self):
        from tools.recovery_fit import revised

        self.assertEqual(revised(), self.policy)
        self.assertTrue(set(range(69000, 69008)) <= set(self.policy["development"]))
        self.assertFalse(set(range(70000, 70008)) & set(self.policy["development"]))
        self.assertTrue(all(g["hits"] == 8 for g in self.policy["holds"]))

    def test_hand_guard(self):
        from monobow.reserve import recovery

        r = self.policy["rules"]
        self.assertTrue(recovery(r, [-0.12, 1, 0.057, 0.21, 0.2, 1.0, False]))
        self.assertFalse(recovery(r, [-0.12, 1, 0.057, 0.21, 0.2, 1.7, False]))
        self.assertFalse(recovery(r, [-0.12, 1, 0.057, 0.34, 0.1, 1.0, False]))
        self.assertFalse(recovery(r, [-0.12, 1, 0.057, 0.65, 0.57, 1.0, False]))

    def test_cannot_move_start_time(self):
        from monobow.reserve import Secured

        with self.assertRaises(ValueError):
            Secured(self.phrase, dict(self.policy, when=180))

    def test_bounds_and_prefix(self):
        from monobow.sustain import OPTIONS, WHEN, SustainMonitor
        from monobow.traction import TractionMonitor

        a = SustainMonitor(440, 0.002, {}, guard=True, policy=None)
        base = TractionMonitor(440, 0.002, {}, guard=True, policy=None)
        base.start(self.b)
        for recipe in OPTIONS:
            a.start(self.b)
            a.recovery = recipe
            for k in range(1000):
                x = a.control(k, 0.12, 0.18)
                y = base.control(k, 0.12, 0.18)
                self.assertEqual(x[1:], y[1:])
                self.assertTrue(0.01999 <= x[0] <= 0.255)
                for dist in (0.025, 0.085):
                    self.assertTrue(0.025 <= a.bridge(k, dist) <= 0.085)
                if k <= WHEN:
                    self.assertEqual(x, y)
                    self.assertEqual(a.bridge(k, 0.051), 0.051)
            self.assertEqual(a.bridge(999, 0.051), 0.051)

    def test_brace_bounds(self):
        from monobow.reserve import PROFILES, supported

        for j in range(1, len(PROFILES) + 1):
            b = supported(self.b, j)
            self.assertTrue(3.6 <= b.squeeze <= 6)
            self.assertTrue(-0.07 <= b.balance <= 0.07)
            self.assertTrue(1 <= b.roll_scale <= 1.2)
            self.assertEqual(b.stroke, self.b.stroke)
        with self.assertRaises(ValueError):
            supported(self.b, 9)

    def test_matched_interventions(self):
        from tools.recovery_fit import BRANCHES

        studies = json.loads(BRANCHES.read_bytes())
        rows = [r for s in studies for r in s["comparisons"]]
        self.assertEqual(len(rows), 135)
        self.assertTrue(
            all(
                len(r["effects"]) == 6 and len(bytes.fromhex(r["hash"])) == 32
                for r in rows
            )
        )
        self.assertTrue(all(r["losses"] * 2 <= r["wins"] for r in self.policy["rules"]))
