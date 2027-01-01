"""Full-score rack planning must keep the failed first takes and their gates."""

import json
import unittest
from dataclasses import asdict
from pathlib import Path

import numpy as np

from monobow.adapt import retrieve
from monobow.arms import command
from monobow.debut import propose
from monobow.memory import SkillBank
from monobow.selective import select
from monobow.stand import RESERVE, blend, clearance, pose, wrist
from monobow.violin import tangent
from tools.adaptation_report import motion
from tools.debut_report import policies
from tools.field_report import NOTES, STEPS

BASE = Path(__file__).resolve().parents[1] / "evidence"


class Stand(unittest.TestCase):
    def test_nominal_pose_matches_previous_motor_commands(self):
        for roll in [-0.36, -0.12, 0.12, 0.36]:
            for travel in (-0.15, 0, 0.15):
                args = 0.05, tangent(roll), roll, travel
                expected = command(*args, 0.0, 0.0)[:7]
                np.testing.assert_allclose(
                    pose(wrist(*args), roll, 0.0), expected, atol=1e-12
                )
        self.assertEqual(blend(0.0), 0.0)
        self.assertEqual(blend(1.0), 1.0)
        with self.assertRaises(ValueError):
            clearance(np.zeros(3), 0.0, [], limit=-0.01)

    def test_planned_clearance_and_recorded_curl(self):
        d = json.loads((BASE / "debut-clearance.json").read_bytes())
        c = next(
            x
            for x in json.loads((BASE / "debut-confirm.json").read_bytes())["cases"]
            if x["world"]["seed"] == d["seed"]
        )
        self.assertEqual(c["debut"]["error"], d["original_error"])
        self.assertIn("bow_radius/saddle", d["original_error"])
        files, keys = policies(True)
        bank = SkillBank.learn(json.loads((BASE / "recital.json").read_bytes()))
        shared = retrieve(files["profile"], NOTES, bank, 0.179)
        original = select(
            files["policy"], shared, NOTES, c["probes"], bank.data["stations"]
        )[0]
        plan, _ = propose(files["debut"], NOTES, original)
        adjusted, attempts = clearance(
            np.array(d["scan"]["target"]), d["scan"]["yaw"], plan, d["swivel_limit"]
        )
        self.assertEqual(attempts, d["postures"])
        self.assertEqual([motion(asdict(b)) for b in adjusted], d["take"]["motions"])
        self.assertLess(attempts[0]["gap_m"], 0)
        trials = [d, *d["alternatives"]]
        self.assertEqual(len({x["swivel_limit"] for x in trials}), 4)
        for item in trials:
            self.assertTrue(all(item[k] == value for k, value in keys.items()))
            pose = item["postures"][-1]
            self.assertGreater(pose["gap_m"], RESERVE)
            self.assertLessEqual(abs(pose["swivel"]), item["swivel_limit"])
            t = item["take"]
            self.assertTrue(t["completed"])
            self.assertEqual(t["joints"]["steps"], STEPS + c["pickup"]["steps"])
            self.assertGreater(t["joints"]["min_limit_margin_deg"], 0)
            self.assertEqual(t["joints"]["hinges"], 44)
            self.assertEqual(t["passed"], not (t["failed"] or t["error"]))
            self.assertEqual(t["accepted"] + len(t["failed"]), len(NOTES))
            if t["unloaded"]:
                self.assertFalse(t["passed"])
