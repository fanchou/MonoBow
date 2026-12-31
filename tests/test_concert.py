"""A phrase has to survive a fresh continuous simulation and both timing audits."""

import json
import unittest
from dataclasses import replace
from itertools import groupby
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.ensemble import contacts, perform
from monobow.melody import pcm
from monobow.ode import audit
from monobow.phrasing import boundary, evaluate, gesture, reshape, style
from monobow.solo import read_score
from monobow.string import SR
from monobow.violin import Violin

ROOT = Path(__file__).resolve().parents[1]
WAV = ROOT / "docs/media/concert.wav"


class Concert(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.take = json.loads((ROOT / "evidence/concert.json").read_text())
        cls.trials = json.loads((ROOT / "evidence/concert-search.json").read_text())
        cls.notes = read_score(cls.take["score"])
        cls.moves = [gesture(g) for g in cls.take["actions"]]
        sr, cls.wave = wavfile.read(WAV)
        if sr != SR:
            raise ValueError("Wrong sample clock")
        cls.clips = np.split(
            cls.wave, np.cumsum([round(n.duration * SR) for n in cls.notes])[:-1]
        )

    def test_frozen_continuous_physics(self):
        violin = Violin()
        waves, traces = perform(violin, self.moves)
        self.assertAlmostEqual(violin.d.time, 96.0, places=6)
        np.testing.assert_allclose(
            pcm(np.concatenate(waves)).astype(float), self.wave, atol=1, rtol=0
        )
        contacts(self.moves, traces, True)
        i = next(i for i, b in enumerate(self.moves) if b.join)
        traces[i][0, 5] = 0
        with self.assertRaisesRegex(ValueError, "Interrupted slur"):
            contacts(self.moves, traces, True)

    def test_independent_timing_and_vibrato(self):
        reports = evaluate(self.notes, self.moves, self.clips, certify=True)
        old = audit(WAV, self.notes)
        self.assertEqual(len(reports), 94)
        self.assertEqual(sum(a["hits"] for a in reports), 2546)
        self.assertEqual(sum(a.get("vibrato", False) for a in reports), 6)
        self.assertTrue(all(a["passed"] for a in reports))
        self.assertTrue(any(not a["passed"] for a in old))
        for a, b, c in zip(reports, old, self.take["reports"], strict=True):
            self.assertEqual(a["legacy_passed"], b["passed"])
            self.assertEqual(a["legacy_passed"], c["legacy_passed"])
            self.assertAlmostEqual(a["level"], c["level"], places=5)
            if not b["passed"]:
                self.assertTrue("join_in" in a or "join_out" in a)
            self.assertEqual(a["frames"], a["hits"])
        self.assertTrue(
            all(a["passed"] for a in audit(ROOT / "docs/media/solo.wav", self.notes))
        )

    def test_bad_boundaries_and_invalid_transfers(self):
        i = next(i for i, b in enumerate(self.moves) if b.join)
        lft, rgt = self.notes[i - 1].hz, self.notes[i].hz
        before, after = self.clips[i - 1 : i + 1]
        self.assertTrue(boundary(before, after, lft, rgt)["ok"])
        self.assertFalse(boundary(before, after, rgt, lft)["ok"])
        self.assertFalse(boundary(before, after, lft, lft)["ok"])
        muted = after.copy()
        muted[: SR // 50] = 0
        self.assertFalse(boundary(before, muted, lft, rgt)["ok"])
        g = self.moves[i]
        for bad in (
            replace(g, lead=0.01),
            replace(g, transfer=0.05),
            replace(g, direction=-g.direction),
            replace(g, lateral=-g.lateral),
        ):
            with self.assertRaises(ValueError):
                Violin().play(bad, previous=self.moves[i - 1])
        with self.assertRaises(ValueError):
            Violin().play(g)

    def test_winners_match_microphone_reports(self):
        frozen = []
        for bar, block in groupby(self.trials, key=lambda q: q["bar"]):
            group = list(block)
            self.assertGreater(len(group), 1)
            winner = max(group, key=lambda q: (q["accepted"], q["score"]))
            self.assertEqual([winner], [r for r in group if r["selected"]])
            self.assertTrue(winner["accepted"])
            for r in group:
                self.assertEqual(r["first"], len(frozen))
                self.assertEqual(self.notes[len(frozen)].bar, bar)
                self.assertEqual(r["accepted"], all(a["passed"] for a in r["reports"]))
                plan = [gesture(g) for g in r["actions"]]
                self.assertFalse(plan[0].join)
                self.assertEqual(plan[0].lead, 0)
                self.assertAlmostEqual(
                    style(plan, r["reports"], frozen[-1] if frozen else None),
                    r["score"],
                )
            frozen.extend(gesture(g) for g in winner["actions"])
        self.assertEqual(frozen, self.moves)
        self.assertTrue(any(g.lead > 0 for g in frozen))
        self.assertTrue(any(g.transfer for g in frozen))
        self.assertTrue(
            any(a.get("preserved") is False for r in self.trials for a in r["reports"])
        )

    def test_feedback_changes_the_next_bow(self):
        t = self.trials[0]
        plan = [gesture(g) for g in t["actions"]]
        reports = t["reports"]
        newer = [
            dict(a, level=a["level"] + (-4 if i % 2 else 4))
            for i, a in enumerate(reports)
        ]

        def run(heard):
            return reshape(plan, heard, np.random.default_rng(17))

        self.assertNotEqual(run(reports), run(newer))
        self.assertEqual(run(reports), run(reports))
