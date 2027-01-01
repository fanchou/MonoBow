"""Heading measurements, wrist alternatives and physical handoff to the strings."""

import unittest
from unittest.mock import patch

import mujoco as mj
import numpy as np

from monobow.arms import FROG
from monobow.depth import NotFound, locate_oriented
from monobow.orient import OrientedBow, rehearse, turn, wrist_ik
from monobow.seek import Miss, Skill
from tests.test_freebow import result
from tools.orientation_audit import Observation, Scanner


class HeadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = result("orientation")
        cls.skill = Skill(**cls.report["skill"])

    def test_full_circle_is_observation_only(self):
        rows = self.report["scans"]
        self.assertEqual([r["degrees"] for r in rows], list(range(-180, 180, 5)))
        for row in rows:
            self.assertLess(row["heading_error_deg"], 0.01)
            self.assertLess(row["center_error_mm"], 0.01)
        for row in rows[::9]:
            angle = np.deg2rad(row["degrees"])
            with self.assertRaises(Observation) as obs:
                Scanner(row["offset"], self.skill, rack_yaw=angle)
            delta = obs.exception.args[0].yaw - angle
            self.assertLess(abs(np.angle(np.exp(1j * delta))), 1e-5)

    def test_empty_or_unreachable_stops_before_drive(self):
        with self.assertRaises(NotFound):
            locate_oriented(lambda rays: np.full(rays.shape[:-1], np.nan))
        with patch.object(OrientedBow, "servo") as drive:
            for heading in [90, 180, -80]:
                with self.assertRaisesRegex(Miss, "reach envelope"):
                    OrientedBow(skill=self.skill, rack_yaw=np.deg2rad(heading))
            drive.assert_not_called()

    def test_pose_from_depth_even_without_scene_fields(self):
        class Blind(OrientedBow):
            def reset_bow(self):
                super().reset_bow()
                del self.offset, self.rack_yaw

        hidden = Blind(skill=self.skill, rack_yaw=np.deg2rad(-35))
        self.assertTrue(hidden.prepared)
        self.assertFalse(any("cost" in row for row in hidden.options[:12]))
        self.assertEqual(len(hidden.options), 21)
        self.assertGreater(hidden.air_min, 0)
        self.assertLess(hidden.air_drift, 0.002)
        self.assertEqual(hidden.m.neq, 0)
        self.assertFalse(hidden.d.qfrc_applied[:6].any())
        self.assertFalse(hidden.d.xfrc_applied.any())
        # Test the inverse solution on a separate forward model.
        d = mj.MjData(hidden.m)
        q = wrist_ik(
            hidden.target + FROG, hidden.yaw, hidden.yaw * hidden.posture.swivel
        )
        self.assertGreater(q[3], 0)
        d.qpos[hidden.arm_q[:7]] = q
        mj.mj_forward(hidden.m, d)
        wrist = hidden.arm_sites[0]
        np.testing.assert_allclose(d.site_xpos[wrist], hidden.target + FROG, atol=1e-8)
        np.testing.assert_allclose(
            d.site_xmat[wrist].reshape(3, 3), turn(hidden.yaw), atol=1e-8
        )

    def test_rehearsal_keeps_the_failed_trial(self):
        rows = self.report["tests"]
        self.assertEqual(len(rows), 19)
        self.assertTrue(
            all(r["passed"] and r["minimum_N"] > 0 and r["drift_mm"] < 2 for r in rows)
        )
        case = next(r for r in rows if r["failed_trials"])
        rig, failures = rehearse(
            case["offset"], self.skill, np.deg2rad(case["degrees"])
        )
        self.assertEqual(failures, case["failed_trials"])
        self.assertNotEqual(rig.skill.squeeze, self.skill.squeeze)
        self.assertEqual(rig.skill.squeeze, case["squeeze"])
        self.assertGreater(rig.air_min, 0)
        with patch(
            "monobow.orient.OrientedBow", side_effect=Miss("collision")
        ) as attempt:
            with self.assertRaisesRegex(Miss, "collision"):
                rehearse(case["offset"], self.skill, 0.0)
            attempt.assert_called_once()

    def test_performance_and_mesh(self):
        lesson = result("orient")
        self.assertTrue(lesson["passed"])
        self.assertEqual(lesson["gate"], result("seek")["gate"])
        self.assertAlmostEqual(
            lesson["pickup"]["search"]["yaw"], np.deg2rad(25), places=5
        )
        self.assertEqual(lesson["pad_safety"]["steps"], 64000)
        self.assertGreater(min(lesson["pad_safety"]["min_digit_N"]), 0)
        final = [r for r in lesson["rows"] if r["run"]]
        self.assertEqual([r["index"] for r in final], list(range(15)))
        self.assertTrue(all(r["audio"]["passed"] for r in final))
        mesh = result("orient-geometry")
        self.assertEqual(mesh["intersections"], {})
        self.assertEqual(mesh["frames"], lesson["frames"])
