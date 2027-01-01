"""A real range observation and pad feedback must precede a learned lift."""

import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

import mujoco as mj
import numpy as np

from monobow.acquire import SPAN, propose
from monobow.depth import EYE, FROG_TOP, NotFound, locate
from monobow.explore import PROBE, UnresolvedStops
from monobow.pickup import RATE, PickupBow, Y, Z
from monobow.seek import (
    PARK,
    Miss,
    Reach,
    SeekBow,
    Skill,
    forearm_gap,
    plan_lift,
    seeking_factory,
)
from monobow.transfer import gesture, identify_strings
from tests.test_freebow import result


class SeekTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = result("acquisition")
        cls.skill = Skill(**cls.profile["skill"])

    def test_empty_or_box_only_scene_stops_before_motion(self):
        def blank(rays):
            return np.full(rays.shape[:-1], np.nan)

        def box(rays):
            hit = EYE + rays * ((0.18 - EYE[2]) / rays[..., 2])[..., None]
            inside = (abs(hit[..., 0] - 0.35) < 0.04) & (
                abs(hit[..., 1] - 0.58) < 0.006
            )
            return np.where(inside, 0.18, np.nan)

        for scene in (blank, box):
            with self.assertRaises(NotFound):
                locate(scene)
        with (
            patch("monobow.seek.depth_sensor", return_value=blank),
            patch.object(SeekBow, "servo") as drive,
        ):
            with self.assertRaises(NotFound):
                SeekBow(skill=self.skill)
            drive.assert_not_called()

    def test_no_nominal_rack_or_legacy_motion_fallback(self):
        # Withhold the scene offset after physically placing the object.
        class Blind(SeekBow):
            def reset_bow(self):
                super().reset_bow()
                del self.offset

        offset = np.random.default_rng(19).uniform(-SPAN, SPAN)
        with patch.object(
            PickupBow, "settle", side_effect=AssertionError("Legacy path")
        ):
            r = Blind(offset, self.skill)
        expected = np.array([0.33, Y, Z + FROG_TOP]) + offset
        np.testing.assert_allclose(r.found.center, expected, atol=0.00001)
        self.assertEqual(r.lift, self.skill.clearance)
        self.assertEqual(r.preparation()["poses"], result("seek")["pickup"]["poses"])
        self.assertGreater(r.found.views, 1)
        self.assertGreater(r.found.rays, 1000)
        self.assertEqual(r.prepared, True)
        self.assertEqual(r.m.neq, 0)
        self.assertFalse(r.d.qfrc_applied[:6].any())
        self.assertFalse(r.d.xfrc_applied.any())
        self.assertLess(r.acquire_step, r.events["carry"] - int(0.059 * RATE))
        self.assertLess(r.last_rest, r.events["free"])
        self.assertLess(r.events["free"], r.events["ready"])
        self.assertEqual(len(r.preparation()["poses"]), r.prepare_steps // 40)
        self.assertLess(r.air_drift, 0.002)
        self.assertGreater(r.air_min, 0.0)
        self.assertLess(r.load_peak, 12.0)
        self.assertTrue((r.pressures > 0).all())
        first = next(x for x in result("pickup")["rows"] if x["run"])
        r.play(gesture(first["bow"]))
        self.assertTrue(r.valid_grip())

    def test_blocked_wrist_cannot_close_on_elapsed_time(self):
        planner = Reach(PARK, np.array([0.02, 0.56, 0.17]), self.skill)
        last = PARK
        for _ in range(RATE):
            last, arrived = planner.step(PARK, last)
            self.assertFalse(arrived)
        self.assertEqual(planner.rate, 0.0)
        self.assertLess(planner.ticks, planner.duration * RATE)

    def test_grip_interlock_and_failed_baseline(self):
        offset = self.profile["train_offsets"][0]
        with self.assertRaisesRegex(Miss, "carry"):
            SeekBow(offset, Skill())

        class Open(SeekBow):
            def set_grip(self, load):
                self.d.ctrl[self.grip_control] = self.opening

        with self.assertRaisesRegex(Miss, "five-finger"):
            Open(offset, self.skill)
        with self.assertRaises(ValueError):
            SeekBow(offset, replace(self.skill, squeeze=6.1))

    def test_placement_changes_both_target_and_path(self):
        scenes = result("acquisition-test")["tests"]
        factory = seeking_factory(self.profile, scenes[0]["offset"])
        a = factory()
        b = SeekBow(scenes[-1]["offset"], self.skill)
        np.testing.assert_array_equal(
            a.pick_trace[0, 129:136], b.pick_trace[0, 129:136]
        )
        self.assertGreater(np.linalg.norm(a.target - b.target), 0.005)
        self.assertFalse(
            np.allclose(a.pick_trace[15, 129:136], b.pick_trace[15, 129:136])
        )
        self.assertEqual(a.preparation()["selected"], self.profile["selected"])

    def test_feedback_changes_next_candidate(self):
        direct = Skill()

        def retry(error):
            return propose(direct, [error], np.random.default_rng(6))

        self.assertGreater(
            retry("carry: collision").clearance, retry("grasp: slip").clearance
        )
        self.assertGreater(retry("grasp: slip").squeeze, direct.squeeze)
        rows = self.profile["history"]
        best = min((x["cost"], i) for i, x in enumerate(rows) if x["cost"] is not None)
        self.assertEqual(best[1], self.profile["selected"])
        self.assertEqual(self.profile["skill"], rows[best[1]]["skill"])
        self.assertIsNone(rows[0]["cost"])
        self.assertLess(best[0], next(x["cost"] for x in rows if x["cost"] is not None))

    def test_predictive_lift_at_low_corner(self):
        class Measured(SeekBow):
            minimum = float("inf")

            def inspect(self, row, wrench):
                result = super().inspect(row, wrench)
                if self.preparing and self.phase == "carry":
                    gap = mj.mj_geomDistance(
                        self.m,
                        self.d,
                        self.m.geom("bow_radius").id,
                        self.m.geom("saddle").id,
                        0.10,
                        None,
                    )
                    self.minimum = min(gap, self.minimum)
                return result

        with (
            patch("monobow.seek.plan_lift", lambda target, clearance: clearance),
            self.assertRaisesRegex(Miss, "Collision bow_radius/saddle"),
        ):
            SeekBow(-SPAN, self.skill)
        r = Measured(-SPAN, self.skill)
        self.assertLess(forearm_gap(r.target, self.skill.clearance), 0)
        self.assertGreater(r.lift, self.skill.clearance)
        self.assertGreater(r.minimum, 0.003)
        self.assertAlmostEqual(r.minimum, forearm_gap(r.target, r.lift), delta=0.0001)
        with patch("monobow.seek.forearm_gap", return_value=-0.001):
            with self.assertRaisesRegex(Miss, "no clear lift"):
                plan_lift(r.target, self.skill.clearance)

    def test_calibration_fails_closed(self):
        probes = []

        def silent(b):
            probes.append(b.stroke.load)
            return None

        with self.assertRaises(UnresolvedStops):
            identify_strings(silent)
        self.assertEqual(len(set(probes)), 3)
        with self.assertRaisesRegex(RuntimeError, "Collision"):
            identify_strings(Mock(side_effect=RuntimeError("Collision")))

    def test_local_reprobe_does_not_invent_missing_fundamental(self):
        changes = []

        def harmonic(b):
            i = int(np.searchsorted([-0.24, 0, 0.24], b.angle))
            hz = 196 * 1.5**i
            if not b.finger or abs(b.lateral - (i * 0.01 - 0.015)) > 1e-5:
                return hz
            if i == 1 and b.finger == 1:
                changes.append(b.stroke.load)
                if b.stroke.load == PROBE.load:
                    return hz * 2.22
            return hz / (1 - b.stop / 0.33)

        stations = identify_strings(harmonic)
        self.assertEqual(len(stations), 4)
        self.assertEqual(changes, [PROBE.load, PROBE.load * 0.87])
        self.assertAlmostEqual(stations[1].reach(294 / 0.9), 0.033)

    def test_certified_handoff(self):
        lesson = result("seek")
        self.assertTrue(lesson["passed"])
        self.assertEqual(lesson["gate"], result("pickup")["gate"])
        self.assertEqual(lesson["pickup"]["skill"], self.profile["skill"])
        self.assertNotIn(
            lesson["pickup"]["scene_offset"], self.profile["train_offsets"]
        )
        self.assertFalse(lesson["free_safety"]["actuated"])
        self.assertFalse(lesson["grip_safety"]["right_weld"])
        self.assertEqual(lesson["pad_safety"]["steps"], 96 * RATE)
        self.assertGreater(min(lesson["pad_safety"]["min_digit_N"]), 0)
        final = [r for r in lesson["rows"] if r["run"]]
        self.assertEqual([r["index"] for r in final], list(range(94)))
        self.assertTrue(all(r["audio"]["passed"] for r in final))

    def test_held_out_racks(self):
        validation = result("acquisition-test")
        self.assertEqual(validation["skill"], self.profile["skill"])
        self.assertEqual(len(validation["tests"]), 12)
        corners = result("acquisition-corners")
        self.assertEqual(corners["skill"], self.profile["skill"])
        offsets = {tuple(r["offset"]) for r in corners["tests"]}
        self.assertEqual(len(offsets), 8)
        for offset in offsets:
            np.testing.assert_array_equal(np.abs(offset), SPAN)
        training = self.profile["train_offsets"]
        for row in validation["tests"] + corners["tests"]:
            self.assertNotIn(row["offset"], training)
            self.assertTrue(row["success"])
            expected = np.array([0.33, Y, Z + FROG_TOP]) + row["offset"]
            self.assertLess(np.linalg.norm(row["vision"]["center"] - expected), 0.00001)
            self.assertGreater(row["min_load_N"], 0)
            self.assertLess(row["peak_N"], 12)
            self.assertLess(row["drift_mm"], 2)
            self.assertLess(row["alignment_mm"], 0.1)
