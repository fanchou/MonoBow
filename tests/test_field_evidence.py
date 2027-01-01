"""Check the archived paired trials and the independently repeated recital."""

import hashlib
import json
import unittest
from dataclasses import asdict
from pathlib import Path

from scipy.io import wavfile

from monobow.conditions import World
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.ode import audit
from monobow.rehearsal import consolidate
from monobow.string import SR
from monobow.transfer import gesture
from tools.field_report import NOTES, STEPS, digest, supplements, totals

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"


def record(name):
    return json.loads((EVIDENCE / f"{name}.json").read_text())


class WholeScore(unittest.TestCase):
    def test_denominators_and_followups(self):
        d = record("field")
        self.assertEqual(d["gate"], GATES)
        self.assertEqual(d["scheduled"], 30)
        self.assertEqual(d["pickups"], 30)
        for mode in ("direct", "feedback"):
            self.assertEqual(d[mode], totals(d["cases"], mode))
        self.assertEqual(d["direct"]["played"], 30 * len(NOTES))
        for seed, case in zip(range(53000, 53030), d["cases"], strict=True):
            self.assertEqual(
                case["world"], json.loads(json.dumps(asdict(World.draw(seed))))
            )
            a, b = case["direct"], case["feedback"]
            for trial in (a, b):
                self.assertEqual(
                    trial["accepted"] + len(trial["failed"]), trial["played"]
                )
                self.assertEqual(len(trial["signals"]), trial["played"])
            both = range(1, 1 + min(a["played"], b["played"]))
            self.assertEqual(
                case["recovered"],
                [
                    i
                    for i in both
                    if str(i) in a["failed"] and str(i) not in b["failed"]
                ],
            )
            self.assertEqual(
                case["regressed"],
                [
                    i
                    for i in both
                    if str(i) in b["failed"] and str(i) not in a["failed"]
                ],
            )
            if not b["completed"]:
                self.assertIn("Collision", b["error"])
                g = case["guarded"]
                self.assertTrue(g["completed"])
                self.assertEqual(g["joints"]["steps"], case["pickup"]["steps"] + STEPS)
                self.assertGreater(g["joints"]["min_limit_margin_deg"], 0)

    def test_recalled_audio_and_mechanics(self):
        d = record("field")
        result = record("field-retained")
        trial = record("field-practice")
        self.assertTrue(digest(trial)["passed"])
        self.assertTrue(digest(result)["passed"])
        copy = dict(d, practice=None)
        supplements(
            copy, EVIDENCE / "field-practice.json", EVIDENCE / "field-retained.json"
        )
        self.assertEqual(copy["practice"], d["practice"])
        for run in (trial, result):
            self.assertEqual(run["joints"]["steps"], run["pickup"]["steps"] + STEPS)
            self.assertEqual(run["joints"]["hinges"], 44)
            self.assertGreater(run["joints"]["min_limit_margin_deg"], 0)
        wav = ROOT / "docs/media/field.wav"
        rate, samples = wavfile.read(wav)
        self.assertEqual(rate, SR)
        self.assertEqual(hashlib.sha256(samples.tobytes()).hexdigest(), result["pcm"])
        self.assertEqual(audit(wav, NOTES), [r["audio"] for r in result["rows"]])
        self.assertEqual(
            set(d["practice"]["checks"]),
            {str(i) for i in d["practice"]["take"]["corrected_notes"]},
        )
        self.assertTrue(
            any(
                r["passed"] and not r["without_feedback"]["passed"]
                for r in result["rows"]
                if r["events"]
            )
        )
        self.assertTrue(all(abs(r["x_end"]) <= 0.1790001 for r in result["rows"]))
        ref = record("field-recall")
        self.assertTrue(digest(ref)["passed"])
        rate, old = wavfile.read(ROOT / "docs/media/recital.wav")
        self.assertEqual(hashlib.sha256(old.tobytes()).hexdigest(), ref["pcm"])

    def test_rebuild_bank_and_select_without_score_offsets(self):
        d = record("field-practice")
        bank = SkillBank.learn(record("recital"))
        consolidate(bank, NOTES, d["practice"], d["rows"])
        x = 0.0
        previous = None
        for note, row in zip(NOTES, record("field-retained")["rows"], strict=True):
            b = bank.rank(note, x, previous, 0.179)[0]
            self.assertEqual(b, gesture(row["bow"]))
            previous, x = b, row["x_end"]
