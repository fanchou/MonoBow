"""A better attack cannot buy an unchecked loss two notes later."""

import json
import unittest
from dataclasses import replace
from pathlib import Path

from monobow.coordination import (
    FORMAT,
    MEMORY,
    RECIPES,
    Coordinator,
    GuardedCoordinator,
    adjust,
    choose_schedule,
    recent,
    reserve,
)
from monobow.listener import GATES
from monobow.phrase import context, signals
from monobow.transfer import gesture
from tools.coordination_report import Verification, streaks
from tools.coordination_train import segments
from tools.debut_report import BASE, NOTES
from tools.field_audit import run


def sound(f=0.55, slip=0.7):
    return dict(
        audio=dict(stable=1, fundamental=f, p95=2),
        slip_mm=slip,
        load_N=0.51,
        peak_N=0.24,
        unloaded=0,
        passed=True,
        grip=True,
        phrase=dict(reason="unsupported", code=0),
    )


class Coordination(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = json.loads((BASE / "recital.json").read_bytes())
        cls.plan = [gesture(r["bow"]) for r in data["rows"] if r["run"]][:5]
        cls.phrase = dict(
            format="monobow.phrase/1",
            gate=GATES,
            horizon=3,
            params=dict(width=1, threshold=0.04),
            examples=[],
        )

    def setUp(self):
        self.example = dict(
            offsets=[0, 1, 2],
            score=context(NOTES[:5], self.plan),
            state=recent([signals(sound())] * 4),
            effects=[[[1, 1, 1]] + [[0, 1, 0]] * 4, None, None, None],
        )
        self.policy = dict(
            format=FORMAT,
            memory=MEMORY,
            gate=GATES,
            recipes=RECIPES,
            params=dict(width=1.5, minimum=0.04, penalty=0.5),
            examples=[self.example] * 6,
        )

    def player(self):
        p = Coordinator(self.phrase, self.policy)
        for _ in range(4):
            p.observe(sound())
        return p

    def test_cannot_trade_one_note_for_a_later_loss(self):
        self.example["effects"][0][2] = [-1, 0, -1]
        ns = [(0, 0, self.example)] * 6
        self.assertEqual(
            choose_schedule(ns, **self.policy["params"], immediate=True)[0], 1
        )
        self.assertEqual(choose_schedule(ns, **self.policy["params"])[0], 0)

    def test_guard_cannot_start_a_schedule_with_one_observation(self):
        self.example["state"] = recent([signals(sound())])
        p = GuardedCoordinator(self.phrase, self.policy)
        p.observe(sound())
        b, d = p.choose(NOTES[:5], self.plan)
        self.assertEqual(d["code"], 0)
        self.assertEqual(d["vetoed"], 1)
        self.assertEqual(b, self.plan[0])

    def test_sustained_support_requires_measured_low_load(self):
        from dataclasses import asdict

        from monobow.steady import SupportedStroke

        template = asdict(self.plan[0])
        template.update(
            stroke=self.plan[0].stroke,
            direction=-1,
            duration=2,
            depth=0.001,
            brace=1.7,
            squeeze=5.55,
        )
        b = SupportedStroke(**template)
        p = GuardedCoordinator(self.phrase, self.policy)
        p.observe(dict(sound(), load_N=0.65))
        self.assertEqual(p.choose(NOTES[:1], [b])[0], b)
        p.observe(dict(sound(), load_N=0.40))
        out, _ = p.choose(NOTES[:1], [b])
        self.assertEqual(out.squeeze, 5.95)
        self.assertEqual(out.stroke, b.stroke)
        self.assertEqual(
            p.choose(NOTES[:1], [replace(b, brace=0)])[0].squeeze, b.squeeze
        )

    def test_protected_evaluation_rejects_used_scenes(self):
        from tools.coordination_report import audit

        with self.assertRaisesRegex(ValueError, "retest"):
            audit(Path("."), 64000, True)

    def test_frozen_policy_and_transfers(self):
        from tools.coordination_report import Verification
        from tools.coordination_train import SEEDS

        frozen = Verification().model
        self.assertTrue(set(SEEDS) <= set(frozen["development"]))
        self.assertTrue(set(range(62000, 62006)) <= set(frozen["development"]))
        self.assertTrue(
            all("seed" not in e and "first" not in e for e in frozen["examples"])
        )
        self.assertIsNotNone(frozen["validation"][0]["quality"])

    def test_unsafe_or_insufficient_support(self):
        ns = [(0, 0, self.example)] * 4
        self.assertEqual(choose_schedule(ns, **self.policy["params"])[0], 0)
        ns.append((0, 0, dict(self.example, effects=[None] * 4)))
        self.assertEqual(choose_schedule(ns, **self.policy["params"])[0], 0)

    def test_recent_sound_and_touch_change_each_command(self):
        b = self.plan[0]

        def command(f, slip):
            return adjust(b, b, 1, [signals(sound(f, slip))] * 3)

        x = command(0.55, 0.7)
        self.assertNotEqual(x, command(0.30, 0.7))
        self.assertNotEqual(x, command(0.55, 1.76))
        self.assertEqual(b, command(0.55, 1.86))
        self.assertEqual(b, replace(x, stroke=b.stroke))
        self.assertEqual(
            b.stroke, replace(x.stroke, load=b.stroke.load, accent=b.stroke.accent)
        )

    def test_commit_only_after_observation_and_limit_history(self):
        p = self.player()
        b, d = p.choose(NOTES[:5], self.plan)
        self.assertEqual(d["code"], 1)
        self.assertEqual((b, d), p.choose(NOTES[:5], self.plan))
        self.assertFalse(p.pending)
        p.observe(dict(sound(), phrase=d))
        self.assertEqual(p.pending, {0: 1, 1: 1})
        self.assertEqual(len(p.history), 4)
        _, next_action = p.choose(NOTES[1:5], self.plan[1:])
        self.assertEqual(next_action["reason"], "continue")
        p.observe(dict(sound(slip=1.90), phrase=next_action))
        self.assertFalse(p.pending)
        self.assertEqual(p.choose(NOTES[2:5], self.plan[2:])[1]["reason"], "grip")

    def test_score_suffix_mismatch(self):
        p = self.player()
        alt = self.plan[:-1] + [
            replace(self.plan[-1], direction=-self.plan[-1].direction)
        ]
        self.assertEqual(p.choose(NOTES[:5], alt)[0], self.plan[0])
        self.assertEqual(p.choose(NOTES[:4], self.plan[:4])[0], self.plan[0])

    def test_replicated_policy_excludes_all_previous_worlds(self):
        verifier = Verification(True, True)
        data = verifier.model
        self.assertEqual(data["retained"], 2)
        for first in (63000, 64000, 65000, 66000):
            self.assertTrue(set(range(first, first + 6)) <= set(data["development"]))
        self.assertTrue(
            all(sum(x is not None for x in e["effects"]) <= 1 for e in data["examples"])
        )

    def test_screened_actions_require_the_hand_guard(self):
        with self.assertRaisesRegex(ValueError, "Unverified"):
            Verification(False, True)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            Coordinator(self.phrase, dict(self.policy, gate={}))
        with self.assertRaises(ValueError):
            self.player().observe(sound(float("nan")))
        with self.assertRaises(ValueError):
            adjust(self.plan[0], self.plan[0], 5, [signals(sound())])
        self.assertFalse(reserve([]))
        for key, val in (
            ("unloaded", 1),
            ("grip", False),
            ("load_N", 0.05),
            ("peak_N", 1.01),
        ):
            self.assertFalse(reserve([signals(dict(sound(), **{key: val}))]))

    def test_feedback_veto_is_not_a_rehearsal(self):
        with self.assertRaisesRegex(ValueError, "revised first-take"):
            run(
                64000,
                lesson=BASE / "recital.json",
                out=Path("."),
                coordination=Path("dummy"),
            )

    def test_continuation_is_included_after_last_change(self):
        spans = segments()
        self.assertIn(10, spans)
        for i, actions in spans.items():
            self.assertLessEqual(actions[-1], 2)
            self.assertLess(i + actions[-1] + 2, len(NOTES))

    def test_chain_overlap_and_tail(self):
        r = streaks([True] * 4 + [False, True, False, False])
        self.assertEqual((r["triples"], r["longest"], r["possible"]), (2, 4, 6))
        self.assertEqual(r["cascade_starts"], [5, 7])
        self.assertEqual(streaks([])["possible"], 0)

    def test_forged_entry_rejected_before_reading_wav(self):
        with self.assertRaisesRegex(ValueError, "Changed entry"):
            Verification.check_pair([], [{"rows": [{"entry": n}]} for n in (0, 1)])

    def test_no_hidden_widening_of_attack_limits(self):
        for b in self.plan:
            for action in range(1, len(RECIPES) + 1):
                for v in (0.05, 0.16, 0.235):
                    x = replace(b, stroke=replace(b.stroke, load=v))
                    a = adjust(x, x, action, [signals(sound())])
                    self.assertTrue(0.05 <= a.stroke.load <= 0.235)
                    self.assertTrue(0.5 <= a.stroke.accent <= 1.5)
                    self.assertEqual(a.stroke.distance, x.stroke.distance)
                    self.assertEqual(a.stroke.speed, x.stroke.speed)
