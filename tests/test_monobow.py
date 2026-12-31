import hashlib
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile

from monobow.build import enrich
from monobow.learner import FIRST, Player, aggregate, decode, encode
from monobow.listener import listen
from monobow.physics import TENSION, Rig, Stroke, play
from monobow.train import TRAIN, blind_set, held_out, record

# A reference fixture. The autonomous player never imports this file.
REF = Stroke(
    0.10704218931858972,
    0.208,
    0.05579259245799223,
    0.10407767793316311,
    0.8810635972912011,
)


class Coupling(unittest.TestCase):
    def test_no_contact_no_sound(self):
        a, t = play(replace(REF, load=-0.5))
        self.assertEqual(np.count_nonzero(t[:, 4]), 0)
        self.assertEqual(np.count_nonzero(a), 0)
        self.assertFalse(listen(a)[0]["passed"])

    def test_no_rosin_no_excitation(self):
        a, t = play(REF, Rig(mu=0))
        self.assertGreater(t[:, 4].max(), 0.0)
        self.assertFalse(np.any(t[:, 7]))
        self.assertFalse(np.any(a))

    def test_reaction_back_to_mujoco(self):
        a, t = play(REF)
        b, u = play(REF, feedback=False)
        self.assertGreater(np.abs(t[:, 7]).max(), 0.01)
        self.assertGreater(np.max(abs(t[:, 0] - u[:, 0])), 1.0e-6)
        self.assertFalse(np.allclose(a, b))

    def test_force_regulation(self):
        r = Rig(height=0.000032)

        def error(flag):
            _, t = play(REF, r, regulate=flag)
            return abs(np.mean(t[400:-200, 4]) - REF.load)

        self.assertLess(error(True), error(False) / 10)

    def test_pitch_follows_tension(self):
        a, _ = play(REF, Rig(tension=TENSION * 1.06))
        m = listen(a)[0]
        self.assertAlmostEqual(m["pitch"], 440 * np.sqrt(1.06), delta=1.0)
        self.assertFalse(m["passed"])

    def test_success_and_failure(self):
        for s, expected in [(FIRST, False), (REF, True)]:
            a, t = play(s)
            m, _ = listen(a)
            self.assertEqual(a.shape, (60000,))
            self.assertEqual(t.shape, (2500, 10))
            self.assertEqual(m["frames"], 100)
            self.assertEqual(m["passed"], expected)
            self.assertEqual(m["hits"], 100 if expected else 0)
            if expected:
                self.assertAlmostEqual(m["pitch"], 440.0, delta=0.2)
                self.assertFalse(listen(a * 0.05)[0]["passed"])
                a[0] = 1.0
                self.assertFalse(listen(a)[0]["passed"])

    def test_outside_envelope(self):
        with self.assertRaises(ValueError):
            play(replace(REF, speed=0.8))
        with self.assertRaises(ValueError):
            listen(np.full(24000, np.nan))

    def test_record_and_replay(self):
        with TemporaryDirectory() as d:
            out = Path(d)
            r = record(out, "ref", REF, Rig())
            rate, x = wavfile.read(out / "ref.wav")
            self.assertEqual(r["pcm_hash"], hashlib.sha256(x.tobytes()).hexdigest())
            enrich(out, r, rate, 2.5)
            self.assertEqual(len(r["motion"]), 250)
            self.assertEqual(len(r["ear"]), 123)
            wavfile.write(out / "ref.wav", rate, np.zeros_like(x))
            with self.assertRaises(ValueError):
                enrich(out, r, rate, 2.5)


class Policy(unittest.TestCase):
    def test_separate_environments(self):
        self.assertEqual(len(set(TRAIN + held_out() + blind_set())), 39)
        self.assertEqual(blind_set(), blind_set())

    def test_bounds(self):
        np.testing.assert_allclose(
            encode(decode(np.linspace(-0.5, 1.5, 5))), [0, 0, 0.5, 1, 1], atol=1e-10
        )

    def test_keep_reliable_action(self):
        p = Player(17)
        with self.assertRaises(ValueError):
            p.tell([])
        p.ask()
        with self.assertRaises(RuntimeError):
            p.ask()
        report = dict(
            passed=True,
            score=70,
            pitch=440,
            level=-25,
            sigma=0.4,
            p95=2,
            fundamental=0.8,
        )
        p.tell([report] * 3)
        p.ask()
        r = p.tell([dict(report, score=99, passed=False)] * 3)
        self.assertEqual(r["best"], 1)
        self.assertEqual(sum(r["counts"]), 1)
        self.assertAlmostEqual(aggregate([dict(score=s) for s in (20, 60, 100)]), 36.0)

    def test_feedback_alters_next_action(self):
        def next_stroke(level):
            p = Player(14)
            p.ask()
            p.tell(
                [
                    dict(
                        passed=False,
                        score=10,
                        pitch=440,
                        level=level,
                        sigma=2,
                        p95=30,
                        fundamental=0.25,
                    )
                ]
            )
            return p.ask()[0]

        self.assertEqual(next_stroke(-40), next_stroke(-40))
        self.assertGreater(next_stroke(-40).load, next_stroke(-22).load)
