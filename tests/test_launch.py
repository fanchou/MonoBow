"""Regression tests for pre-attack control and its inherited state."""

import json
import unittest
from dataclasses import replace
from pathlib import Path

from monobow.physics import smooth
from monobow.transfer import gesture

BASE = Path(__file__).resolve().parents[1] / "evidence"


class Player(unittest.TestCase):
    def setUp(self):
        from monobow.launch import recipes
        from monobow.phrase import context
        from tools.fundamental_fit import POLICY
        from tools.launch_fit import CONFIRM, FORMAT, GATES, NOTES

        bows = original()
        self.previous = bows[1]
        self.plan = bows[2:5]
        self.notes = NOTES[2:5]
        self.model = json.loads(CONFIRM.read_bytes())
        self.phrase = json.loads(POLICY.read_bytes())
        self.group = dict(
            previous=context([NOTES[1]], [self.previous])[0],
            score=context(self.notes, self.plan),
            options=[list(s) for s in recipes(self.plan[0])[:2]],
            examples=[
                [[[1.0, 0.5, 1.0, 0.8, 0.6, 0.25]] * 2, [1.0, 0.0, 0.1]]
                for _ in range(18)
            ],
        )
        self.model["launch"] = dict(
            format=FORMAT, gate=GATES, margin=0.01, groups=[self.group]
        )

    def make(self):
        from monobow.launch import LaunchPlayer

        p = LaunchPlayer(
            self.phrase, self.model, dict(target=[0.0, 0.54, 0.16], yaw=0.0), 0.0
        )
        p.path(self.previous, 0.0)
        for _ in range(2):
            p.observe(
                dict(
                    passed=True,
                    audio=dict(stable=1.0, fundamental=0.5, p95=1.0),
                    slip_mm=0.8,
                    load_N=0.6,
                    peak_N=0.25,
                    unloaded=0,
                    grip=True,
                )
            )
        return p

    def test_only_executed_choice_is_logged(self):
        from unittest.mock import patch

        with patch("monobow.launch.clear", side_effect=[False, True]):
            b, log = self.make().choose(self.notes, self.plan)
        self.assertEqual(log["launch"]["blocked"], 1)
        spec = log["launch"]["spec"]
        self.assertEqual(spec, self.group["options"][1])
        self.assertEqual(b.stroke.distance, spec[0] / 1000)

    def test_unsafe_grip_suppresses_new_approach(self):
        p = self.make()
        p.history[0][7] = 1
        _, log = p.choose(self.notes, self.plan)
        self.assertIsNone(log["launch"]["spec"])
        self.assertEqual(log["launch"]["reason"], "grip")

    def test_no_motion_without_clearance(self):
        from unittest.mock import patch

        from monobow.reserve import Secured

        p = self.make()
        expected, _ = Secured.choose(p, self.notes, self.plan)
        with patch("monobow.launch.clear", return_value=False):
            b, log = p.choose(self.notes, self.plan)
        self.assertEqual(b, expected)
        self.assertEqual(log["launch"]["reason"], "clearance")

    def test_never_mistake_same_pitch_with_lighter_load(self):
        from monobow.launch import route

        a = self.group["score"]
        prev = self.group["previous"]
        b = [[*a[0][:7], 0.08], *a[1:]]
        c = [[*a[0][:7], 0.15], *a[1:]]
        self.assertNotEqual(route(prev, b), route(prev, c))

    def test_no_duplicate_or_under_supported_library(self):
        self.model["launch"]["groups"].append(self.group)
        with self.assertRaises(ValueError):
            self.make()
        self.model["launch"]["groups"].pop()
        self.group["examples"] = self.group["examples"][:15]
        with self.assertRaises(ValueError):
            self.make()

    def test_require_same_gate_and_delayed_confirmation(self):
        self.model["confirmation"] = False
        with self.assertRaises(ValueError):
            self.make()
        self.model["confirmation"] = True
        self.model["launch"]["gate"] = dict(self.model["gate"], stable_min=0.94)
        with self.assertRaises(ValueError):
            self.make()


class Qualification(unittest.TestCase):
    def test_example_selection_requires_an_intervention_and_a_new_pass(self):
        from tools.launch_example import select

        def case(seed, old, new, choices):
            return dict(
                seed=seed,
                control=dict(passed=old),
                launch=dict(passed=new, altered=choices),
            )

        cases = [
            case(1, True, True, [3]),
            case(2, False, True, []),
            case(3, False, False, [4]),
        ]
        with self.assertRaises(ValueError):
            select(dict(cases=cases))
        cases.extend([case(4, False, True, [5]), case(5, False, True, [6])])
        self.assertEqual(select(dict(cases=cases))[0], 4)

    def test_frozen_parent_and_held_out_partition(self):
        from tools.launch_fit import CONFIRM, MODEL, TRAIN, fit, sha
        from tools.launch_trial import BLOCK

        policy = json.loads(MODEL.read_bytes())
        self.assertEqual(policy, fit())
        self.assertEqual(policy["launch"]["parent"], sha(CONFIRM))
        self.assertEqual(policy["launch"]["training"], sha(TRAIN))
        self.assertTrue(set(policy["development"]).isdisjoint(BLOCK))
        self.assertTrue(set(range(76000, 76024)).issubset(policy["development"]))
        self.assertTrue(policy["launch"]["groups"])

    def test_every_training_scene_is_required(self):
        from tools.launch_fit import TRAIN, collect

        worlds = json.loads(TRAIN.read_bytes())
        with self.assertRaises(ValueError):
            collect(worlds[:-1])
        worlds[0]["pcm"] = "00" * 32
        with self.assertRaises(ValueError):
            collect(worlds)

    def test_no_actions_without_a_matched_start(self):
        from tools.launch_fit import TRAIN, collect

        worlds = json.loads(TRAIN.read_bytes())
        worlds[0]["rows"][2]["entry"]["steps"] += 1
        with self.assertRaises(ValueError):
            collect(worlds)

    def test_no_regression_hidden_by_grouping(self):
        from monobow.phrase import safe
        from tools.launch_fit import TRAIN, collect, screen

        groups = collect(json.loads(TRAIN.read_bytes()))
        for rows in groups:
            model = screen(rows)
            if not model:
                continue
            for option in model["options"]:
                for row in rows:
                    chosen = row["actions"][tuple(option)]
                    if chosen.get("error") == "unavailable":
                        continue
                    self.assertTrue(safe(chosen["signals"]))
                    self.assertGreaterEqual(
                        chosen["signals"][0], row["base"]["signals"][0]
                    )

    def test_every_paired_take_and_sampling_gate(self):
        from tools.launch_report import BLOCK, GATES, MODEL, MODES, REPORT, sha, totals

        result = json.loads(REPORT.read_bytes())
        self.assertEqual(result["policy"], sha(MODEL))
        self.assertEqual(result["gate"], GATES)
        self.assertEqual(tuple(c["seed"] for c in result["cases"]), BLOCK)
        self.assertEqual(totals(result["cases"]), result["totals"])
        for c in result["cases"]:
            a, b = (c[m] for m in MODES)
            self.assertEqual(a["completed"], b["completed"])
            if not a["completed"]:
                self.assertFalse(a["passed"] or b["passed"])
                continue
            for side in (a, b):
                self.assertEqual(
                    (side["played"], side["links"], side["windows"]), (94, 93, 2546)
                )
                self.assertEqual(
                    side["passed"], side["accepted"] == 94 and not side["error"]
                )
            self.assertLessEqual(c["max_travel_delta_m"], 1e-9)
            self.assertFalse(a["altered"])
            self.assertEqual(c["first"], next(iter(b["altered"]), None))
            self.assertEqual(
                set(c["change"]["new_isolated"]),
                set(c["change"]["regressed"]) & set(b["runs"]["isolated"]),
            )


class Followup(unittest.TestCase):
    def test_ablation_keeps_all_complete_starts_and_both_successors(self):
        from tools.launch_followup import FOLLOWUP, REPORT, priority, sha, summarize

        d = json.loads(FOLLOWUP.read_bytes())
        full = json.loads(REPORT.read_bytes())
        self.assertEqual(d["report"], sha(REPORT))
        self.assertEqual((d["note"], d["new_misses_next"]), priority(full["cases"]))
        self.assertEqual(d["stats"], summarize(d["rows"]))
        self.assertEqual(
            [r["seed"] for r in d["rows"]],
            [c["seed"] for c in full["cases"] if c["launch"]["completed"]],
        )
        for row in d["rows"]:
            if "without" not in row:
                self.assertIn("reason", row)
                continue
            for key in ("original", "without"):
                self.assertEqual(len(row[key]), 3)
            self.assertEqual(len(bytes.fromhex(row["prefix_through_end"])), 32)

    def test_only_a_new_miss_after_actual_intervention_counts(self):
        from tools.launch_followup import priority

        def case(misses, moves, old):
            return dict(
                control=dict(completed=True, failed={str(i): "f" for i in old}),
                launch=dict(
                    completed=True, failed={str(i): "f" for i in misses}, altered=moves
                ),
            )

        rows = [case([3, 4], [2], [4]), case([3], [2], []), case([4], [3], [])]
        self.assertEqual(priority(rows), (2, 2))
        self.assertIsNone(priority([case([4], [3], [4]), case([4], [1], [])]))


class MatchedReport(unittest.TestCase):
    def twins(self):
        before = [
            dict(bow=dict(stroke=dict(load=q)), phrase={}, entry=i, x_end=i * 0.04)
            for i, q in enumerate([0.08, 0.11, 0.10, 0.12])
        ]
        after = json.loads(json.dumps(before))
        after[1]["bow"]["stroke"]["load"] = 0.08
        after[1]["phrase"]["launch"] = dict(spec=[50, 80, 118, 95, 0])
        return before, after

    def test_fixed_control_transitions(self):
        from tools.launch_report import transitions

        x, y = self.twins()
        self.assertEqual(transitions(x), [2, 4])
        self.assertNotEqual(transitions(x), transitions(y))

    def test_no_retrospective_intervention(self):
        from tools.launch_report import prefix

        a, b = self.twins()
        self.assertEqual(prefix(a, b), 2)
        b[1]["entry"] = 50
        with self.assertRaises(ValueError):
            prefix(a, b)

    def test_event_and_actuation_must_agree(self):
        from tools.launch_report import prefix

        a, b = self.twins()
        del b[1]["phrase"]["launch"]
        with self.assertRaises(ValueError):
            prefix(a, b)
        a, b = self.twins()
        b[1]["bow"] = a[1]["bow"]
        with self.assertRaises(ValueError):
            prefix(a, b)

    def test_no_earlier_audio_change(self):
        from tools.launch_report import prefix

        a, b = self.twins()
        b[0]["audio"] = dict(passed=True)
        with self.assertRaises(ValueError):
            prefix(a, b)


class Selection(unittest.TestCase):
    def sample(self, passed=True, slip=1.0):
        return dict(
            signals=[int(passed), float(passed), 0.60, 1.0, slip, 0.5, 0.3, 0, 1],
            low=0 if passed else 6,
            drop=False,
            minimum=0.57 if passed else 0.22,
            corrections=0,
        )

    def pairs(self):
        return [(self.sample(i >= 9), self.sample()) for i in range(24)]

    def test_one_lost_stable_note_is_a_veto(self):
        from tools.launch_fit import eligible

        pairs = self.pairs()
        self.assertTrue(eligible(pairs))
        pairs[-1] = (self.sample(), self.sample(False))
        self.assertFalse(eligible(pairs))

    def test_contact_failures_cannot_be_averaged_out(self):
        from tools.launch_fit import eligible

        for bad in (self.sample(True, 2.0), dict(error="Collision")):
            pairs = self.pairs()
            pairs[0] = (self.sample(False), bad)
            self.assertFalse(eligible(pairs))

    def test_no_support_is_not_success(self):
        from tools.launch_fit import eligible

        pairs = self.pairs()
        pairs[:10] = [(self.sample(), dict(error="unavailable"))] * 10
        self.assertFalse(eligible(pairs))

    def test_dont_swap_stability_for_a_worse_onset(self):
        from tools.launch_fit import eligible

        pairs = self.pairs()
        for _, choice in pairs:
            choice.update(drop=True, low=4)
        self.assertFalse(eligible(pairs))

    def test_missing_or_unseen_labels_rejected(self):
        from tools.launch_trial import roster

        self.assertEqual(roster(set()), tuple(range(78000, 78032)))
        with self.assertRaises(ValueError):
            roster({78006})

    def test_offline_failure_is_retained(self):
        from tools.launch_train import risk

        watched = risk()
        self.assertEqual((len(watched), sum(watched.values())), (27, 246))
        self.assertGreater(watched[62], 20)


def original():
    song = json.loads((BASE / "recital.json").read_bytes())
    return [gesture(row["bow"]) for row in song["rows"] if row["run"]]


def travel(b):
    return (
        b.direction
        * b.stroke.speed
        * sum(
            smooth((k * 0.001 - b.onset) / b.stroke.attack)
            * smooth((b.duration - k * 0.001 - b.cutoff) / 0.106)
            for k in range(round(1000 * b.duration))
        )
        / 1000
    )


class Gestures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bows = original()

    def test_no_measurement_no_launch(self):
        from monobow.launch import clear

        a, b = self.bows[:2]
        scan = dict(target=[0.0, 0.5, 0.15], yaw=0.0)
        for pos in (0.18, float("nan")):
            self.assertFalse(clear(scan, 0.0, a, b, None, pos))
        self.assertFalse(clear(dict(scan, yaw=float("inf")), 0.0, a, b, None, 0))
        self.assertFalse(clear(scan, 0.25, a, b, None, 0))
        self.assertFalse(clear(scan, 0.0, None, b, None, 0))


class Ranking(unittest.TestCase):
    def setUp(self):
        self.previous = [[1.0, 0.55, 1.0, 0.85, 0.6, 0.2]] * 3
        # Stable / weak, original and two alternate launch costs.
        self.near = [self.previous, [1.0, 0.0, 0.03]]
        self.far_audio = [[[0.5, 0.2, 14.0, 0.85, 0.6, 0.2]] * 3, [1.0, 0.03, 0.0]]
        self.far_hand = [[[1.0, 0.55, 1.0, 1.5, 0.2, 0.78]] * 3, [1.0, 0.03, 0.0]]

    def test_sound_and_hand_both_affect_ranking(self):
        from monobow.launch import rank

        def winner(rows, **kwargs):
            return rank(self.previous, rows, **kwargs)[0][0]

        for far, disable in ((self.far_audio, "sound"), (self.far_hand, "touch")):
            rows = [self.near] * 10 + [far] * 14
            self.assertEqual(winner(rows), 1)
            self.assertEqual(winner(rows, **{disable: False}), 2)

    def test_last_reading_alone_can_be_misleading(self):
        from monobow.launch import rank

        self.far_audio[0][-1] = self.previous[-1]
        rows = [self.near] * 10 + [self.far_audio] * 14
        self.assertEqual(rank(self.previous, rows)[0][0], 1)
        self.assertEqual(rank(self.previous[-1:], rows)[0][0], 2)

    def test_keep_the_good_action_when_it_wins(self):
        from monobow.launch import rank

        rows = [[self.previous, [0.01, 0.03, 0.08]]] * 20
        self.assertEqual(rank(self.previous, rows), [])

    def test_rank_returns_a_safe_alternative_if_the_first_is_blocked(self):
        from monobow.launch import rank

        self.assertEqual([k for k, _ in rank(self.previous, [self.near] * 20)], [1, 2])


class Travel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bows = original()

    def test_retime_is_travel_neutral_on_real_clock(self):
        from monobow.launch import launch, recipes

        trials = 0
        for b in self.bows:
            for spec in recipes(b):
                c = launch(b, spec)
                self.assertAlmostEqual(travel(c), travel(b), places=12)
                self.assertEqual(
                    (c.stop, c.shift, c.angle, c.finger, c.depth, c.rate),
                    (b.stop, b.shift, b.angle, b.finger, b.depth, b.rate),
                )
                self.assertEqual(c.cutoff, b.cutoff)
                self.assertEqual(c.duration, b.duration)
                self.assertTrue(0.08 <= c.stroke.speed <= 0.27)
                trials += c != b
        self.assertGreater(trials, 200)

    def test_invalid_and_out_of_reach_recipes(self):
        from monobow.launch import launch

        for spec in [
            [24, 90, 120, 60, 0],
            [35, 0, 120, 50, 0],
            [36, 100, 180, 80, 0],
            [36, 90, 122, 30, 0],
            [43, 140, 120, 65, 4],
            [38, 110, 120, 75, True],
        ]:
            with self.assertRaises(ValueError):
                launch(self.bows[2], spec)
        b = self.bows[13]
        b = replace(b, onset=0.09, stroke=replace(b.stroke, speed=0.27))
        self.assertIs(launch(b, [43, 140, 150, 95, 0]), b)

    def test_sweep_includes_approach_and_outgoing_roll(self):
        from monobow.launch import clear, launch

        # Recorded depth scan from a rejected development crossing.
        scan = dict(
            target=[0.033112935421963696, 0.5296130890912807, 0.14730329616810198],
            yaw=-0.3836633838480198,
        )
        a, b, c = self.bows[1:4]
        a = replace(a, angle=-0.12, stroke=replace(a.stroke, distance=0.050))
        b = replace(
            b,
            angle=-0.36,
            direction=1,
            onset=0.126,
            stroke=replace(b.stroke, distance=0.054, speed=0.18, attack=0.095),
        )
        c = replace(c, angle=-0.12, stroke=replace(c.stroke, distance=0.057))
        self.assertFalse(
            clear(scan, -0.16, a, launch(b, [38, 78, 126, 95, 0]), c, -0.0027)
        )
        self.assertTrue(clear(scan, -0.16, a, b, c, -0.0027))
        self.assertFalse(
            clear(
                scan,
                -0.16,
                a,
                b,
                replace(c, angle=-0.36, stroke=replace(c.stroke, distance=0.025)),
                -0.0027,
            )
        )
