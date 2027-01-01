"""Causality, bounded motion, independent policy fitting and acoustic evidence."""

import copy
import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.listener import GATES
from monobow.melody import pcm
from monobow.physics import smooth
from monobow.resonance import DECIDE_MS, ToneMonitor, eligible, load_rules
from monobow.string import SR
from monobow.transfer import gesture
from tools.field_audit import run
from tools.field_report import NOTES
from tools.resonance_fit import fit, proposals, rank
from tools.resonance_report import CUT, decision, digest, effect

BASE = Path(__file__).resolve().parents[1] / "evidence"


def read(name):
    return json.loads((BASE / (name + ".json")).read_bytes())


class ReactionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = gesture(next(r["bow"] for r in read("recital")["rows"] if r["run"]))
        cls.hz = NOTES[0].hz
        cls.rules = {cls.b.angle: proposals()[3]}

    def setUp(self):
        self.m = ToneMonitor(self.hz, 0.01, self.rules)
        self.m.start(self.b)

    def source(self):
        t = np.arange(CUT) / SR * 2 * np.pi * self.hz
        # A stable, audible pitch with a stronger second harmonic.
        return pcm(0.04 * np.sin(t) + 0.07 * np.sin(2 * t))

    def test_prefix_causal_once_and_reset(self):
        wave = self.source()
        for j, chunk in enumerate(np.split(wave / 32767.0, 10)):
            self.assertEqual(self.m.events, [])
            self.assertEqual(self.m.control(j * 20, 0.1, 0.17), (0.1, 0.17, 0))
            self.assertEqual(self.m.bridge(j * 20, 0.05), 0.05)
            self.m.observe(chunk)
        self.assertEqual(len(self.m.events), 1)
        self.assertEqual(self.m.events[0]["ms"], DECIDE_MS)
        self.assertEqual(self.m.events, decision(wave, self.b, NOTES[0], self.rules))
        self.assertEqual(self.m.control(200, 0.1, 0.17), (0.1, 0.17, 0))
        self.assertEqual(self.m.bridge(200, 0.05), 0.05)
        self.assertLess(self.m.control(220, 0.1, 0.17)[0], 0.1)
        for chunk in np.split(wave / 32767.0, 10):
            self.m.observe(chunk)
        self.assertEqual(len(self.m.events), 1)
        self.m.start(self.b)
        self.assertIsNone(self.m.action)
        self.assertEqual(self.m.bridge(310, 0.05), 0.05)
        with self.assertRaises(ValueError):
            decision(wave[:-1], self.b, NOTES[0], self.rules)

    def test_short_quiet_unreliable_and_healthy_are_untouched(self):
        for b, w, rules in [
            (self.b, self.source(), {}),
            (replace(self.b, duration=0.5), self.source(), self.rules),
            (self.b, np.zeros(CUT, dtype=np.int16), self.rules),
            (
                self.b,
                pcm(0.08 * np.sin(2 * np.pi * self.hz * np.arange(CUT) / SR)),
                self.rules,
            ),
        ]:
            self.assertEqual(decision(w, b, NOTES[0], rules), [])
        for frame in [
            (200, None, -23, 0.95, 0.20),
            (200, 43, -23, 0.95, 0.20),
            (200, 0, -20, 0.65, 0.15),
            (180, 0, -21, 1, 0.2),
            (200, 0, -25, 1, 0.38),
        ]:
            self.assertFalse(eligible(self.b, frame))

    def test_equal_travel_bounded_controls_and_no_residual_shift(self):
        for shift in (0.025, 0.054, 0.085):
            for recipe in proposals():
                b = replace(
                    self.b,
                    stroke=replace(
                        self.b.stroke, distance=shift, attack=0.095, speed=0.18
                    ),
                    onset=0.126,
                )
                m = ToneMonitor(self.hz, 0.01, {b.angle: recipe})
                m.start(b)
                for chunk in np.split(self.source() / 32767.0, 10):
                    m.observe(chunk)
                self.assertIsNotNone(m.action)
                delta = 0.0
                for k in range(200, 1000):
                    load, v, _ = m.control(k, 0.14, 0.18)
                    d = m.bridge(k, shift)
                    self.assertTrue(0.019999 <= load <= 0.36 and 0.08 <= v <= 0.27)
                    self.assertTrue(0.025 <= d <= 0.085)
                    delta += (v - 0.18) * smooth((k / 1000 - b.onset) / b.stroke.attack)
                self.assertAlmostEqual(delta, 0, places=10)
                self.assertEqual((load, v, d), (0.14, 0.18, shift))

    def test_replacing_the_start_of_an_isolated_control_is_rejected(self):
        before = self.source()
        after = before.copy()
        after[0] += 1
        row = dict(without_tone=dict(pcm=digest(before)))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "off.wav"
            wavfile.write(path, SR, before)
            with self.assertRaisesRegex(ValueError, "isolated"):
                effect(after, NOTES[0], row, path)


class TrainingTests(unittest.TestCase):
    def test_independent_worlds_and_regression_veto(self):
        miss = dict(outcome="fundamental", stable=0.1)
        ok = dict(outcome="ok", stable=1)
        row = dict(
            heard=[200, 1, -24, 1, 0.2], baseline=miss, trials=[ok] * len(proposals())
        )
        self.assertIsNone(rank([(1, row), (1, row)]))
        self.assertIsNotNone(rank([(1, row), (2, row)]))
        for bad in (miss, dict(outcome="unsafe"), dict(outcome="grip")):
            harmful = dict(row, baseline=ok, trials=[bad] * len(proposals()))
            self.assertIsNone(rank([(1, row), (2, row), (3, harmful)]))

    def test_frozen_fit_and_excluded_scenes(self):
        history = read("resonance-training")
        p = fit(history)
        self.assertEqual(p, read("resonance-policy"))
        self.assertEqual(p["gate"], GATES)
        self.assertEqual(
            p["policy_sha256"],
            hashlib.sha256((BASE / "selection-policy.json").read_bytes()).hexdigest(),
        )
        self.assertTrue(load_rules(p))
        self.assertFalse(set(range(56000, 56006)) & set(p["development"]))
        with self.assertRaisesRegex(ValueError, "Unseen"):
            run(
                55001,
                lesson=BASE / "recital.json",
                out=BASE,
                mode="resonant",
                profile=BASE / "adaptation-profile.json",
                policy=BASE / "selection-policy.json",
                tone=BASE / "resonance-policy.json",
            )
        for variation in ("duplicate", "missing", "unsafe"):
            invalid = copy.deepcopy(history)
            rows = invalid["worlds"][0]["samples"]
            if variation == "duplicate":
                rows.append(rows[0])
            elif variation == "missing":
                rows[0]["trials"].pop()
            else:
                rows[0]["trials"][0].update(outcome="ok", stable=1, slip_mm=2.01)
            with self.assertRaises(ValueError):
                fit(invalid)

    def test_invalid_motor_policy_is_rejected(self):
        original = read("resonance-policy")
        for key, value in (
            ("swing", 2),
            ("pressure_N", 1),
            ("offset_mm", 13),
            ("threshold", 0.45),
            ("angle", 0),
        ):
            bad = copy.deepcopy(original)
            bad["rules"][0][key] = value
            with self.assertRaises(ValueError):
                load_rules(bad)


class FollowUpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = read("recital")
        cls.b = gesture([r for r in data["rows"] if r["run"]][29]["bow"])
        cls.slope = next(
            s["slope"] for s in data["stations"] if s["angle"] == cls.b.angle
        )
        cls.note = NOTES[29]

    def test_slip_veto_is_causal_and_cannot_linger(self):
        m = ToneMonitor(
            self.note.hz, self.slope, {self.b.angle: proposals()[3]}, guard=True
        )
        t = np.arange(CUT) / SR * 2 * np.pi * self.note.hz
        wav = pcm(0.04 * np.sin(t) + 0.07 * np.sin(2 * t))
        for slip, action in ((1.5, "veto"), (1.499, "tone"), (1.96, "veto")):
            m.start(self.b)
            self.assertIsNone(m.slip_mm)
            for j, chunk in enumerate(np.split(wav / 32767.0, 10)):
                m.sense_grip((slip if j == 9 else 0) / 1000)
                self.assertEqual(m.events, [])
                m.observe(chunk)
            self.assertEqual(
                m.events, decision(wav, self.b, self.note, m.rules, slip_mm=slip)
            )
            self.assertEqual(m.events[0]["kind"], action)
            if action == "veto":
                self.assertIsNone(m.action)
                self.assertEqual(m.control(222, 0.1, 0.17), (0.1, 0.17, 0.0))
        m.start(self.b)
        with self.assertRaisesRegex(ValueError, "grip observation"):
            for chunk in np.split(wav / 32767.0, 10):
                m.observe(chunk)

    def test_finger_response_tracks_centre_without_flattening_vibrato(self):
        from monobow.hand import RANGES
        from monobow.intonation import VibratoMonitor

        m = VibratoMonitor(self.note.hz, self.slope, {})
        b = self.b
        self.assertGreater(b.depth, 0)
        m.start(b)
        # Simulate exactly the intended pitch modulation on the steady plateau.
        for k in range(601):
            m.control(k, 0.1, 0.17)
        m.end = 600
        scale = 1200 / np.log(2) * self.note.hz * self.slope
        vib = scale * b.depth * np.sin(2 * np.pi * b.rate * 0.578)
        self.assertGreater(abs(vib), 4)
        m.center_pitch(vib, 0.99)
        m.center_pitch(vib - 17, 0.75)
        self.assertFalse(m.events)
        m.center_pitch(vib - 17, 0.99)
        self.assertTrue(m.events[-1]["phase"])
        self.assertAlmostEqual(m.events[-1]["cents"], -17, places=5)
        self.assertEqual(m.control(600, 0.1, 0.17)[2], 0.0)
        self.assertTrue(0 < m.bias <= 0.00155)
        lo, hi = RANGES[b.finger - 1]
        self.assertTrue(lo + b.depth <= b.stop + m.bias <= hi - b.depth)
        self.assertEqual(m.control(1990, 0.1, 0.17)[2], 0.0)
        m.start(b)
        self.assertEqual((m.tracking, m.commands, m.events), (False, [], []))

    def test_release_ramp_does_not_replace_the_attack_or_sustain(self):
        from dataclasses import asdict

        from monobow.steady import SteadyBow, prepare_release

        b = gesture(next(r["bow"] for r in read("recital")["rows"] if r["run"]))
        lead = prepare_release(b, 5.95, -0.05)
        self.assertEqual(gesture(asdict(lead)), lead)
        rig = SteadyBow()
        original = rig.fork()
        with self.assertRaisesRegex(ValueError, "Unsafe release"):
            rig.play(replace(lead, release_force=6.1))
        _, a = original.play(b)
        _, z = rig.play(lead)
        self.assertTrue(np.array_equal(a[:-74], z[:-74]))
        self.assertFalse(np.array_equal(a[-60:], z[-60:]))
        self.assertAlmostEqual(rig.squeeze, 5.95)
        self.assertAlmostEqual(rig.balance, -0.05)
        self.assertAlmostEqual(rig.x, original.x)
