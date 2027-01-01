"""Causality, independent physics draws, transfer and vetoes."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from monobow.conditions import World, acquire
from monobow.explore import playable
from monobow.hand import RANGES
from monobow.listener import features
from monobow.memory import SkillBank
from monobow.online import Monitor
from monobow.rehearsal import consolidate
from monobow.seek import Skill
from monobow.solo import read_score
from monobow.string import SR
from monobow.transfer import gesture
from monobow.violin import Body
from tests.test_freebow import result


class MemoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lesson = result("recital")
        cls.notes = read_score(cls.lesson["score"])
        cls.bank = SkillBank.learn(cls.lesson)
        cls.actions = [gesture(r["bow"]) for r in cls.lesson["rows"] if r["run"]]

    def test_unordered_recall(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "memory.json"
            self.bank.save(file)
            data = json.loads(file.read_text())
        entries = data["entries"]
        self.assertEqual(sum(e["wins"] for e in entries), 94)
        self.assertEqual(sum(e["trials"] for e in entries), 376)
        self.assertEqual(sum(sum(e["failures"].values()) for e in entries), 282)
        self.assertTrue(
            all(
                not set(e) & {"index", "bar", "beat", "position", "next"}
                for e in entries
            )
        )
        entries.reverse()
        self.assertEqual(SkillBank(data).plan(self.notes, 0.179), self.actions)
        self.assertTrue(data["strategies"]["grip"])
        self.assertEqual(self.bank.plan([self.notes[0]], 0.179), [self.actions[0]])
        self.assertTrue(
            all(
                playable(b, 0.16, 0.179)
                for b in self.bank.rank(self.notes[0], 0.16, None, 0.179)
            )
        )

    def test_new_score_order_and_missing_note(self):
        notes = [self.notes[i] for i in [2, 0, 1, 6, 3, 8, 0]]
        plan = self.bank.plan(notes, 0.179)
        for n, b in zip(notes, plan, strict=True):
            self.assertEqual(b.duration, n.duration)
        self.assertEqual(plan[0].stop, self.actions[2].stop)
        with self.assertRaisesRegex(ValueError, "No certified stroke"):
            self.bank.plan([replace(notes[0], name="F#6", hz=1479.977691)], 0.179)

    def test_rejected_and_uncertified_lessons(self):
        bad = result("recital")
        bad["gate"]["stable_min"] = 0.5
        with self.assertRaises(ValueError):
            SkillBank.learn(bad)
        row = next(r for r in bad["rows"] if r["run"])
        bank = SkillBank()
        n, b = self.notes[0], self.actions[0]
        bank.observe(n, 0, None, b, row["audio"], False, "unsafe")
        self.assertEqual(bank.rank(n, 0, None, 0.179), [])
        with self.assertRaises(ValueError):
            bank.observe(n, 0, None, b, row["audio"], False, "unsafe", certified=True)
        with self.assertRaises(ValueError):
            consolidate(bank, [n], [[dict(bow=row["bow"])]], [dict(passed=False)])
        self.assertEqual(bank.rank(n, 0, None, 0.179), [])

    def test_repeated_failure_changes_rule_estimate(self):
        n, b = self.notes[0], self.actions[0]
        good = next(r["audio"] for r in self.lesson["rows"] if r["run"])
        bank = SkillBank()
        bank.observe(n, 0, None, b, good, False, "grasp", after="grip")
        bank.observe(n, 0, None, b, good, True, "grasp", certified=True, after="grip")
        self.assertEqual(
            bank.data["strategies"]["grip"]["grasp"], {"trials": 2, "passed": 1}
        )
        self.assertEqual(bank.rank(n, 0, None, 0.179), [b])


class OnlineTests(unittest.TestCase):
    def setUp(self):
        self.b = gesture(next(r["bow"] for r in result("recital")["rows"] if r["run"]))
        self.monitor = Monitor(370, 0.01033, recatch=True)
        self.monitor.start(self.b)

    def test_chunking_preserves_every_sample(self):
        signal = np.random.default_rng(47).normal(size=96000)
        ref = Body().emit(signal)
        mic = Body()
        streamed = np.concatenate([mic.emit(x) for x in np.split(signal, 50)])
        np.testing.assert_array_equal(streamed, ref)

    def test_pitch_control_is_causal_and_bounded(self):
        m = self.monitor
        for cents, sign in ((20, -1), (-20, 1)):
            m.start(self.b)
            signal = 0.085 * np.sin(
                2 * np.pi * 370 * 2 ** (cents / 1200) * np.arange(12 * 480) / SR
            )
            for i, part in enumerate(np.split(signal, 12)):
                if i < 11:
                    self.assertEqual(m.control(i * 20, 0.1, 0.16), (0.1, 0.16, 0))
                m.observe(part)
            self.assertEqual(m.events[0]["ms"], 220)
            self.assertEqual(m.control(220, 0.1, 0.16)[2], 0)
            bias = m.control(240, 0.1, 0.16)[2]
            self.assertGreater(sign * bias, 0)
            self.assertLessEqual(abs(bias), 0.003)
            lo, hi = RANGES[self.b.finger - 1]
            self.assertTrue(lo <= self.b.stop + bias <= hi)
            self.assertEqual(m.control(990, 0.1, 0.16)[2], 0)
        with self.assertRaises(ValueError):
            m.observe(np.zeros(1024))

    def test_weak_fundamental_requires_observation(self):
        m = self.monitor
        t = np.arange(10 * 480) / SR
        signal = 0.085 * np.sin(2 * np.pi * 740 * t)
        for part in np.split(signal, 10):
            m.observe(part)
        self.assertEqual([e["kind"] for e in m.events], ["slip"])
        self.assertEqual(m.control(200, 0.1, 0.16), (0.1, 0.16, 0))
        self.assertLess(m.control(223, 0.1, 0.16)[0], 0.02)
        self.assertAlmostEqual(
            sum(m.control(k, 0.1, 0.16)[1] for k in range(1000)), 160
        )
        m.start(self.b)
        self.assertEqual(m.control(223, 0.1, 0.16), (0.1, 0.16, 0))
        self.assertEqual(m.events, [])

    def test_balanced_level_pulse_does_not_change_bow_travel(self):
        from monobow.physics import smooth

        with self.assertRaises(ValueError):
            Monitor(370, 0.01, balanced=True, recatch=True)
        for duration in (0.5, 1.0, 1.5, 2.0):
            for speed in (0.081, 0.18, 0.266):
                b = replace(
                    self.b,
                    stroke=replace(self.b.stroke, speed=speed),
                    duration=duration,
                )
                m = Monitor(370, 0.01, balanced=True)
                m.start(b)
                for _ in range(15):
                    m.observe(np.zeros(480))
                delta = []
                for k in range(round(duration * 1000)):
                    v = m.control(k, 0.1, speed)[1]
                    self.assertLessEqual(v, 0.27)
                    self.assertGreaterEqual(v, 0.08)
                    fraction = smooth((k / 1000 - b.onset) / b.stroke.attack) * smooth(
                        (duration - k / 1000 - b.cutoff) / 0.106
                    )
                    delta.append(fraction * (v - speed))
                self.assertAlmostEqual(sum(delta), 0.0, places=11)
                if duration >= 1:
                    self.assertGreater(max(delta), 0)
                    self.assertLess(min(delta), 0)

    def test_no_correction_on_open_string_or_silence(self):
        self.monitor.start(replace(self.b, finger=0, stop=0, force=0))
        for _ in range(18):
            self.monitor.observe(np.zeros(480))
        self.assertNotIn("pitch", [e["kind"] for e in self.monitor.events])
        self.assertTrue(
            all(np.isfinite(x).all() for x in features(np.zeros((1, 960)), SR, 370))
        )


class FieldTests(unittest.TestCase):
    def test_independent_draws_and_measured_play(self):
        a = World.draw(53000)
        self.assertEqual(a, World.draw(53000))
        self.assertNotEqual(a, World.draw(53001))
        for seed in [-1, 2**32]:
            with self.assertRaises(ValueError):
                World.draw(seed)
        data = result("recital")
        rig, _ = acquire(a, Skill(**data["pickup"]["skill"]))
        self.assertGreater(rig.found.views, 2)
        self.assertEqual(rig.rails, 0)
        self.assertEqual(rig.m.neq, 0)
        self.assertAlmostEqual(rig.mass, 0.031 * a.mass_scale)
        self.assertGreater(rig.air_min, 0)
        b = gesture(next(r["bow"] for r in data["rows"] if r["run"]))
        observed = rig.fork()
        observed.monitor = Monitor(370, 0.01033, enabled=False)
        w, tr = rig.play(b)
        mic, controlled = observed.play(b)
        self.assertTrue(observed.monitor.samples)
        self.assertEqual(observed.monitor.events, [])
        np.testing.assert_array_equal(mic, w)
        np.testing.assert_array_equal(controlled, tr)
