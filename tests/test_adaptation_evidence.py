"""Verify the unseen partition and the auditable comparison shipped with the project."""

import hashlib
import json
import unittest
from dataclasses import asdict
from pathlib import Path

from monobow.conditions import World
from monobow.listener import GATES
from tools.adaptation_report import MODES, combined, compare
from tools.field_report import NOTES, STEPS

ROOT = Path(__file__).resolve().parents[1] / "evidence"


class AdaptationEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "adaptation.json").read_text())

    def test_evaluate_on_unseen_worlds_only(self):
        d = self.report
        frozen = (ROOT / "adaptation-profile.json").read_bytes()
        self.assertEqual(d["profile_sha256"], hashlib.sha256(frozen).hexdigest())
        self.assertEqual(d["gate"], GATES)
        self.assertEqual(d["development"], json.loads(frozen)["development"])
        self.assertEqual(d["scheduled"], 6)
        for seed, c in zip(range(54000, 54006), d["cases"], strict=True):
            self.assertNotIn(seed, d["development"])
            self.assertEqual(
                c["world"], json.loads(json.dumps(asdict(World.draw(seed))))
            )
            self.assertEqual(len(c["probes"]), 4)
            self.assertEqual(len({q["angle"] for q in c["probes"]}), 4)
            for q in c["probes"]:
                self.assertEqual(
                    q["used"],
                    bool(
                        q["safe"]
                        and q["cents"] is not None
                        and abs(q["cents"]) <= 10
                        and q["stable"] >= 0.75
                    ),
                )
            self.assertEqual(c["change"], compare(c["direct"], c["adapt"]))
            self.assertEqual(c["probe_change"], compare(c["uncalibrated"], c["adapt"]))
            self.assertEqual(len(c["adapt"]["motions"]), len(NOTES))
            for x, y in zip(
                c["uncalibrated"]["motions"], c["adapt"]["motions"], strict=True
            ):
                self.assertEqual(x[1:], y[1:])
                if not x[-1] or not c["probes"][x[4]]["used"]:
                    self.assertEqual(x[0], y[0])

    def test_unchanged_safety_budget_and_paired_counts(self):
        for mode in MODES:
            self.assertEqual(
                combined(self.report["cases"], mode), self.report["totals"][mode]
            )
            for c in self.report["cases"]:
                t = c[mode]
                self.assertEqual(t["played"], len(t["signals"]))
                self.assertEqual(t["accepted"] + len(t["failed"]), t["played"])
                self.assertEqual(
                    t["passed"],
                    bool(
                        t["completed"]
                        and not t["error"]
                        and t["accepted"] == len(NOTES)
                    ),
                )
                self.assertEqual("tries" in t, mode == "refine")
                if mode == "refine":
                    self.assertLessEqual(max(t["tries"], default=0), 32)
                    self.assertEqual(t["tries"], [len(r) for r in t["responses"]])
                if t["completed"] and mode != "direct":
                    self.assertEqual(t["joints"]["steps"], STEPS + c["pickup"]["steps"])
                    self.assertGreater(t["joints"]["min_limit_margin_deg"], 0)
                    self.assertEqual(t["joints"]["hinges"], 44)
                if t["passed"]:
                    self.assertEqual(t["unloaded"], 0)
                    self.assertLess(t["peak_slip_mm"], 2)
                    self.assertLessEqual(t["peak_bow_N"], 1)

    def test_reloaded_instruments_reproduce_every_recording(self):
        receipts = json.loads((ROOT / "adaptation-reloaded.json").read_text())
        for case, proof in zip(self.report["cases"], receipts, strict=True):
            certified = case["refine"]
            self.assertTrue(certified["passed"])
            self.assertEqual(proof["seed"], case["world"]["seed"])
            self.assertEqual(proof["pcm"], certified["pcm"])
            self.assertEqual(proof["joints"], certified["joints"])
            self.assertEqual(proof["notes"], len(NOTES))
            self.assertRegex(proof["memory_sha256"], "^[0-9a-f]{64}$")
