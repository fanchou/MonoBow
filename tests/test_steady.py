"""Full-rate pad checks plus score-independent gesture recovery."""

import unittest
from dataclasses import asdict, replace

from monobow.explore import Station
from monobow.grip import START
from monobow.ode import audit
from monobow.solo import read_score
from monobow.steady import SteadyBow, recover
from monobow.transfer import Apprentice, gesture, skills
from tests.test_freebow import ROOT, result


class SteadyTests(unittest.TestCase):
    def test_contact_can_fail_between_viewer_samples(self):
        from unittest.mock import patch

        from monobow.grip import GripViolin

        rig = SteadyBow()
        good = next(r for r in result()["rows"] if r["run"])
        normal = GripViolin.inspect

        def missed_pad(self, row, wrench):
            force = normal(self, row, wrench)
            if self.count == 17:
                self.pressures[2] = 0
            return force

        # Only the intermediate sensor sample is perturbed. The integrated
        # forces, score and 1 kHz trace are unchanged.
        with patch.object(GripViolin, "inspect", missed_pad):
            _, t = rig.play(gesture(good["bow"]))
        self.assertGreater(t[:, START + 10 : START + 15].min(), 0)
        self.assertGreater(rig.min_opposition, 0)
        self.assertEqual(rig.unloaded, 1)
        self.assertEqual(rig.pad_steps, 4000)
        self.assertFalse(rig.valid_grip())
        self.assertFalse(rig.certified)

    def test_recovery_and_budget(self):
        d = result()
        note = read_score(d["score"])[0]
        good = next(r["audio"] for r in d["rows"] if r.get("selected"))

        def retry(limit):
            player = Apprentice(
                [Station(**s) for s in d["stations"]], 17, 1.0, skills(d)
            )
            player.require_pads = True
            attempts = []

            def check(g, label):
                attempts.append(g)
                return good, getattr(g, "brace", 0) > 0

            return player.select(note, check, limit), attempts

        winner, attempts = retry(1)
        self.assertIsNone(winner)
        self.assertEqual(len(attempts), 1)
        winner, attempts = retry(2)
        self.assertEqual(winner, 1)
        self.assertEqual(len(attempts), 2)
        self.assertGreater(attempts[1].brace, 0)
        self.assertEqual(gesture(asdict(attempts[1])), attempts[1])

    def test_commanded_grasp_and_release(self):
        rig = SteadyBow()
        g = gesture(next(r["bow"] for r in result()["rows"] if r["run"]))
        a = next(recover(g, None))
        with self.assertRaises(ValueError):
            rig.play(replace(a, brace=2.0))
        actual = []
        servo = rig.set_grip

        def capture(load):
            actual.append((load, rig.balance))
            servo(load)

        rig.set_grip = capture
        rig.play(a)
        self.assertLessEqual(max(force for force, _ in actual), 6.0)
        self.assertGreater(max(force for force, _ in actual), g.squeeze)
        self.assertEqual(actual[-1], (g.squeeze, g.balance))
        self.assertTrue(all(abs(b) <= 0.07 for _, b in actual))
        self.assertEqual(rig.m.neq, 1)
        self.assertEqual(rig.pad_steps, 4000)
        self.assertFalse(rig.d.xfrc_applied.any())

    def test_complete_recital(self):
        source = result()
        d = result("steady")
        self.assertEqual(d["gate"], source["gate"])
        self.assertEqual(d["score"], source["score"])
        self.assertEqual(d["limit"], source["limit"])
        self.assertEqual(d["seed"], source["seed"])
        self.assertTrue(d["passed"])
        self.assertFalse(d["free_safety"]["actuated"])
        self.assertEqual(d["safety"]["limit_m"], source["safety"]["limit_m"])
        self.assertLess(
            max(d["safety"]["peak_overlap_m"].values()), d["safety"]["limit_m"]
        )
        self.assertLessEqual(d["arm_safety"]["peak_bow_N"], 1.0)
        self.assertLess(max(d["grip_safety"]["peak_digit_N"]), 12.0)
        p = d["pad_safety"]
        self.assertEqual((p["steps"], p["hz"]), (384000, 4000))
        self.assertGreater(min(p["min_digit_N"]), 0)
        self.assertGreater(p["braced"], 0)
        self.assertLess(p["max_drift_m"], source["grip_safety"]["max_mount_drift_m"])
        rows = [r for r in d["rows"] if r["run"]]
        selected = [r for r in d["rows"] if r.get("selected")]
        self.assertEqual(len(rows), 94)
        self.assertEqual({r["hand"]["wire"] for r in rows}, set("GDAE"))
        self.assertEqual([r["bow"] for r in rows], [r["bow"] for r in selected])
        self.assertTrue(
            all(r["grip_ok"] and r["unloaded_steps"] == 0 for r in selected)
        )
        self.assertAlmostEqual(
            min(r["min_pad_N"] for r in selected), min(p["min_digit_N"])
        )
        self.assertAlmostEqual(
            max(r["peak_slip_mm"] for r in selected), 1000 * p["max_drift_m"]
        )
        wav = ROOT / "docs/media/steady.wav"
        self.assertEqual(audit(wav, read_score(d["score"])), [r["audio"] for r in rows])
        self.assertEqual(sum(r["audio"]["hits"] for r in rows), 2546)
        rejected = [
            r for r in d["rows"] if r.get("unloaded_steps") and r["audio"]["passed"]
        ]
        self.assertTrue(rejected)
        self.assertTrue(
            all(
                not r["selected"] and r["event"].get("impact") is None for r in rejected
            )
        )
        self.assertTrue(
            all(
                (r["event"].get("impact") is not None) == (not r["audio"]["passed"])
                for r in d["rows"]
            )
        )

    def test_practice_clip_uses_events_and_replays_same_passage(self):
        from tools.dashboard_film import shots

        lesson = result("steady")
        rows = lesson["rows"]
        (start, lead, _), (crossing, duration, camera), (recital, _, _) = shots(
            lesson, 20
        )
        self.assertAlmostEqual(start + lead, crossing)
        first, retry, replay = [
            next(i for i, r in enumerate(rows) if r["start"] == round(t * 60))
            for t in (start, crossing, recital)
        ]
        self.assertIsNotNone(rows[first]["event"].get("impact"))
        self.assertEqual(camera, 7)
        self.assertGreater(rows[retry]["unloaded_steps"], 0)
        self.assertTrue(rows[retry]["audio"]["passed"])
        self.assertTrue(rows[retry + 1]["selected"])
        self.assertEqual(rows[retry + 2]["start"], round((crossing + duration) * 60))
        self.assertTrue(rows[replay]["run"])
        self.assertEqual(rows[replay]["index"], rows[retry - 1]["index"])
        self.assertEqual(rows[replay + 1]["bow"], rows[retry + 1]["bow"])
        # No retry footage may be fabricated for a clean lesson.
        for row in rows:
            row["event"] = {}
        self.assertEqual(sum(d for _, d, _ in shots(lesson, 20, True)), 96)

    def test_baseline_unloaded_steps(self):
        baseline = result("free-pads")
        self.assertEqual(baseline["steps"], result()["safety"]["substeps"])
        self.assertEqual(baseline["matched_pcm"], 96 * 24000)
        self.assertEqual(baseline["unloaded_steps"], len(baseline["events"]))
        self.assertEqual(
            {e["note"] for e in baseline["events"]}, {27, 33, 59, 62, 63, 80}
        )
        self.assertTrue(all(e["unloaded_digits"] for e in baseline["events"]))

    def test_mesh(self):
        mesh = result("steady-geometry")
        d = result("steady")
        self.assertEqual(mesh["frames"], d["frames"])
        self.assertFalse(mesh["intersections"])
        self.assertGreater(mesh["ranges"]["bowElbowDeg"]["min"], 0)
        self.assertGreater(mesh["ranges"]["neckElbowDeg"]["min"], 0)
        self.assertLess(mesh["ranges"]["graspConnectionMm"]["max"], 0.25)
        self.assertFalse(any(k.startswith("floor-") for k in mesh["ranges"]))
        errors = sum(not r["audio"]["passed"] for r in d["rows"])
        self.assertTrue(all(n == errors for n in mesh["feedback"].values()))
