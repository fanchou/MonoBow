"""Reproduce the selection and validate all paired trials, including rejections."""

import hashlib
import json
import unittest
from dataclasses import asdict
from pathlib import Path

from monobow.adapt import retrieve, tune
from monobow.conditions import World
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.selective import select
from tools.adaptation_report import compare, motion
from tools.field_report import NOTES, STEPS
from tools.selection_report import FORMAT, MODES, breakdown, differences, stats

ROOT = Path(__file__).resolve().parents[1] / "evidence"


class SelectionEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "selection.json").read_text())
        cls.cases = cls.data["cases"]

    def test_repeat_decisions_with_only_the_four_measured_inputs(self):
        p = (ROOT / "selection-policy.json").read_bytes()
        profile = (ROOT / "adaptation-profile.json").read_bytes()
        policy = json.loads(p)
        self.assertEqual(self.data["format"], FORMAT)
        self.assertEqual(self.data["gate"], GATES)
        self.assertEqual(self.data["policy_sha256"], hashlib.sha256(p).hexdigest())
        self.assertEqual(
            self.data["profile_sha256"], hashlib.sha256(profile).hexdigest()
        )
        self.assertEqual(self.data["development"], policy["development"])
        self.assertEqual((self.data["first"], self.data["scheduled"]), (55000, 6))
        bank = SkillBank.learn(json.loads((ROOT / "recital.json").read_text()))
        shared = retrieve(json.loads(profile), NOTES, bank, 0.179)
        stations = bank.data["stations"]
        for seed, c in zip(range(55000, 55006), self.cases, strict=True):
            self.assertNotIn(seed, policy["development"])
            self.assertEqual(
                c["world"], json.loads(json.dumps(asdict(World.draw(seed))))
            )
            readings = c["probes"]
            self.assertEqual(len(readings), 4)
            for p in readings:
                self.assertEqual(
                    p["used"],
                    bool(
                        p["safe"]
                        and p["cents"] is not None
                        and abs(p["cents"]) <= 10
                        and p["stable"] >= 0.75
                    ),
                )
            before = [
                tune(b, n, readings, stations)
                for b, n in zip(shared, NOTES, strict=True)
            ]
            after, _, decisions = select(policy, shared, NOTES, readings, stations)
            self.assertEqual(c["decisions"], decisions)
            self.assertEqual(
                c["modified"],
                [
                    i
                    for i, (b, a) in enumerate(zip(before, after, strict=True), 1)
                    if a != b
                ],
            )
            for mode, moves in (("adapt", before), ("selective", after)):
                self.assertNotIn("tries", c[mode])
                self.assertEqual(c[mode]["motions"], [motion(asdict(b)) for b in moves])

    def test_count_rejections_and_charge_preparations_to_their_own_notes(self):
        for c in self.cases:
            self.assertEqual(c["change"], compare(c["adapt"], c["selective"]))
            self.assertEqual(
                c["practice_change"], differences(c["refine"], c["selective-refine"])
            )
            for mode in MODES[2:]:
                t = c[mode]
                self.assertLessEqual(len(t["tries"]), len(NOTES))
                self.assertLessEqual(max(t["tries"]), 32)
                for key in ("rules", "responses", "first_unload", "feedback"):
                    self.assertEqual(t["tries"], [len(g) for g in t[key]])
                if not t["completed"]:
                    self.assertTrue(t["error"])
                    self.assertEqual(t["accepted"], 0)
                    self.assertIsNone(t["memory"])
                    self.assertIsNone(c["practice_change"]["attempt_delta"])
                if t["passed"]:
                    self.assertEqual(len(t["tries"]), len(NOTES))
                    self.assertEqual(
                        [r[-1] for r in t["responses"]], ["ok"] * len(NOTES)
                    )
                    self.assertEqual(t["memory"]["mismatch"], [])
                    self.assertRegex(t["memory"]["sha256"], "^[0-9a-f]{64}$")
        self.assertEqual(self.data["comparisons"], breakdown(self.cases))
        for mode in MODES:
            self.assertEqual(self.data["totals"][mode], stats(self.cases, mode))

    def test_mechanical_and_audio_checks_cover_the_full_performance(self):
        for c in self.cases:
            for mode in MODES:
                t = c[mode]
                self.assertEqual(t["accepted"] + len(t["failed"]), t["played"])
                self.assertEqual(t["played"], len(t["signals"]))
                self.assertEqual(
                    t["passed"],
                    bool(
                        t["completed"]
                        and not t["error"]
                        and t["accepted"] == len(NOTES)
                    ),
                )
                if t["completed"]:
                    self.assertRegex(t["pcm"], "^[0-9a-f]{64}$")
                    self.assertEqual(t["played"], len(NOTES))
                    self.assertEqual(t["joints"]["hinges"], 44)
                    self.assertEqual(t["joints"]["steps"], STEPS + c["pickup"]["steps"])
                    self.assertGreater(t["joints"]["min_limit_margin_deg"], 0)
                if t["passed"]:
                    self.assertLess(t["peak_slip_mm"], 2)
                    self.assertLessEqual(t["peak_bow_N"], 1)
                    self.assertEqual(t["unloaded"], 0)

    def test_reload_each_skill_with_a_fresh_pickup(self):
        records = json.loads((ROOT / "selection-reloaded.json").read_text())
        for c, r in zip(self.cases, records, strict=True):
            q = c["selective-refine"]
            self.assertTrue(q["passed"])
            self.assertEqual(r["seed"], c["world"]["seed"])
            self.assertEqual(r["memory_sha256"], q["memory"]["sha256"])
            self.assertEqual(r["notes"], len(NOTES))
            self.assertEqual(r["pcm"], q["pcm"])
            self.assertEqual(r["joints"], q["joints"])

    def test_note_with_good_sound_is_rejected_when_a_fingertip_unloads(self):
        c = next(c for c in self.cases if c["world"]["seed"] == 55003)
        old = c["refine"]
        self.assertEqual(len(old["tries"]), 48)
        self.assertEqual(old["tries"][-1], 32)
        t = c["selective-refine"]
        self.assertEqual(t["tries"][46:48], [2, 2])
        self.assertEqual(t["rules"][46][-1], "prepare grip before crossing")
        self.assertEqual(t["rules"][47][-1], "cross after pregrip")
        self.assertEqual(t["responses"][47], ["grip", "ok"])
        self.assertEqual(t["first_unload"][47], [8, None])
        f = t["feedback"][47][0]
        self.assertTrue(f["heard"])
        self.assertEqual(f["stable"], f["windows"])
        self.assertNotEqual(
            t["feedback"][46][0]["grasp"], t["feedback"][46][1]["grasp"]
        )
