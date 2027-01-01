"""Verify the causal input boundary and frozen-rule provenance independently."""

import json
import unittest
from dataclasses import replace
from pathlib import Path

from monobow.listener import GATES
from monobow.traction import PROFILES, Policy, TractionMonitor, cue, prepare_crossings
from monobow.transfer import gesture
from tools.field_audit import run
from tools.traction_fit import BASE, FROZEN, POLICY, SEEDS, TRAIN, choose, fit


class WithinStroke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = json.loads(FROZEN.read_bytes())
        cls.plan = [
            gesture(r["bow"])
            for r in json.loads((BASE / "recital.json").read_bytes())["rows"]
            if r["run"]
        ]
        cls.b = cls.plan[0]

    def test_frozen_policy_reproduced(self):
        self.assertEqual(fit(TRAIN.read_bytes()), self.model)
        self.assertTrue(self.model["rules"])
        self.assertEqual(self.model["gate"], GATES)
        self.assertTrue(set(SEEDS) <= set(self.model["development"]))

    def test_wrong_profile_rejected(self):
        with self.assertRaises(ValueError):
            Policy(dict(self.model, profiles=self.model["profiles"][1:]))

    def test_training_scene_not_eligible_for_first_take(self):
        with self.assertRaisesRegex(ValueError, "development leakage"):
            run(
                SEEDS[0],
                lesson=BASE / "recital.json",
                out=Path("."),
                mode="debut",
                profile=BASE / "adaptation-profile.json",
                policy=BASE / "selection-policy.json",
                tone=BASE / "resonance-policy.json",
                debut=BASE / "debut-revised.json",
                clear_rack=True,
                phrase=POLICY,
                traction=FROZEN,
            )

    def test_decision_needs_two_frames_and_drift_reserve(self):
        b = replace(self.b, angle=-0.12, duration=1)
        a = [(180, 1, -27, 0.95, 0.11), (200, 2, -26, 0.99, 0.16)]
        self.assertIsNotNone(cue(b, a, 1.49))
        for v in (None, 1.5, 1.99, -0.5, float("nan")):
            self.assertIsNone(cue(b, a, v))
        self.assertIsNone(cue(b, a[:1], 0.5))
        self.assertIsNone(cue(replace(b, duration=0.5), a, 0.5))
        self.assertIsNone(cue(b, a + [(220, 1, -25, 0.98, 0.20)], 0.5))

    def test_unsafe_alternative_is_never_selected(self):
        item = dict(
            baseline=dict(outcome="fundamental", stable=0),
            trials=[dict(outcome="ok", slip_mm=1, stable=1) for _ in PROFILES],
        )
        self.assertIsNone(choose([(1, item), (1, item)]))
        self.assertIsNotNone(choose([(1, item), (2, item)]))
        self.assertIsNone(
            choose(
                [
                    (1, item),
                    (2, item),
                    (3, dict(item, trials=[dict(outcome="unsafe") for _ in PROFILES])),
                ]
            )
        )

    def test_settle_vetoes_rapidly_improving_or_very_weak_attacks(self):
        conservative = Policy(self.model, conservative=True)
        for f, rise in ((0.04, 0.02), (0.21, 0.14), (0.46, 0.00)):
            self.assertIsNone(conservative([-0.12, f, rise, 0.057]))
        self.assertIsNotNone(conservative([-0.12, 0.22, 0, 0.057]))

    def test_speed_integral_and_position_limits(self):
        from monobow.resonance import command

        for offset, load, swing, gain, span in PROFILES:
            m = TractionMonitor(330, 0.1, {}, guard=True, policy=lambda _: None)
            b = self.b
            m.start(b)
            m.profile = (offset, load, swing, gain, span)
            m.action = command(b, dict(offset_mm=offset, pressure_N=load, swing=swing))
            delta = 0
            for k in range(200, round(1000 * b.duration)):
                p, s, _ = m.control(k, b.stroke.load, b.stroke.speed)
                self.assertTrue(0.02 - 1e-12 <= p <= 0.36)
                self.assertTrue(0.08 <= s <= 0.27)
                self.assertTrue(0.025 <= m.bridge(k, b.stroke.distance) <= 0.085)
                delta += s - b.stroke.speed
            self.assertAlmostEqual(delta, 0, places=11)
            self.assertEqual(m.bridge(k, b.stroke.distance), b.stroke.distance)
            self.assertAlmostEqual(p, b.stroke.load)

    def test_release_only_for_supported_reversal(self):
        a = replace(
            self.plan[29],
            duration=2,
            direction=1,
            angle=-0.36,
            squeeze=5.3,
            balance=0.03,
        )
        b = replace(
            self.plan[30],
            angle=-0.12,
            direction=-1,
            squeeze=4.8,
            balance=0.0,
            brace=1.0,
        )
        early = prepare_crossings([a, b])
        self.assertEqual(early[0].release_force, b.squeeze)
        self.assertEqual(early[0].release_balance, b.balance)
        self.assertEqual(early[1], b)
        self.assertEqual(early[0].stroke, a.stroke)
        self.assertEqual(prepare_crossings(early), early)
        for nxt in (
            replace(b, brace=0.0),
            replace(b, direction=1),
            replace(b, angle=a.angle),
        ):
            self.assertEqual(prepare_crossings([a, nxt]), [a, nxt])

    def test_controls_require_a_grip_sensor(self):
        with self.assertRaises(ValueError):
            TractionMonitor(330, 0.1, {}, guard=False, policy=Policy(self.model))

    def test_no_training_fork_in_first_take(self):
        with self.assertRaisesRegex(ValueError, "continuous phrase"):
            run(61000, lesson=BASE / "recital.json", out=Path("."), traction=FROZEN)
