"""Protect prior passes while learning when to change the approach to the string."""

import json
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "evidence"


class Training(unittest.TestCase):
    def test_do_not_retarget_strokes_already_changed(self):
        from tools.continuation_report import REPORT
        from tools.response_train import starting_points

        cases = json.loads(REPORT.read_bytes())["cases"]
        positions = starting_points(cases)
        self.assertTrue({21, 47, 71, 76, 85} <= positions)
        self.assertTrue({8, 12, 40, 62, 72}.isdisjoint(positions))
        for i in positions:
            self.assertTrue(
                all(
                    i + 1 not in c["continuation"]["altered"]
                    and i + 1 not in c["continuation"]["continued"]
                    for c in cases
                )
            )
            self.assertTrue(
                any(str(i + 1) in c["continuation"]["failed"] for c in cases)
            )

    def test_repertoire_preserves_travel_and_vibrato(self):
        from monobow.launch import launch
        from monobow.response import alternatives
        from tests.test_launch import original, travel

        count = 0
        for b in original():
            specs = alternatives(b)
            self.assertEqual(len(specs), len(set(specs)))
            for spec in specs:
                c = launch(b, spec)
                self.assertAlmostEqual(travel(c), travel(b), places=12)
                self.assertEqual(
                    (b.stop, b.depth, b.rate, b.force, b.direction, b.finger),
                    (c.stop, c.depth, c.rate, c.force, c.direction, c.finger),
                )
                count += 1
        self.assertGreater(count, 100)


def state(audio=0.56, slip=0.94):
    return [[1.0, audio, 1.0, slip, 0.78, 0.35] for _ in range(3)]


class Matching(unittest.TestCase):
    def test_previous_two_notes_disambiguate_an_identical_last_frame(self):
        from monobow.response import distance

        x, y = state(), state(0.41, 1.19)
        y[-1] = x[-1]
        self.assertEqual(distance(x[-1:], y), 0)
        self.assertGreater(distance(x, y), 0)
        self.assertEqual(distance(x, x), 0)

    def test_removing_either_feedback_channel_can_reverse_the_learned_preference(self):
        from monobow.response import rank

        query = state()
        for remove, y in (("sound", state(audio=0.39)), ("touch", state(slip=1.19))):
            samples = [[query, [0.02, 0.05]]] * 10 + [[y, [0.08, 0.02]]] * 22
            self.assertEqual(rank(query, samples, 8)[0][0], 0)
            self.assertEqual(rank(query, samples, 8, **{remove: False})[0][0], 1)

    def test_order_of_examples_cannot_break_a_distance_tie(self):
        from monobow.response import rank

        h = state()
        samples = [[h, [0.02, 0.08]]] * 15 + [[h, [0.06, 0.02]]] * 17
        self.assertEqual(rank(h, samples, 8), rank(h, samples[::-1], 8))
        self.assertEqual(rank(h, samples, 8)[0][2], 32)

    def test_a_small_library_cannot_support_a_prediction(self):
        from monobow.response import rank

        self.assertFalse(rank(state(), [[state(), [0.4, 0.0]]], 8))

    def test_proximity_is_sensitive_to_relative_motion(self):
        from monobow.response import distance

        left = state(slip=0.81)
        right = state(slip=0.81)
        left[0][3] = 0.60
        right[0][3] = 1.02
        self.assertGreater(distance(left, right), distance(left, left))
        self.assertEqual(distance(left, right, touch=False), 0)


def measure(passed=True, weak=0, drop=False, slip=1.15):
    return dict(
        signals=[int(passed), 1.0, 0.52, 1.4, slip, 0.5, 0.2, 0, 1],
        low=weak,
        drop=drop,
        minimum=0.51,
        corrections=0,
    )


class Protection(unittest.TestCase):
    def setUp(self):
        self.bad = [measure(False, 5), measure(), measure()]
        self.good = [measure(), measure(), measure()]

    def test_neither_successor_can_be_sacrificed(self):
        from tools.response_fit import outcome

        for i in (1, 2):
            for reduction in (
                measure(False),
                measure(True, 1),
                measure(True, 0, True),
                measure(True, slip=2.3),
            ):
                result = list(self.good)
                result[i] = reduction
                self.assertIsNone(outcome(self.bad, dict(results=result)))

    def test_new_intervention_must_recuperate_at_least_one_direct_failure(self):
        from tools.response_fit import outcome, screen

        action = (45, 135, 118, 95, 0)
        hold = outcome(self.good, dict(results=self.good))
        win = outcome(self.bad, dict(results=self.good))
        rows = [
            dict(seed=i, state=state(), score=[], previous=[], labels={action: hold})
            for i in range(32)
        ]
        self.assertIsNone(screen(rows))
        rows[0]["labels"][action] = win
        self.assertEqual(screen(rows)["options"], [list(action)])
        rows[-1]["labels"][action] = None
        self.assertIsNone(screen(rows))

    def test_discard_less_reliable_solutions_even_when_they_improve_tone(self):
        from tools.response_fit import outcome, screen

        a = (45, 135, 118, 95, 0)
        b = (46, 105, 120, 80, 0)
        stay = outcome(self.good, dict(results=self.good))
        win = outcome(self.bad, dict(results=self.good))
        miss = outcome(self.bad, dict(results=self.bad))
        rows = [
            dict(
                seed=i, state=state(), score=[], previous=[], labels={a: stay, b: stay}
            )
            for i in range(32)
        ]
        rows[0]["labels"] = {a: win, b: win}
        rows[1]["labels"] = {a: miss, b: win}
        self.assertEqual(screen(rows)["options"], [list(b)])

    def test_duplicate_evidence_cannot_expand_safety_support(self):
        from tools.response_fit import screen

        row = dict(seed=1, labels={}, state=state(), score=[], previous=[])
        with self.assertRaises(ValueError):
            screen([row] * 32)


class Player(unittest.TestCase):
    def setUp(self):
        from monobow.listener import GATES
        from monobow.phrase import context
        from monobow.response import FORMAT, alternatives
        from tests.test_launch import original
        from tools.continuation_fit import MODEL
        from tools.fundamental_fit import NOTES, POLICY

        bows = original()
        self.last = bows[20]
        self.args = (NOTES[21:24], bows[21:24])
        self.model = json.loads(MODEL.read_bytes())
        self.phrase = json.loads(POLICY.read_bytes())
        self.group = dict(
            previous=context([NOTES[20]], [self.last])[0],
            score=context(*self.args),
            options=[list(s) for s in alternatives(bows[21])[:2]],
            worlds=32,
            examples=[[state(), [0.9, 0.05, 0.10]] for _ in range(32)],
        )
        self.model["response"] = dict(
            format=FORMAT, gate=GATES, neighbors=8, groups=[self.group]
        )

    def make(self):
        from monobow.continuation import performer

        p = performer(self.phrase, self.model, dict(target=[0, 0.51, 0.15], yaw=0), 0)
        p.path(self.last, 0.0)
        p.history = [measure()["signals"] for _ in range(3)]
        p.base.history = p.history.copy()
        return p

    def test_act_on_only_the_first_stroke_then_listen_again(self):
        from unittest.mock import patch

        p = self.make()
        untouched = list(self.args[1])
        with patch("monobow.response.clear", side_effect=[False, True]):
            action, log = p.choose(*self.args)
        self.assertEqual(self.args[1], untouched)
        self.assertEqual(log["launch"]["spec"], self.group["options"][1])
        self.assertEqual(log["launch"]["blocked"], 1)
        self.assertEqual(action.stroke.distance, log["launch"]["spec"][0] / 1000)
        self.assertEqual(log["launch"]["reason"], "response")

    def test_all_paths_blocked_or_history_unsafe_means_retain(self):
        from unittest.mock import patch

        from monobow.continuation import Continuation

        p = self.make()
        with patch("monobow.response.clear", return_value=False):
            actual, log = p.choose(*self.args)
        self.assertEqual(actual, Continuation.choose(p, *self.args)[0])
        self.assertFalse(log["launch"]["spec"])
        p.history[0][7] = 1
        self.assertEqual(p.choose(*self.args), Continuation.choose(p, *self.args))

    def test_original_is_a_real_choice(self):
        p = self.make()
        for _, scores in self.group["examples"]:
            scores[0] = 0.001
        _, info = p.choose(*self.args)
        self.assertFalse(info.get("launch", {}).get("spec"))

    def test_cannot_silently_relax_minimum_scene_support(self):
        self.group["worlds"] = 27
        with self.assertRaises(ValueError):
            self.make()

    def test_prior_stable_actions_cannot_be_overwritten(self):
        from unittest.mock import patch

        inherited = self.args[1][0]
        for log in (
            dict(spec=[34, 142, 115, 95, 1]),
            dict(spec=None, previous=[34, 142, 115, 95, 1]),
        ):
            parent = (inherited, dict(launch=log))
            with patch("monobow.continuation.Continuation.choose", return_value=parent):
                self.assertEqual(self.make().choose(*self.args), parent)


class Holdout(unittest.TestCase):
    def test_three_frozen_arms_do_not_include_training_worlds(self):
        from tools.continuation_trial import BLOCK as TRAIN
        from tools.response_trial import BLOCK, MODELS, roster

        self.assertEqual(len(MODELS), 3)
        self.assertEqual(roster(TRAIN), BLOCK)
        with self.assertRaises(ValueError):
            roster([BLOCK[0]])


class Attribution(unittest.TestCase):
    def test_only_changed_actions_that_ran_are_attributed(self):
        from tools.response_report import diagnostics, positions

        row = dict(
            launches=[
                dict(note=2, reason="withdraw"),
                dict(note=4, reason="response"),
                dict(note=6, reason="launch"),
                dict(note=9, reason="response"),
            ],
            launch_diagnostics=dict(
                no_audio=[4, 5, 6], no_touch=[2, 9], one_previous=[6]
            ),
        )
        choices = positions(row)
        self.assertEqual(choices, [4, 9])
        self.assertEqual(
            diagnostics(row, choices),
            dict(no_audio=[4], no_touch=[9], one_previous=[]),
        )

    def test_a_pickup_rejection_is_never_selected_as_a_success(self):
        from tools.response_example import select

        parent = {"passed": False}
        perfect = {"passed": True, "responses": [4]}
        rows = [
            dict(seed=3, continuation=parent, response=parent),
            dict(seed=4, continuation=parent, response=dict(perfect, responses=[])),
            dict(seed=5, continuation=perfect, response=perfect),
        ]
        with self.assertRaises(ValueError):
            select(rows)
        for j in (6, 7):
            rows.append(dict(seed=j, continuation=parent, response=perfect))
        self.assertEqual(select(rows), (6, perfect))

    def test_feedback_check_retains_prior_full_pass_losses(self):
        from tools.response_check import summary

        d = dict(
            seed=2,
            before=94,
            after=93,
            actions=[8],
            low=[0, 2],
            drop=[0, 1],
            change=dict(recovered=[], regressed=[9], new_isolated=[9]),
        )
        totals = summary([dict(seed=1, rejection="acquisition"), d])
        self.assertEqual((totals["scheduled"], totals["played"]), (2, 1))
        self.assertEqual(totals["lost_perfect"], [2])
        self.assertEqual(totals["new_isolated"], 1)

    def test_repeated_gestures_do_not_multiply_the_scene_count(self):
        from tools.response_fit import screen

        spec = (45, 135, 118, 95, 0)
        rows = [
            dict(
                seed=i,
                entry=j,
                state=state(),
                score=[],
                previous=[],
                labels={spec: [1, 0, 0, -2, 0, 1.02, 0.03]},
            )
            for i in range(30)
            for j in (0, 1)
        ]
        self.assertIsNone(screen(rows[:-2]))
        self.assertEqual(screen(rows)["worlds"], 30)
        rows[-1]["labels"][spec] = None
        self.assertIsNone(screen(rows))


class Frozen(unittest.TestCase):
    def test_measured_support_and_selection_rebuild_from_unmodified_feedback(self):
        from tools.response_fit import BLOCK, MODEL, PARENT, PRIOR, TRAIN, fit, sha
        from tools.response_trial import BLOCK as EVALUATION

        m = json.loads(MODEL.read_bytes())
        self.assertEqual(m, fit())
        f = m["response"]
        self.assertEqual(
            (f["parent"], f["training"], f["prior"]),
            (sha(PARENT), sha(TRAIN), sha(PRIOR)),
        )
        self.assertTrue(set(BLOCK).issubset(m["development"]))
        self.assertTrue(set(EVALUATION).isdisjoint(m["development"]))
        self.assertTrue(f["groups"])
        self.assertEqual(
            f["neighbors"],
            max(f["validation"], key=lambda q: (q["value"], q["neighbors"]))[
                "neighbors"
            ],
        )
        for g in f["groups"]:
            self.assertGreaterEqual(g["worlds"], 30)
            self.assertGreater(g["wins"], 0)
            self.assertNotIn("seed", g)
            self.assertNotIn("note", g)

    def test_every_retained_option_protects_all_observed_starts(self):
        from tools.response_fit import TRAIN, collect, screen

        groups = collect(json.loads(TRAIN.read_bytes()))
        for rows in groups:
            group = screen(rows)
            if not group:
                continue
            for spec in group["options"]:
                labels = [r["labels"][tuple(spec)] for r in rows]
                self.assertTrue(all(labels))
                self.assertEqual(sum(v[0] for v in labels), group["wins"])
                self.assertGreaterEqual(min(min(v[:3]) for v in labels), 0)
                for i in (3, 4):
                    self.assertLessEqual(sum(v[i] for v in labels), 0)

    def test_no_relabelled_scenes_or_unmatched_audio(self):
        from tools.response_fit import TRAIN, collect

        rows = json.loads(TRAIN.read_bytes())
        with self.assertRaises(ValueError):
            collect(rows[::-1])
        w = next(r for r in rows if r.get("rows"))
        w["pcm"] = "0" * 64
        with self.assertRaises(ValueError):
            collect(rows)

    def test_full_development_replay_is_separate_and_preserves_its_denominator(self):
        from monobow.listener import GATES
        from tools.response_check import PRIOR, REPORT, sha, summary
        from tools.response_fit import MODEL
        from tools.response_trial import BLOCK

        document = json.loads(REPORT.read_bytes())
        raw = document["experiments"][document["selected"]]
        old = json.loads(PRIOR.read_bytes())
        self.assertEqual(
            (raw["gate"], raw["policy"], raw["prior"]), (GATES, sha(MODEL), sha(PRIOR))
        )
        self.assertEqual(raw["totals"], summary(raw["cases"]))
        for r, c in zip(raw["cases"], old["cases"], strict=True):
            self.assertEqual(r["seed"], c["seed"])
            self.assertNotIn(r["seed"], BLOCK)
            ref = c["continuation"]
            if not ref["completed"]:
                self.assertEqual(r["rejection"], ref["error"])
                continue
            self.assertEqual(
                (r["parent_pcm"], r["before"]), (ref["pcm"], ref["accepted"])
            )
            before = set(map(int, ref["failed"]))
            after = set(r["failed"])
            self.assertEqual(r["after"], 94 - len(after))
            self.assertEqual(r["change"]["recovered"], sorted(before - after))
            self.assertEqual(r["change"]["regressed"], sorted(after - before))

    def test_paired_report_has_frozen_controllers_and_three_pressure_denominators(self):
        from tools.response_report import BLOCK, MODELS, REPORT, verify

        d = json.loads(REPORT.read_bytes())
        verify(d)
        self.assertEqual(len(d["totals"]), 3)
        reference = d["frozen"]["control"]["sources"]
        for m in MODELS:
            self.assertEqual(d["frozen"][m]["sources"], reference)
        for pair, v in d["totals"].items():
            a, b = pair.split("-")
            self.assertEqual(v[a]["attempted"], len(BLOCK))
            self.assertEqual(v[b]["attempted"], len(BLOCK))
            self.assertEqual(
                v["preservation"]["all"]["kept"] + v["change"]["regressed"],
                v[a]["accepted"],
            )
            self.assertEqual(
                v["preservation"]["all"]["kept"] + v["change"]["recovered"],
                v[b]["accepted"],
            )
            for m in (a, b):
                self.assertEqual(
                    v[m]["after_pressure"]["weak"], v["decay"][m]["fixed"]["low"]
                )
            self.assertEqual(
                v[a]["after_pressure"]["windows"], v[b]["after_pressure"]["windows"]
            )

    def test_three_sensor_counterfactuals_count_only_executed_responses(self):
        from tools.response_report import REPORT, verify

        d = json.loads(REPORT.read_bytes())
        stats = d["response_effects"]
        self.assertGreater(stats["interventions"], 0)
        self.assertEqual(
            stats["interventions"],
            sum(r["visits"] for r in stats["positions"].values()),
        )
        for c in d["cases"]:
            r = c["response"]
            if not r["completed"]:
                continue
            self.assertEqual(c["continuation"]["responses"], [])
            self.assertTrue(set(r["responses"]).issubset(r["altered"]))
            for log in r["response_diagnostics"].values():
                self.assertTrue(set(log).issubset(r["responses"]))
            for q in r["launches"]:
                if q["reason"] == "response":
                    self.assertGreater(q["gain"], 0)
                    self.assertGreaterEqual(q["support"], q["neighbors"])
        stats["interventions"] += 1
        with self.assertRaises(ValueError):
            verify(d)


class Reserve(unittest.TestCase):
    def test_use_the_original_sustain_range_and_an_unrounded_diagnostic(self):
        import numpy as np

        from tools.response_report import reserve

        track = np.zeros((8, 6))
        track[:, 0] = [0.21, 0.23, 0.37, 0.39, 0.49, 0.51, 0.79, 0.81]
        track[:, 4] = [0.03, 0.45, 0.51, 0.57, 0.449999, 0.43, 0.419, 0.00]
        short = reserve(track, 0.5)
        long = reserve(track, 1.0)
        self.assertEqual(short, dict(minimum=0.45, early_minimum=0.45))
        self.assertEqual(long, dict(minimum=0.419, early_minimum=0.449999))

    def test_initially_stable_notes_with_low_reserve_are_counted_separately(self):
        from tools.response_report import profile

        t = dict(
            completed=True,
            failed={"3": "tone"},
            reserve=[
                dict(minimum=0.45, early_minimum=0.45),
                dict(minimum=0.42, early_minimum=0.51),
                dict(minimum=0.01, early_minimum=0.02),
            ],
        )
        rows = [dict(policy=t), dict(policy=dict(completed=False))]
        self.assertEqual(
            profile(rows, "policy"),
            dict(notes=3, low_margin=2, early_low_margin=1, accepted_low_margin=1),
        )


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tools.response_report import REPORT

        cls.study = json.loads(REPORT.read_bytes())

    def test_refused_pickups_stay_counted_without_phantom_audio(self):
        from tools.response_trial import MODES

        for c in self.study["cases"]:
            attempts = [c[m] for m in MODES]
            self.assertEqual(len({t["completed"] for t in attempts}), 1)
            if not attempts[0]["completed"]:
                self.assertEqual(len({r["error"] for r in attempts}), 1)
                self.assertFalse(any(c["pairs"].values()))
                for t in attempts:
                    self.assertFalse(t["passed"])
                    self.assertEqual(t["played"], 0)
                    self.assertNotIn("pcm", t)

    def test_comparisons_use_only_paired_starts_and_exact_travel(self):
        from monobow.string import SR
        from tools.fundamental_fit import NOTES

        for case in self.study["cases"]:
            if not case["control"]["completed"]:
                continue
            pairs = case["pairs"]
            self.assertEqual(
                pairs["control-response"]["after_pressure"],
                pairs["control-continuation"]["after_pressure"],
            )
            for name, pair in pairs.items():
                m, n = name.split("-")
                self.assertEqual(pair["after_pressure"], case[m]["own_pressure"])
                self.assertLessEqual(pair["max_travel_delta_m"], 1e-9)
                stop = pair["first"] - 1 if pair["first"] else len(NOTES)
                self.assertEqual(
                    pair["prefix_samples"],
                    round(sum(t.duration for t in NOTES[:stop]) * SR),
                )
                if not pair["first"]:
                    self.assertEqual(case[m]["pcm"], case[n]["pcm"])
                if m == "continuation" and n == "response" and pair["first"]:
                    self.assertEqual(pair["first"], case[n]["responses"][0])

    def test_every_previously_accepted_note_is_accounted_for(self):
        from tools.fundamental_report import runs

        for c in self.study["cases"]:
            for pair, x in c["pairs"].items():
                if not x:
                    continue
                a, b = pair.split("-")
                old, new = [set(map(int, c[m]["failed"])) for m in (a, b)]
                status = runs([j not in new for j in range(1, 95)])
                self.assertEqual(c[b]["runs"], status)
                self.assertEqual(x["change"]["recovered"], sorted(old - new))
                self.assertEqual(x["change"]["regressed"], sorted(new - old))
                self.assertEqual(
                    x["change"]["new_isolated"], sorted(set(status["isolated"]) - old)
                )
                self.assertEqual(new & set(status["isolated"]), set(status["isolated"]))

    def test_entry_margin_consistent_with_all_early_weak_counts(self):
        from monobow.listener import GATES
        from tools.response_trial import MODES

        for c in self.study["cases"]:
            for m in MODES:
                t = c[m]
                if not t["completed"]:
                    continue
                self.assertEqual(len(t["reserve"]), 94)
                self.assertEqual(len(t["level_std"]), 94)
                for j, sd in enumerate(t["level_std"], 1):
                    if sd > GATES["level_std_max"]:
                        self.assertIn(str(j), t["failed"])
                for q, e in zip(t["reserve"], t["early"], strict=True):
                    self.assertEqual(
                        q["early_minimum"] < GATES["fundamental_min"], bool(e["low"])
                    )
                    self.assertLessEqual(q["minimum"], q["early_minimum"])
                    self.assertEqual(e["drop"], bool(e["brief"] + e["persistent"]))
                    self.assertLessEqual(e["low"], e["windows"])

    def test_only_physical_support_in_model(self):
        from monobow.launch import route
        from tools.response_fit import MODEL

        p = json.loads(MODEL.read_bytes())["response"]
        self.assertEqual(
            len({route(g["previous"], g["score"]) for g in p["groups"]}),
            len(p["groups"]),
        )
        for g in p["groups"]:
            self.assertEqual(
                set(g), {"score", "previous", "options", "examples", "worlds", "wins"}
            )
            self.assertEqual(len(g["score"]), 3)
            self.assertGreaterEqual(len(g["examples"]), g["worlds"])
            for history, costs in g["examples"]:
                self.assertEqual(len(history), 3)
                self.assertEqual(len(costs), len(g["options"]) + 1)
                self.assertTrue(all(v >= 0 for v in costs))


class Timing(unittest.TestCase):
    def test_count_each_note_once_and_restart_at_a_new_action(self):
        from tools.response_report import proximity

        pair = dict(
            change=dict(
                recovered=[3, 5, 7, 8], regressed=[4, 6, 9, 10], new_isolated=[10]
            )
        )
        x = dict(
            continuation=dict(completed=True),
            response=dict(completed=True, responses=[3, 5]),
            pairs={"continuation-response": pair},
        )
        first = proximity([x])
        self.assertEqual(first["current"]["recovered"], 2)
        self.assertEqual(first["successors"]["recovered"], 1)
        self.assertEqual(first["later"]["recovered"], 1)
        self.assertEqual(first["successors"]["regressed"], 2)
        self.assertEqual(first["later"]["regressed"], 2)
        self.assertEqual(first["later"]["new_isolated"], 1)
        self.assertEqual(sum(q["notes"] for q in first.values()), 94)

    def test_no_difference_can_precede_the_first_response(self):
        from tools.response_report import proximity

        pair = dict(change=dict(recovered=[], regressed=[2], new_isolated=[2]))
        x = dict(
            continuation=dict(completed=True),
            response=dict(completed=True, responses=[4]),
            pairs={"continuation-response": pair},
        )
        with self.assertRaises(ValueError):
            proximity([x])


class Replication(unittest.TestCase):
    def test_preserving_old_perfect_takes_precedes_total_recoveries(self):
        from tools.response_select import priority

        good = dict(
            lost_perfect=[],
            regressed=2,
            new_isolated=1,
            perfect=[4, 6],
            accepted=[470, 470],
            low=[20, 5],
        )
        better = dict(
            good, lost_perfect=[1], perfect=[4, 7], accepted=[470, 473], regressed=1
        )
        self.assertLess(priority("all", good), priority("replicated", better))
        self.assertLess(priority("replicated", good), priority("all", good))

    def test_two_positions_in_one_scene_are_not_independent_replication(self):
        from tools.response_select import replicated

        spec = [43, 110, 120, 90, 1]
        score = [[440.0, 0.12, 1, 1.0, 2, 53.0, 160, 0.124]] * 3
        prev = score[0]
        group = dict(score=score, previous=prev, options=[spec], wins=2)
        model = dict(response=dict(groups=[group]))
        r = dict(seed=4, score=score, previous=prev, labels={tuple(spec): [1]})
        self.assertFalse(replicated(model, [[r, r]])["response"]["groups"])
        self.assertEqual(replicated(model, [[r, dict(r, seed=5)]]), model)

    def test_selection_cannot_use_mixed_models_or_change_recorded_losses(self):
        from tools.response_fit import candidates
        from tools.response_select import REPORT, choose

        variants = candidates()
        ledger = json.loads(REPORT.read_bytes())
        results = ledger["experiments"]
        self.assertEqual(choose(variants, results), ledger["selected"])
        with self.assertRaises(ValueError):
            choose(variants, dict(results, all=results["replicated"]))
        results["replicated"]["totals"]["regressed"] += 1
        with self.assertRaises(ValueError):
            choose(variants, results)


class SavedDevelopment(unittest.TestCase):
    def test_reuse_cannot_relabel_incomplete_or_unsafe_physics(self):
        from tempfile import TemporaryDirectory

        from tools.response_check import recorded

        case = dict(seed=4, continuation=dict(completed=True, pcm="b" * 64))
        row = measure()
        saved = dict(
            seed=4,
            policy="a" * 64,
            pcm="b" * 64,
            joints=dict(hinges=44, min_limit_margin_deg=0.11),
            actions=[],
            rows=[row] * 94,
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "4.json"
            for invalid in [
                dict(saved, rows=saved["rows"][:-1]),
                dict(saved, rows=[measure(slip=2.01)] * 94),
                dict(saved, pcm="d" * 64),
                dict(saved, policy="e" * 64),
                dict(saved, seed=5),
                dict(saved, joints=dict(hinges=44, min_limit_margin_deg=0.0)),
            ]:
                path.write_text(json.dumps(invalid), encoding="utf8")
                with self.assertRaises(ValueError):
                    recorded(case, Path(folder), "a" * 64)


class Publication(unittest.TestCase):
    def test_a_full_pass_has_the_original_microphone_and_hand_records(self):
        from tools.launch_example import certify
        from tools.response_example import MODEL, RECORD, REPORT, WAV, Review, select

        doc = json.loads(REPORT.read_bytes())
        seed, ref = select(doc["cases"])
        passed = certify(RECORD, WAV, seed, ref, MODEL, Review)
        self.assertEqual(passed["played"], 94)
        self.assertEqual(passed["accepted"], 94)
        self.assertEqual(passed["windows"], 2546)
        self.assertEqual(passed["unloaded"], 0)
        self.assertEqual(ref["links"], 93)
        self.assertGreater(len(ref["responses"]), 0)
        self.assertEqual(passed["pcm"], ref["pcm"])
        self.assertEqual(
            [x["audio"]["hits"] for x in json.loads(RECORD.read_bytes())["rows"]],
            [x[0] for x in ref["signals"]],
        )

    def test_first_new_success_really_changes_the_first_action_reported(self):
        from tools.response_example import RECORD, REPORT, select

        doc = json.loads(REPORT.read_bytes())
        seed, ref = select(doc["cases"])
        case = next(x for x in doc["cases"] if x["seed"] == seed)
        self.assertFalse(case["continuation"]["passed"])
        self.assertTrue(
            all(
                x["continuation"]["passed"]
                or not x["response"]["passed"]
                or not x["response"]["responses"]
                for x in doc["cases"]
                if x["seed"] < seed
            )
        )
        pair = case["pairs"]["continuation-response"]
        self.assertEqual(ref["responses"][0], pair["first"])
        original = json.loads(RECORD.read_bytes())
        self.assertEqual(
            [
                i
                for i, r in enumerate(original["rows"], 1)
                if r["phrase"].get("launch", {}).get("reason") == "response"
            ],
            ref["responses"],
        )
