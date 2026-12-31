"""Bimanual checks use independent physical interventions and the exported PCM."""

import contextlib
import io
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.hand import FIELDS, GAP, STIFFNESS
from monobow.listener import GATES, listen
from monobow.melody import (
    OPEN,
    TWINKLE,
    BimanualTutor,
    audit_audio,
    pcm,
    read_score,
    train,
)
from monobow.physics import Bow, Fingering, Stroke, perform
from monobow.string import SR


class Hand(unittest.TestCase):
    def test_open_touch_seat_and_move(self):
        action = Fingering(OPEN, 1, 0.083, 1, 3, 0.45)
        light, soft = perform([action])
        held, firm = perform([replace(action, force=1.3)])
        shifted, rail = perform([replace(action, force=1.3, stop=0.09)])
        self.assertEqual(soft.shape, (1000, 10 + len(FIELDS)))
        self.assertLess(soft[500, 13], GAP)
        self.assertEqual(soft[500, 14], 0)
        self.assertGreater(firm[500, 14], 0.35)
        self.assertGreater(firm[500, 12], soft[500, 12])
        self.assertAlmostEqual(firm[500, 11], STIFFNESS * firm[500, 12], places=3)
        self.assertAlmostEqual(firm[500, 10], 0.083, places=6)
        self.assertGreater(rail[500, 10], firm[500, 10] + 0.006)
        hz = [listen(w)[0]["pitch"] for w in [light, held, shifted]]
        self.assertAlmostEqual(hz[0], 440, delta=2)
        self.assertAlmostEqual(hz[1], 587, delta=2)
        self.assertGreater(hz[2] - hz[1], 12)
        self.assertTrue(np.all(firm[:40, 11] == 0))
        self.assertEqual(firm[-1, 11], 0)
        silent, _ = perform(
            [replace(action, stroke=replace(OPEN, load=-0.3), force=1.3)]
        )
        self.assertLess(np.max(np.abs(silent)), 1e-8)

    def test_unsafe_hand_commands(self):
        a = Fingering(OPEN, 1, 0.083, 1, 3, 1.3)
        for actions in (
            [replace(a, force=5.0)],
            [replace(a, finger=0)],
            [replace(a, finger=4)],
            [a, Bow(OPEN, 1)],
        ):
            with self.assertRaises(ValueError):
                perform(actions)

    def test_score_and_acoustic_learning(self):
        score = json.loads(TWINKLE.read_text())
        notes = read_score(score)
        self.assertEqual(len(notes), 42)
        self.assertEqual(sum(n.duration for n in notes), 48)
        self.assertEqual([n.name for n in notes[:14]], [n.name for n in notes[-14:]])
        tutor = BimanualTutor(17)
        note = notes[2]
        bow, _ = tutor.propose(2, note)
        # No rail, seat, force or contact observations are supplied to hear().
        report, _ = listen(perform([bow])[0], target=note.hz)
        report["cents"] = 1200 * np.log2(report["pitch"] / note.hz)
        retry, _ = tutor.hear(2, note, bow, report)
        self.assertGreater(retry.force, bow.force)
        self.assertEqual(retry.stop, bow.stop)
        self.assertEqual(retry.stroke, bow.stroke)
        self.assertFalse(report["passed"])

    def test_twinkle(self):
        score = json.loads(TWINKLE.read_text())
        notes = read_score(score)
        with (
            tempfile.TemporaryDirectory() as td,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            folder = Path(td) / "practice"
            data, _ = train(score, folder)
            self.assertTrue(data["physical"] and data["passed"])
            self.assertEqual(data["gate"], GATES)
            rows = data["rows"]
            self.assertTrue(any(not r["audio"]["passed"] for r in rows))
            self.assertTrue(any(r["run"] and not r["audio"]["passed"] for r in rows))
            for i, r in enumerate(rows):
                self.assertEqual("impact" in r["event"], not r["audio"]["passed"])
                if not r["audio"]["passed"]:
                    self.assertLess(r["event"]["verdict"], r["event"]["impact"])
                    self.assertEqual(
                        rows[i + 1]["index"], 0 if r["run"] else r["index"]
                    )
                self.assertLessEqual(r["hand"]["max_overlap"], 0.00006)
            take = rows[-42:]
            self.assertEqual(len({r["run"] for r in take}), 1)
            self.assertEqual([r["index"] for r in take], list(range(42)))
            reports = audit_audio(folder / "performance.wav", notes)
            self.assertEqual(reports, [r["audio"] for r in take])
            self.assertEqual(sum(a["frames"] for a in reports), 1350)
            plan = []
            for r in take:
                self.assertTrue(r["audio"]["passed"])
                b = r["bow"]
                self.assertEqual(r["hand"]["board_force"] > 0, b["finger"] > 0)
                plan.append(Fingering(**{**b, "stroke": Stroke(**b["stroke"])}))
            w, tr = perform(plan, start=data["origin"])
            with np.load(folder / "performance.npz") as saved:
                np.testing.assert_array_equal(saved["trace"], tr)
                np.testing.assert_array_equal(saved["waveform"], w)
            self.assertLess(np.abs(np.diff(tr[:, 8])).max(), 0.001)
            self.assertEqual(len(w), 48 * SR)
            np.testing.assert_array_equal(
                wavfile.read(folder / "performance.wav")[1], pcm(w)
            )
            offset = take[0]["start"] * (SR // 60)
            np.testing.assert_array_equal(
                wavfile.read(folder / "lesson.wav")[1][offset : offset + len(w)], pcm(w)
            )
