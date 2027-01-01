"""Transfer is based on past paired measurements, never the new world's parameters."""

import copy
import hashlib
import json
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch

from monobow.adapt import retrieve
from monobow.explore import length
from monobow.memory import SkillBank
from monobow.rehearsal import pregrip
from monobow.selective import choose, measurements, retrieve_policy, select
from monobow.transfer import gesture
from tools.field_audit import run
from tools.field_report import NOTES
from tools.selection_fit import fit
from tools.selection_report import differences, verify_take

ROOT = Path(__file__).resolve().parents[1] / "evidence"


def load(name):
    return json.loads((ROOT / f"{name}.json").read_text())


class SelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = load("selection-policy")
        cls.bank = SkillBank.learn(load("recital"))
        cls.stations = cls.bank.data["stations"]
        cls.plan = retrieve(load("adaptation-profile"), NOTES, cls.bank, 0.179)
        cls.probes = load("adaptation")["cases"][0]["probes"]

    def test_derive_from_prior_only(self):
        profile = (ROOT / "adaptation-profile.json").read_bytes()
        raw = (ROOT / "adaptation.json").read_bytes()
        built = fit(profile, raw, load("recital"))
        self.assertEqual(json.loads(json.dumps(built)), self.policy)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), self.policy["pairs_sha256"])
        self.assertEqual(len(retrieve_policy(built)), len(NOTES))
        self.assertFalse(set(built["development"]) & set(range(55000, 55006)))
        for record in built["entries"]:
            self.assertFalse({"bar", "index", "seed", "world", "next"} & record.keys())
            for o in record["observations"]:
                self.assertEqual(
                    set(o), {"probe", "cal", "raw", "repair", "moved", "bridge"}
                )

    def test_unreliable_measurements_have_no_influence(self):
        p = copy.deepcopy(self.probes)
        for q in p:
            q["used"] = False
        run_a = select(self.policy, self.plan, NOTES, p, self.stations)
        for q in p:
            q.update(cents=800, stable=0, measured_hz=0, fundamental=1)
        self.assertEqual(run_a, select(self.policy, self.plan, NOTES, p, self.stations))
        self.assertEqual([q.stop for q in run_a[0]], [b.stop for b in self.plan])
        with self.assertRaises(ValueError):
            measurements(dict(p[0], used=True))

    def test_order_independent_and_bounded(self):
        policy = copy.deepcopy(self.policy)
        policy["entries"].reverse()
        a = select(self.policy, self.plan, NOTES, self.probes, self.stations)
        self.assertEqual(
            a, select(policy, self.plan, NOTES, self.probes[::-1], self.stations)
        )
        for b, x, choices, d in zip(self.plan, *a, strict=True):
            self.assertEqual(d["support"], 6)
            for u in [x, *choices]:
                self.assertEqual(
                    (u.direction, u.angle, u.duration, u.finger, u.depth),
                    (b.direction, b.angle, b.duration, b.finger, b.depth),
                )
                self.assertAlmostEqual(
                    length(b) * b.stroke.speed, length(u) * u.stroke.speed
                )
                self.assertLessEqual(u.stroke.load, 0.285)
                self.assertGreaterEqual(u.stroke.load, 0.05)
            self.assertNotIn(x, choices)
        with self.assertRaises(ValueError):
            select(
                policy,
                self.plan,
                NOTES,
                self.probes[1:] + self.probes[-1:],
                self.stations,
            )
        policy["entries"].append(policy["entries"][0])
        with self.assertRaises(ValueError):
            retrieve_policy(policy)

    def test_peer_votes_and_independent_grip_veto(self):
        b = self.plan[0]
        p = next(q for q in self.probes if q["angle"] == b.angle)
        # An isolated win is not enough to replace a stroke.
        o = dict(raw="ok", cal="tone", moved=True, probe=None, repair=None, bridge=None)
        history = dict(observations=[dict(o, repair=0.085), o, o])
        chosen, reserves, d = choose(b, NOTES[0], p, self.stations, history)
        self.assertEqual(chosen, b)
        self.assertEqual(d["pitch"], "retain")
        self.assertTrue(any(q.stroke.load == 0.085 for q in reserves))
        bad = dict(o, raw="grip", cal="tone", repair=0.085)
        chosen, _, d = choose(
            b, NOTES[0], p, self.stations, dict(observations=[bad, bad, o])
        )
        self.assertEqual(d["stroke"], "crossing")
        self.assertGreater(chosen.roll_scale, 1)
        self.assertEqual(chosen.stroke.load, 0.085)

    def test_similarity_changes_decision_without_access_to_future_results(self):
        b = self.plan[0]
        p = next(q for q in self.probes if q["angle"] == b.angle)
        negative = dict(
            raw="ok",
            cal="tone",
            moved=True,
            probe=(-5, 0.5, 1),
            repair=None,
            bridge=None,
        )
        positive = dict(negative, raw="tone", cal="ok", probe=(5, 0.5, 1))
        h = dict(observations=[positive, negative])
        outcomes = [
            choose(
                b,
                NOTES[0],
                dict(p, cents=c, fundamental=0.5, stable=1),
                self.stations,
                h,
            )[2]["pitch"]
            for c in (-5, 5)
        ]
        self.assertEqual(outcomes, ["retain", "apply"])

    def test_reject_leakage_and_bad_training_pairs(self):
        for seed in (53000, 54001):
            with self.assertRaisesRegex(ValueError, "unseen|development"):
                run(
                    seed,
                    lesson=ROOT / "recital.json",
                    out=None,
                    mode="selective",
                    profile=ROOT / "adaptation-profile.json",
                    policy=ROOT / "selection-policy.json",
                )
        pairs = load("adaptation")
        pairs["cases"][0]["refine"]["passed"] = False
        with self.assertRaisesRegex(ValueError, "certified"):
            fit(
                (ROOT / "adaptation-profile.json").read_bytes(),
                json.dumps(pairs).encode(),
                load("recital"),
            )

    def test_cannot_present_rehearsal_as_first_take(self):
        fake = dict(
            mode="selective", rows=[], error="stopped", passed=False, practice=[]
        )
        with self.assertRaisesRegex(ValueError, "rehearsal"):
            verify_take(fake, None, None, [], None)
        old = dict(played=0, failed={}, passed=False, tries=[32])
        new = dict(played=0, failed={}, passed=True, tries=[4])
        self.assertIsNone(differences(old, new)["attempt_delta"])
        self.assertEqual(differences(dict(old, passed=True), new)["attempt_delta"], -28)


class PregripTests(unittest.TestCase):
    def test_reuse_the_same_verified_incoming_state_after_audio_failure(self):
        class Fork:
            x = 0.0
            travel_limit = 0.179
            state = 0

            def fork(self):
                return copy.copy(self)

        b = gesture(next(r["bow"] for r in load("recital")["rows"] if r["run"]))
        prior = replace(b, squeeze=4.8, balance=0)
        reserve = replace(b, stroke=replace(b.stroke, load=0.08))
        visits = []

        def evaluate(rig, q, n, *args, **kwargs):
            visits.append(rig.state)
            rig.state += 1
            passed = len(visits) != 2
            return (
                dict(
                    passed=passed,
                    grip=True,
                    peak_N=0.4,
                    audio=dict(passed=passed, timing=True),
                ),
                None,
                None,
            )

        with (
            patch("monobow.rehearsal.measure", side_effect=evaluate),
            patch("monobow.rehearsal.verify_contacts"),
        ):
            prev = [dict(bow=asdict(prior))]
            cur = [dict(bow=asdict(b))]
            mid, end, lead, tail = pregrip(
                Fork(),
                prior,
                b,
                NOTES[:2],
                None,
                prev,
                cur,
                3,
                balanced=True,
                reserves=[reserve],
            )
            self.assertEqual(visits, [0, 1, 1])
            self.assertEqual((mid.state, end.state), (1, 2))
            self.assertEqual(lead, gesture(prev[-1]["bow"]))
            self.assertEqual(tail, reserve)
            self.assertEqual(len(cur), 3)
            self.assertEqual(cur[-1]["rule"], "reserve after pregrip")
            visits.clear()
            prev = [dict(bow=asdict(prior))]
            cur = [dict(bow=asdict(b))]
            self.assertIsNone(
                pregrip(
                    Fork(),
                    prior,
                    b,
                    NOTES[:2],
                    None,
                    prev,
                    cur,
                    2,
                    balanced=True,
                    reserves=[reserve],
                )
            )
            self.assertEqual(len(cur), 2)
            self.assertEqual(gesture(prev[-1]["bow"]), prior)
