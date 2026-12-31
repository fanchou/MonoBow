"""Interventions change contact, shift or oscillation while the score stays fixed."""

import json
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from monobow.melody import OPEN, pcm
from monobow.ode import Coach, audit, grade, score, verify_contacts
from monobow.physics import Stroke
from monobow.violin import STRINGS, TUNING, Gesture, Violin

ROOT = Path(__file__).resolve().parents[1]


class FourStrings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sheet, cls.notes = score()
        cls.data = json.loads((ROOT / "evidence/ode.json").read_text())
        cls.final = [r for r in cls.data["rows"] if r["run"]]

    def test_melody_and_certified_pcm(self):
        self.assertEqual(len(self.sheet["bars"]), 24)
        self.assertEqual(len(self.notes), 94)
        self.assertEqual(sum(n.duration for n in self.notes), 96)
        for low, high in zip(self.notes[30:62], self.notes[62:], strict=True):
            self.assertAlmostEqual(low.hz * 2, high.hz)
            self.assertEqual(low.duration, high.duration)
        self.assertEqual(self.sheet, self.data["score"])
        self.assertEqual([r["index"] for r in self.final], list(range(len(self.notes))))
        reports = audit(ROOT / "docs/media/ode.wav", self.notes)
        for a, row in zip(reports, self.final, strict=True):
            self.assertTrue(a["passed"])
            self.assertAlmostEqual(a["p95"], row["audio"]["p95"], places=5)
            self.assertEqual(a["hits"], row["audio"]["hits"])
        self.assertEqual(sum(a.get("vibrato", False) for a in reports), 6)
        self.assertEqual(sum(a["hits"] for a in reports), 2546)
        for r in self.data["rows"]:
            self.assertEqual("impact" in r["event"], not r["audio"]["passed"])
        with tempfile.TemporaryDirectory() as tmp:
            from scipy.io import wavfile

            path = Path(tmp) / "short.wav"
            wavfile.write(path, 24000, np.zeros(24000, np.int16))
            with self.assertRaises(ValueError):
                audit(path, self.notes)

    def test_angle_selects_contact_and_sound(self):
        from monobow.listener import listen

        rig = Violin()
        for i, a in enumerate((-0.34, -0.125, 0.125, 0.34)):
            # Keep the listener's pitch target fixed for all four probes.
            w, tr = rig.fork().play(Gesture(OPEN, 1, angle=a))
            self.assertAlmostEqual(listen(w)[0]["pitch"], TUNING[i], delta=1)
            self.assertGreater(tr[500, 36 + i], 0.09)
            self.assertEqual(np.count_nonzero(tr[500, 36:40]), 1)
        self.assertEqual(rig.d.time, 0)
        self.assertFalse(rig.left.any())
        self.assertFalse(rig.right.any())

    def test_same_pitch_requires_a_moving_stop(self):
        note = self.notes[29]
        params = self.final[29]["bow"].copy()
        action = Gesture(**{**params, "stroke": Stroke(**params["stroke"])})
        rig = Violin()

        def trial(g):
            w, tr = rig.fork().play(g)
            return grade(pcm(w), note)[0], tr

        good, tr = trial(action)
        self.assertTrue(good["passed"])
        self.assertEqual(STRINGS[int(tr[1000, 42])], "G")
        self.assertGreater(tr[1000, 35], 0.05)
        self.assertGreater(np.ptp(tr[400:-300, 10]), 0.002)
        self.assertGreater(tr[1000, 14], 0)
        self.assertLess(tr[:, 17].max(), 0.00006)
        self.assertLess(tr[:, 41].max(), 0.00006)
        self.assertEqual(np.count_nonzero(tr[1000, 36:40]), 1)
        unsafe = tr.copy()
        unsafe[1000, 37] = 0.03
        with self.assertRaisesRegex(ValueError, "Unexpected bow"):
            verify_contacts(unsafe, [action])
        straight, _ = trial(replace(action, depth=0, rate=0))
        self.assertTrue(straight["tone_passed"])
        self.assertFalse(straight["vibrato"])
        self.assertFalse(straight["passed"])
        wrong, _ = trial(replace(action, shift=0))
        self.assertLess(wrong["cents"], -250)
        self.assertFalse(wrong["passed"])
        neighbour, _ = trial(replace(action, angle=-0.125))
        self.assertLess(abs(neighbour["cents"]), 5)
        self.assertFalse(neighbour["vibrato"])

    def test_feedback_replay_without_state_access(self):
        coach = Coach(self.data["seed"])
        action = None
        for row in self.data["rows"]:
            if row["run"]:
                break
            note = self.notes[row["index"]]
            if action is None:
                action = coach.propose(note)
            b, rule = action

            self.assertEqual(asdict(b), row["bow"])
            self.assertEqual(rule, row["rule"])
            action = coach.hear(note, b, row["audio"])
        self.assertIsNone(action)
        self.assertEqual(len(coach.angles), 4)
        self.assertGreater(coach.osc[0], 0.001)
        self.assertGreater(coach.osc[1], 4.5)

    def test_checkpoint_and_ring_continuity(self):
        rig = Violin()
        first = Gesture(OPEN, 0.5, angle=-0.34)
        rig.play(first)
        self.assertTrue(rig.left[0].any())
        self.assertFalse(rig.left[1:].any())
        state = rig.fork()
        second = Gesture(OPEN, 0.5, direction=-1, angle=0.125)
        x, tx = rig.play(second)
        self.assertGreater(np.max(abs(x[:600])), 1e-6)
        y, ty = state.play(second)
        np.testing.assert_array_equal(tx, ty)
        np.testing.assert_array_equal(x, y)
        self.assertAlmostEqual(rig.d.time, 1)
        with self.assertRaises(ValueError):
            rig.play(replace(first, angle=0.7))
        with self.assertRaises(ValueError):
            rig.play(replace(first, depth=0.002))
