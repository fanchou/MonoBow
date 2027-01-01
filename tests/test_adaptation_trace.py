"""Re-evaluate the trial choices and the calibration sweep from the archived sensors."""

import json
import unittest
from dataclasses import asdict
from pathlib import Path

from monobow.adapt import candidates, proposal, retrieve
from monobow.memory import SkillBank
from tools.field_report import NOTES, outcome
from tools.probe_fit import select

ROOT = Path(__file__).resolve().parents[1] / "evidence"


def load(name):
    return json.loads((ROOT / f"{name}.json").read_text())


class TrainingReplay(unittest.TestCase):
    def test_frozen_gestures_reconstructed_from_sensor_feedback(self):
        prior = load("field")
        base = load("recital")
        bank = SkillBank.learn(base)
        training = load("adaptation-training")
        profile = load("adaptation-profile")
        originals = [r for r in base["rows"] if r["run"]]
        shared = retrieve(profile, NOTES, bank, 0.179)
        records = profile["entries"]
        self.assertTrue(
            all(not {"index", "beat", "bar", "seed"} & set(e) for e in records)
        )
        self.assertEqual(
            shared, retrieve({**profile, "entries": records[::-1]}, NOTES, bank, 0.179)
        )
        sources = [c["direct"] for c in prior["cases"] if c["direct"]["completed"]]

        def observations(i):
            if i >= len(NOTES):
                return []
            return [
                (t["failed"].get(str(i + 1), "ok"), t["signals"][i]) for t in sources
            ]

        inferred = []
        for i, (root, ref, record) in enumerate(
            zip(bank.plan(NOTES, 0.179), originals, training["history"], strict=True)
        ):
            first, label = proposal(
                root, ref["audio"], observations(i), observations(i + 1)
            )
            cursor = iter(record["trials"])

            def ask(candidate, cursor=cursor):
                attempt = next(cursor)
                self.assertEqual(asdict(candidate), attempt["bow"])
                rows = attempt["rows"]
                self.assertEqual(len(rows), len(training["training"]))
                for row in rows:
                    self.assertEqual(row["passed"], outcome(row) == "ok")
                return rows

            trials, winner = candidates(root, first, label, ask, training["limit"])
            self.assertEqual(trials, record["trials"])
            self.assertEqual(winner, record["selected"])
            inferred.append(json.dumps(trials[winner]["bow"], sort_keys=True))
        self.assertCountEqual(
            inferred, [json.dumps(e["bow"], sort_keys=True) for e in records]
        )
        self.assertEqual(len(NOTES), len(records))

    def test_four_short_probes_learned_outside_holdout(self):
        calibration = load("adaptation-calibration")
        profile = load("adaptation-profile")
        self.assertEqual(
            profile["recipes"],
            select(calibration["candidates"], calibration["readings"]),
        )
        self.assertTrue(set(calibration["seeds"]) <= set(profile["development"]))
        self.assertFalse(set(profile["development"]) & set(range(54000, 54006)))
