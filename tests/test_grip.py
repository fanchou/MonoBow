"""Contact-driven bow, impulse response and transfer controls."""

import json
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from monobow.explore import Station
from monobow.grip import GRIP_CONTROL, GRIP_Q, START, GripViolin
from monobow.melody import pcm
from monobow.ode import audit
from monobow.recoil import attach, impact
from monobow.solo import read_score
from monobow.transfer import Apprentice, feedback, gesture, skills

ROOT = Path(__file__).resolve().parents[1]


def lesson(slug):
    return json.loads((ROOT / f"evidence/{slug}.json").read_text(encoding="utf8"))


class GraspTests(unittest.TestCase):
    def test_opposition_requires_contact(self):
        rig = GripViolin()
        m = rig.m
        self.assertEqual((m.nq, m.nu, m.neq, rig.d.ne), (59, 49, 1, 6))
        self.assertEqual(m.site(m.eq_obj1id[0]).name, "neck_end")
        self.assertTrue(m.actuator_forcelimited[GRIP_CONTROL].all())
        np.testing.assert_array_equal(
            m.actuator_trnid[GRIP_CONTROL, 0], np.arange(m.nq)[GRIP_Q]
        )
        self.assertTrue((rig.pressures > 0).all())
        data = lesson("grip")
        old, chosen = data["rows"][:2]
        note = read_score(data["score"])[0]
        g = gesture(chosen["bow"])
        previous = gesture(old["bow"])
        self.assertEqual(
            replace(g, squeeze=previous.squeeze, balance=previous.balance), previous
        )
        old_wave, _ = rig.fork().play(previous)
        self.assertFalse(feedback(pcm(old_wave), note)[0]["passed"])
        with self.assertRaisesRegex(ValueError, "Unsafe grip"):
            rig.play(replace(g, squeeze=7))
        held = rig.fork()
        w, tr = held.play(g)
        self.assertTrue(held.valid_grip())
        self.assertTrue(feedback(pcm(w), note)[0]["passed"])
        self.assertEqual(held.count, 4000)
        self.assertEqual(tr.shape[1], len(data["hand_fields"]) + 10)
        self.assertTrue((np.ptp(tr[:, START : START + 10], axis=0) > 0).all())
        np.testing.assert_allclose(tr[-1, START + 10 : START + 15], held.pressures)
        # Break only the fingers' actuator commands. Guide and wrist drives
        # still run, so a hidden weld or a visual-only grip would be detected.
        released = rig.fork()

        def open_hand(load):
            released.d.ctrl[GRIP_CONTROL] = -0.04

        released.set_grip = open_hand
        w2, _ = released.play(g)
        self.assertFalse(released.valid_grip())
        self.assertEqual(released.min_opposition, 0)
        self.assertGreater(np.max(np.abs(w - w2)), 0.001)
        self.assertEqual(rig.d.time, 0)

    def test_veto_and_retuning_after_recalibration(self):
        data = lesson("grip")
        note = read_score(data["score"])[0]
        original = gesture(data["rows"][0]["bow"])
        good = data["rows"][1]["audio"]
        stations = [Station(**s) for s in data["stations"]]
        player = Apprentice(stations, 17, 1.0, skills(lesson("dual-v2")))
        # A high audio grade alone cannot admit a mechanically unsafe stroke.
        self.assertIsNone(player.select(note, lambda g, rule: (good, False), 2))
        self.assertEqual(player.x, 0.0)
        self.assertFalse(player.cache)
        self.assertIsNone(player.last)
        self.assertNotIn(original.angle, [s.angle for s in stations])
        corrected = player.tune(original, {**good, "cents": 12.0})
        self.assertLess(corrected.shift, original.shift)

    def test_impact_is_causal(self):
        still = impact(0.0)
        self.assertAlmostEqual(still["impulse_Ns"], 0, places=12)
        self.assertFalse(np.any(still["angles"]))
        normal = impact(8.5)
        fast = impact(8.5 * 36 / 33)
        self.assertGreater(fast["impulse_Ns"], normal["impulse_Ns"])
        self.assertGreater(normal["compression_m"], 0)
        for trace in (normal, fast):
            d = np.rad2deg(trace["angles"])
            self.assertEqual(d.shape, (61, 2))
            np.testing.assert_array_equal(d[0], [0, 0])
            self.assertLess(d[7, 1], -6)
            self.assertGreater(d[25, 1], 0)
            self.assertLess(np.abs(d[-1]).max(), 0.01)
        with self.assertRaisesRegex(ValueError, "impact clock"):
            attach(
                {
                    "rows": [
                        {
                            "audio": {"passed": True},
                            "event": {"impact": 50, "ready": 110},
                        }
                    ]
                }
            )

    def test_no_score_or_rehearsal_state_in_memory(self):
        data = lesson("grip")
        actions = skills(data)
        self.assertGreater(len(actions), 0)
        self.assertTrue(all(set(a) == {"hz", "score", "bow"} for a in actions))
        self.assertEqual(
            skills({**data, "rows": [r for r in data["rows"][::-1] if r["run"]]}),
            actions,
        )
        with self.assertRaises(ValueError):
            skills({**data, "passed": False})
        with self.assertRaisesRegex(ValueError, "Incomplete recital"):
            skills({**data, "rows": data["rows"][:-1]})
        self.assertEqual(lesson("intervals-warm")["transfer_size"], len(actions))


class PerformanceTests(unittest.TestCase):
    def test_regrade_frozen_recordings(self):
        for slug, count in (
            ("grip", 94),
            ("intervals-cold", 16),
            ("intervals-warm", 16),
        ):
            with self.subTest(slug=slug):
                data = lesson(slug)
                self.assertTrue(data["passed"])
                notes = read_score(data["score"])
                reports = audit(ROOT / f"docs/media/{slug}.wav", notes)
                recital = [r for r in data["rows"] if r["run"]]
                selected = [r for r in data["rows"] if r.get("selected")]
                self.assertEqual([r["index"] for r in selected], list(range(count)))
                self.assertEqual(
                    [r["bow"] for r in selected], [r["bow"] for r in recital]
                )
                self.assertEqual(reports, [r["audio"] for r in recital])
                self.assertTrue(all(a["passed"] for a in reports))
                self.assertTrue(
                    all(
                        r["grip_ok"]
                        and r["audio"]["passed"]
                        and r["review_peak_N"] <= 1
                        for r in selected
                    )
                )
                self.assertTrue(
                    all(
                        ("impact" in r["event"]) != r["audio"]["passed"]
                        for r in data["rows"]
                    )
                )
                self.assertEqual(
                    data["safety"]["substeps"], sum(n.duration for n in notes) * 4000
                )
                self.assertLessEqual(
                    max(data["safety"]["peak_overlap_m"].values()), 0.000060
                )
                self.assertGreater(data["safety"]["peak_overlap_m"]["grip"], 0)
                self.assertEqual(data["arm_safety"]["above_1N"], 0)
                safety = data["grip_safety"]
                self.assertFalse(safety["right_weld"])
                self.assertGreater(safety["min_opposition_N"], 0)
                self.assertLess(max(safety["peak_digit_N"]), 12)
                self.assertLess(safety["max_mount_drift_m"], 0.002)
                if count == 94:
                    self.assertEqual({r["hand"]["wire"] for r in recital}, set("GDAE"))

    def test_matching_transfer_controls(self):
        cold, warm = lesson("intervals-cold"), lesson("intervals-warm")
        for field in (
            "score",
            "seed",
            "limit",
            "gate",
            "probes",
            "stations",
            "physics_hz",
            "hand_geometry",
        ):
            self.assertEqual(cold[field], warm[field])
        self.assertEqual(cold["transfer_size"], 0)
        source = {n["name"] for n in lesson("grip")["notes"]}
        self.assertNotIn("B4", source)
        self.assertIn("B4", {n["name"] for n in warm["notes"]})
        self.assertLess(len(warm["rows"]), len(cold["rows"]))

    def test_mesh_and_clock(self):
        d = lesson("grip")
        report = lesson("grip-geometry")
        self.assertEqual(report["frames"], d["frames"])
        self.assertFalse(report["intersections"])
        self.assertFalse(any(k.startswith("floor-") for k in report["ranges"]))
        self.assertIn("gripHingeDeg", report["ranges"])
        failures = sum("impact" in r["event"] for r in d["rows"])
        self.assertGreater(failures, 0)
        for count in report["feedback"].values():
            self.assertEqual(count, failures)
        for phase in ("recoil", "practice", "recital"):
            self.assertGreater(report["clearanceMm"][phase]["bow"]["min"], 0)
