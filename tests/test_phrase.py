"""A continuous performance may consult the score but never its future signals."""

import json
import unittest
from dataclasses import replace

from monobow.listener import GATES
from monobow.phrase import (
    FORMAT,
    Phrase,
    context,
    evaluate,
    pressure,
    safe,
    signals,
    state,
)
from monobow.transfer import gesture
from tools.adaptation_report import combined, compare
from tools.field_audit import run
from tools.field_report import NOTES, STEPS
from tools.phrase_fit import BASE, POLICY, SEEDS, TRAIN, fit
from tools.phrase_report import continuity, exposure, replay


def feedback(fund=0.55, slip=0.7):
    return dict(
        audio=dict(stable=1, fundamental=fund, p95=2),
        slip_mm=slip,
        load_N=0.52,
        peak_N=0.21,
        unloaded=0,
        passed=True,
        grip=True,
    )


class Rolling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = json.loads((BASE / "recital.json").read_bytes())
        cls.plan = [gesture(r["bow"]) for r in source["rows"] if r["run"]][:3]

    def setUp(self):
        self.policy = dict(
            format=FORMAT,
            gate=GATES,
            horizon=3,
            params=dict(width=1, threshold=0.04),
            examples=[],
        )

    def add(self, fund, slip, action):
        example = dict(
            score=context(NOTES[:3], self.plan),
            state=state([signals(feedback(fund, slip))] * 3),
            effects={str(action): [1.0, 0.0, 0.0], str(-action): [-1.0, 0.0, 0.0]},
        )
        self.policy["examples"].extend([example] * 3)

    def choose(self, player):
        return player.choose(NOTES[:3], self.plan)[1]["action"]

    def test_sound_and_hand_select_different_pressure(self):
        for f, s in ((0.3, 0.7), (0.55, 1.15)):
            self.setUp()
            self.add(0.55, 0.7, -1)
            self.add(f, s, 1)
            p = Phrase(self.policy)
            self.assertEqual(self.choose(p), 0)
            for _ in range(3):
                p.observe(feedback())
            self.assertEqual(self.choose(p), -1)
            for _ in range(3):
                p.observe(feedback(f, s))
            self.assertEqual(self.choose(p), 1)
            self.assertEqual(len(p.history), 3)
            p.observe(feedback(f, 1.86))
            self.assertEqual(self.choose(p), 0)

    def test_future_score_matters_and_does_not_include_future_feedback(self):
        self.add(0.55, 0.7, 1)
        p = Phrase(self.policy)
        for _ in range(3):
            p.observe(feedback())
        self.assertEqual(self.choose(p), 1)
        future = self.plan.copy()
        future[-1] = replace(future[-1], direction=-future[-1].direction)
        self.assertEqual(p.choose(NOTES[:3], future)[1]["action"], 0)
        self.assertEqual(p.choose(NOTES[:2], future[:2])[1]["action"], 0)
        self.assertEqual(self.choose(p), 1)

    def test_carryover_can_reverse_single_attack_preference(self):
        examples = [
            ((0.0, 0.0, 0.0), {"1": [1.0, 0.0, -1.0], "-1": [0.4, 0.0, 0.4]})
        ] * 4
        self.assertEqual(evaluate(examples, 1, 0.1, horizon=1)[0], 1)
        self.assertEqual(evaluate(examples, 1, 0.1)[0], -1)
        examples.append(((0.0, 0.0, 0.0), {"-1": "unsafe"}))
        self.assertEqual(evaluate(examples, 1, 0.1)[0], 0)
        self.assertEqual(evaluate(examples[:2], 1, 0.1)[0], 0)

    def test_travel_and_rack_clearance_unchanged(self):
        for b in self.plan:
            for a in (-1, 0, 1):
                cmd = pressure(b, a)
                self.assertEqual(
                    replace(cmd, stroke=replace(cmd.stroke, load=b.stroke.load)), b
                )
                self.assertTrue(0.05 <= cmd.stroke.load <= 0.235)

    def test_reject_invalid_feedback_and_wrong_gate(self):
        with self.assertRaises(ValueError):
            Phrase(self.policy).observe(feedback(float("nan")))
        with self.assertRaises(ValueError):
            Phrase(dict(self.policy, gate={}))
        self.assertFalse(safe(signals(dict(feedback(), unloaded=1))))
        self.assertFalse(safe(signals(feedback(slip=2.0))))

    def test_reject_noncausal_choice_before_first_observation(self):
        self.add(0.55, 0.7, 1)
        with self.assertRaisesRegex(ValueError, "measured prefix"):
            replay([dict(feedback(), phrase={"action": 1})], self.plan, self.policy)

    def test_unsafe_previous_contact_veto_expires_after_window(self):
        self.add(0.55, 0.7, -1)
        player = Phrase(self.policy)
        player.observe(dict(feedback(), load_N=0))
        player.observe(feedback())
        player.observe(feedback())
        self.assertEqual(player.choose(NOTES[:3], self.plan)[1]["reason"], "grip")
        player.observe(feedback())
        self.assertEqual(self.choose(player), -1)

    def test_overlap_counted_once_at_last_command(self):
        data = dict(
            control=dict(played=8),
            debut=dict(played=9),
            changes={"2": {}, "3": {}},
            change=dict(recovered=[2, 5, 8], regressed=[3, 6]),
        )
        bands = exposure(data)
        self.assertEqual(bands["before"]["notes"], 1)
        self.assertEqual(bands["changed"], dict(notes=2, recovered=1, regressed=1))
        self.assertEqual(bands["next_two"], dict(notes=2, recovered=1, regressed=0))
        self.assertEqual(bands["later"], dict(notes=3, recovered=1, regressed=1))

    def test_state_reset_is_not_a_valid_transition(self):
        marks = [
            dict(
                steps=i * 4000, motion=("%02x" % i) * 32, waves=("%02x" % (i + 10)) * 32
            )
            for i in range(3)
        ]
        rows = [
            dict(entry=dict(a), exit=dict(b))
            for a, b in zip(marks[:-1], marks[1:], strict=True)
        ]
        self.assertEqual(continuity(rows), 1)
        for key in ("motion", "waves", "steps"):
            rows[1]["entry"] = dict(marks[1])
            rows[1]["entry"][key] = marks[0][key]
            with self.assertRaises(ValueError):
                continuity(rows)


class FrozenComparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = json.loads(POLICY.read_bytes())

    def test_frozen_learner_reproduces_and_excludes_development(self):
        self.assertEqual(self.policy, fit(TRAIN.read_bytes()))
        self.assertTrue(set(SEEDS) <= set(self.policy["development"]))
        training = json.loads(TRAIN.read_bytes())
        self.assertEqual(sum(len(w["examples"]) for w in training["worlds"]), 6 * 18)
        excluded = [
            (w["seed"], e["start"] + 1)
            for w in training["worlds"]
            for e in w["examples"]
            if not all(map(safe, w["history"][max(0, e["start"] - 3) : e["start"]]))
        ]
        self.assertEqual(excluded, [(58003, 43), (58003, 80)])
        self.assertEqual(len(self.policy["examples"]), 6 * 18 - len(excluded))
        with self.assertRaisesRegex(ValueError, "development leakage"):
            run(
                SEEDS[0],
                lesson=BASE / "recital.json",
                out=None,
                mode="debut",
                clear_rack=True,
                profile=BASE / "adaptation-profile.json",
                policy=BASE / "selection-policy.json",
                tone=BASE / "resonance-policy.json",
                debut=BASE / "debut-revised.json",
                phrase=POLICY,
            )

    def test_independent_complete_denominator(self):
        data = json.loads((BASE / "phrase.json").read_bytes())
        self.assertEqual(data["gate"], GATES)
        self.assertEqual(
            [c["world"]["seed"] for c in data["cases"]], list(range(59000, 59006))
        )
        for m, t in data["totals"].items():
            self.assertEqual(t, combined(data["cases"], m))
        for c in data["cases"]:
            self.assertNotIn(c["world"]["seed"], self.policy["development"])
            self.assertEqual(c["links"], max(c["debut"]["played"] - 1, 0))
            self.assertEqual(c["change"], compare(c["control"], c["debut"]))
            self.assertEqual(c["exposure"], exposure(c))
            if c["control"]["completed"] and c["debut"]["completed"]:
                self.assertLessEqual(c["pair"]["max_travel_delta_m"], 1e-9)
                self.assertGreaterEqual(c["pair"]["prefix_samples"], 48000)
            for m in ["control", "debut"]:
                t = c[m]
                self.assertEqual(t["accepted"], t["played"] - len(t["failed"]))
                if t["completed"]:
                    self.assertEqual(t["joints"]["steps"], STEPS + c["pickup"]["steps"])
                    self.assertGreater(t["joints"]["min_limit_margin_deg"], 0)
                self.assertEqual(
                    t["passed"],
                    bool(t["accepted"] == 94 and t["completed"] and not t["error"]),
                )
        self.assertTrue(any(c["changes"] for c in data["cases"]))
        for key in ("no_touch", "no_audio", "immediate"):
            self.assertTrue(any(c["differences"][key] for c in data["cases"]), key)
