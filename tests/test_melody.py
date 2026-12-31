"""Second-stage acceptance at the microphone, not the action parameters."""

import contextlib
import io
import json
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.listener import GATES
from monobow.melody import (
    OPEN,
    SCORE,
    Tutor,
    audit_audio,
    measure,
    pcm,
    read_score,
    train,
)
from monobow.physics import Bow, Stroke, perform
from monobow.string import SR


class Melody(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name) / "recital"
        cls.score = json.loads(SCORE.read_text())
        cls.notes = read_score(cls.score)
        with contextlib.redirect_stdout(io.StringIO()):
            cls.data, cls.media = train(cls.score, cls.folder, physical=False)
        cls.rows = cls.data["rows"]
        cls.finale = cls.rows[-len(cls.notes) :]

    def test_music_is_a_single_continuous_performance(self):
        self.assertTrue(self.data["passed"])
        self.assertEqual(self.data["gate"], GATES)
        self.assertEqual(
            asdict(OPEN),
            json.loads((SCORE.parents[1] / "evidence/frozen.json").read_text())[
                "stroke"
            ],
        )
        self.assertEqual([r["index"] for r in self.finale], list(range(14)))
        self.assertEqual(len({r["run"] for r in self.finale}), 1)
        plan = []
        for r in self.finale:
            b = r["bow"]
            plan.append(
                Bow(Stroke(**b["stroke"]), b["duration"], b["stop"], b["direction"])
            )
        wave, tr = perform(plan, start=self.data["origin"])
        self.assertEqual(len(wave), 16 * SR)
        self.assertLess(np.abs(np.diff(tr[:, 8])).max(), 0.001)
        with np.load(self.folder / "performance.npz") as f:
            np.testing.assert_array_equal(f["trace"], tr)
            np.testing.assert_array_equal(f["waveform"], wave)
        _, sound = wavfile.read(self.folder / "performance.wav")
        np.testing.assert_array_equal(sound, pcm(wave))
        _, lesson = wavfile.read(self.folder / "lesson.wav")
        start = self.finale[0]["start"] * 400
        np.testing.assert_array_equal(lesson[start : start + len(sound)], sound)
        reports = audit_audio(self.folder / "performance.wav", self.notes)
        self.assertEqual(reports, [r["audio"] for r in self.finale])
        self.assertTrue(all(a["passed"] and a["timing"] for a in reports))
        self.assertEqual(sum(a["frames"] for a in reports), 450)
        self.assertGreaterEqual(sum(a["hits"] for a in reports), 0.95 * 450)

    def test_faults_are_driven_only_by_actual_recordings(self):
        _, audio = wavfile.read(self.folder / "lesson.wav")
        failed = 0
        for k, row in enumerate(self.rows):
            start = row["start"] * 400
            n = self.notes[row["index"]]
            stop = start + round(n.duration * SR)
            metrics, _ = measure(audio[start:stop] / 32767.0, n)
            self.assertEqual(metrics, row["audio"])
            e = row["event"]
            self.assertEqual(e["verdict"] * 400, stop - start)
            self.assertEqual("impact" in e, not metrics["passed"])
            if metrics["passed"]:
                self.assertNotIn("wind", e)
            else:
                failed += 1
                self.assertLess(e["verdict"], e["wind"])
                self.assertLess(e["wind"], e["impact"])
                self.assertLess(e["impact"], row["frames"])
                hit = start + e["impact"] * 400
                self.assertTrue(np.any(audio[stop:hit]))
                self.assertTrue(np.any(audio[hit : hit + 480]))
                following = self.rows[k + 1]
                if row["run"]:
                    self.assertEqual(following["index"], 0)
                    self.assertGreater(following["run"], row["run"])
                else:
                    self.assertEqual(following["index"], row["index"])
                    self.assertNotEqual(following["bow"], row["bow"])
        self.assertGreater(failed, 0)
        self.assertTrue(any(r["run"] and not r["audio"]["passed"] for r in self.rows))

    def test_wrong_pitch_silence_broken_rhythm(self):
        _, x = wavfile.read(self.folder / "performance.wav")
        wave = x[:SR].astype(float) / 32767
        self.assertTrue(measure(wave, self.notes[0])[0]["passed"])
        self.assertFalse(measure(wave, self.notes[1])[0]["passed"])
        self.assertFalse(measure(wave * 0, self.notes[0])[0]["passed"])
        late = np.pad(wave[:-2880], (2880, 0))
        report, _ = measure(late, self.notes[0])
        self.assertFalse(report["timing"])
        self.assertFalse(report["passed"])
        with self.assertRaises(ValueError):
            measure(wave[:-1], self.notes[0])

    def test_pitch_response_and_transfer(self):
        n = self.notes[1]
        learner = Tutor(3)
        b, _ = learner.propose(1, n)

        def move(err):
            return learner.hear(1, n, b, dict(passed=False, cents=err))[0].stop

        self.assertLess(move(45), b.stop)
        self.assertGreater(move(-45), b.stop)
        learner.hear(1, n, replace(b, stop=0.036), dict(passed=True))
        other, _ = learner.propose(6, self.notes[6])
        self.assertEqual(other.stop, 0.036)
        self.assertEqual(other.direction, -b.direction)
        self.assertEqual(other.duration, 2)

    def test_no_false_graduation_or_invalid_score(self):
        path = self.folder.parent / "limited"
        with contextlib.redirect_stdout(io.StringIO()):
            result, _ = train(
                dict(self.score, bars=[[["B4", 2], ["D5", 2]]]),
                path,
                limit=1,
                physical=False,
            )
        self.assertFalse(result["passed"])
        self.assertFalse((path / "performance.wav").exists())
        self.assertIn("impact", result["rows"][-1]["event"])
        for bars in [[], [[["D5", 2]]], [[["F6", 2], ["C5", 2]]]]:
            with self.assertRaises(ValueError):
                read_score(dict(self.score, bars=bars))
        with self.assertRaises(ValueError):
            perform([Bow(OPEN, 1, stop=0.31)])
