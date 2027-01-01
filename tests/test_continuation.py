"""Multi-note safeguards, matched training and uninterrupted qualification."""

import json
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "evidence"


def history(hand=0.9, sound=0.6):
    return [[1.0, sound, 0.5, hand, 0.55, 0.18]] * 3


class Decisions(unittest.TestCase):
    def setUp(self):
        self.h = history()
        self.win = [1, 0, 0, -4, 0, 1.1]
        self.held = [0, 0, 0, 0, 0, 0.0]
        self.group = dict(
            options=[[46, 116, 120, 40, 0]],
            examples=[[self.h, [self.win]]] * 3 + [[self.h, [self.held]]] * 13,
        )

    def order(self, **kwargs):
        from monobow.continuation import order

        return order(self.h, self.group, 16, 0.02, **kwargs)

    def test_recoveries_with_all_three_protected(self):
        self.assertEqual(self.order()[0][0], 0)
        self.group["examples"].pop()
        self.assertFalse(self.order())

    def test_one_missed_successor_outweighs_multiple_wins(self):
        self.group["examples"].append([self.h, [None]])
        self.assertFalse(self.order())

    def test_drop_and_early_weak_windows_cannot_be_traded_for_passes(self):
        for effects in ([0, 0, 0, 15, 0, 0.1], [0, 0, 0, 0, 1, 0.0]):
            self.group["examples"][-1] = [self.h, [effects]]
            self.assertFalse(self.order())

    def test_hand_and_audio_can_independently_block_a_harmful_neighbour(self):
        for feature, distant in (
            ("sound", history(sound=0.23)),
            ("touch", history(hand=1.65)),
        ):
            self.group["examples"].append([distant, [None]])
            self.assertTrue(self.order())
            self.assertFalse(self.order(**{feature: False}))
            self.group["examples"].pop()

    def test_a_single_misleading_last_frame_cannot_select_the_action(self):
        from monobow.continuation import order

        distant = history(sound=0.25, hand=1.60)
        distant[-1] = self.h[-1]
        self.group["examples"].append([distant, [None]])
        self.assertTrue(self.order())
        self.assertFalse(order(self.h[-1:], self.group, 16, 0.02))

    def test_withdrawing_an_action_requires_global_stability(self):
        self.group["options"] = [[]]
        self.group["examples"].append([history(hand=1.65), [None]])
        self.assertFalse(self.order())


def result(success=1, low=0, slip=1.25):
    return dict(
        signals=[success, 1.0, 0.6, 1.0, slip, 0.55, 0.23, 0, 1],
        low=low,
        drop=False,
        minimum=0.56,
        corrections=0,
    )


class Learning(unittest.TestCase):
    def setUp(self):
        self.a = [result(0, 6), result(), result()]
        self.b = [result(), result(), result()]

    def test_losing_the_second_or_third_is_a_veto(self):
        from tools.continuation_fit import label

        for j in (1, 2):
            trial = list(self.b)
            trial[j] = result(0)
            self.assertIsNone(label(self.a, dict(results=trial)))

    def test_unsafe_and_interrupted_never_count_as_success(self):
        from tools.continuation_fit import label

        for bad in (
            dict(error="collision"),
            dict(results=self.b[:2]),
            dict(results=self.b[:2] + [result(slip=2.1)]),
        ):
            self.assertIsNone(label(self.a, bad))

    def test_all_successes_use_real_stability_costs(self):
        from tools.continuation_fit import label

        v = label(self.a, dict(results=self.b))
        self.assertEqual(v[:5], [1, 0, 0, -6, 0])
        self.assertGreater(v[-1], 1.0)

    def test_two_observations_from_one_scene_do_not_double_support(self):
        from tools.continuation_fit import screen

        row = dict(
            seed=1,
            state=history(),
            score=[],
            previous=[],
            labels={(1,): [1, 0, 0, -4, 0, 1.0]},
        )
        with self.assertRaises(ValueError):
            screen([row] * 32, 16)

    def test_small_samples_never_acquire_a_rule(self):
        from tools.continuation_fit import screen

        rows = [
            dict(
                seed=i,
                state=history(),
                score=[],
                previous=[],
                labels={(1,): [1, 0, 0, -4, 0, 1.0]},
            )
            for i in range(15)
        ]
        self.assertIsNone(screen(rows, 16))


class Controller(unittest.TestCase):
    def setUp(self):
        from monobow.continuation import FORMAT, GATES, library
        from monobow.phrase import context
        from tests.test_launch import original
        from tools.continuation_fit import NOTES, PARENT
        from tools.fundamental_fit import POLICY

        bows = original()
        self.prev = bows[11]
        self.args = NOTES[12:15], bows[12:15]
        self.model = json.loads(PARENT.read_bytes())
        self.model["launch"]["groups"] = []
        self.phrase = json.loads(POLICY.read_bytes())
        group = dict(
            previous=context([NOTES[11]], [self.prev])[0],
            score=context(*self.args),
            options=[list(library(bows[12])[0])],
            examples=[[history(), [[1, 0, 0, -3, 0, 1.02]]] for i in range(16)],
        )
        self.model["continuation"] = dict(
            format=FORMAT, gate=GATES, span=3, support=16, margin=0.02, groups=[group]
        )

    def make(self):
        from monobow.continuation import performer

        p = performer(
            self.phrase, self.model, dict(target=[0.0, 0.52, 0.14], yaw=0.0), 0.0
        )
        p.path(self.prev, 0.0)
        p.history = [result()["signals"]] * 3
        p.base.history = list(p.history)
        return p

    def test_live_instrument_and_fallback_agree_on_the_command(self):
        from unittest.mock import patch

        from monobow.launch import LaunchPlayer

        p = self.make()
        expected, _ = LaunchPlayer.choose(p, *self.args)
        with patch("monobow.continuation.clear", return_value=True):
            changed, log = p.choose(*self.args)
        self.assertNotEqual(changed, expected)
        self.assertEqual(log["launch"]["reason"], "continuation")
        self.assertEqual(log["launch"]["support"], 16)
        with patch("monobow.continuation.clear", return_value=False):
            actual, log = p.choose(*self.args)
        self.assertEqual(actual, expected)
        self.assertIsNone(log["launch"]["spec"])
        self.assertEqual(log["launch"]["blocked"], 1)

    def test_nothing_changes_on_recent_unload_or_low_slip_reserve(self):
        from monobow.launch import LaunchPlayer

        for key, value in ((4, 1.86), (7, 1), (8, 0)):
            p = self.make()
            p.history[-1][key] = value
            self.assertEqual(p.choose(*self.args), LaunchPlayer.choose(p, *self.args))

    def test_no_relaxed_gate_or_horizon(self):
        data = self.model["continuation"]
        for k, v in (
            ("span", 1),
            ("support", 15),
            ("gate", dict(data["gate"], fundamental_min=0.36)),
        ):
            old = data[k]
            data[k] = v
            with self.assertRaises(ValueError):
                self.make()
            data[k] = old

    def test_no_unsupported_or_malformed_results(self):
        q = self.model["continuation"]["groups"][0]
        q["examples"][3][1][0] = None
        with self.assertRaises(ValueError):
            self.make()
        q["examples"][3][1][0] = [1, -1, 0, -3, 0, 1.0]
        with self.assertRaises(ValueError):
            self.make()


class Frozen(unittest.TestCase):
    def test_matched_parent_and_reproducible_selection(self):
        from tools.continuation_fit import BLOCK, MODEL, PARENT, PRIOR, TRAIN, fit, sha
        from tools.continuation_trial import BLOCK as EVALUATION

        candidate = json.loads(MODEL.read_bytes())
        self.assertEqual(candidate, fit())
        p = candidate["continuation"]
        self.assertEqual(p["parent"], sha(PARENT))
        self.assertEqual(p["prior"], sha(PRIOR))
        self.assertEqual(p["training"], sha(TRAIN))
        self.assertTrue(p["groups"])
        self.assertTrue(set(BLOCK).issubset(candidate["development"]))
        self.assertTrue(set(EVALUATION).isdisjoint(candidate["development"]))
        best = max(
            p["validation"], key=lambda q: (q["value"], q["support"], q["margin"])
        )
        self.assertEqual((p["support"], p["margin"]), (best["support"], best["margin"]))

    def test_training_excludes_rejections_but_retains_their_records(self):
        from tools.continuation_fit import PRIOR, TRAIN, collect

        rows = json.loads(TRAIN.read_bytes())
        prior = json.loads(PRIOR.read_bytes())
        rejected = [c["seed"] for c in prior["cases"] if not c["launch"]["completed"]]
        self.assertEqual([r["seed"] for r in rows if "rejection" in r], rejected)
        with self.assertRaises(ValueError):
            collect(rows[:-1])
        w = next(q for q in rows if "rows" in q)
        w["pcm"] = "0" * 64
        with self.assertRaises(ValueError):
            collect(rows)

    def test_a_missing_branch_or_duplicate_cannot_be_counted_twice(self):
        from tools.continuation_fit import TRAIN, collect

        rows = json.loads(TRAIN.read_bytes())
        w = next(q for q in rows if "rows" in q)
        r = next(q for q in w["rows"] if q.get("trials"))
        r["trials"].append(r["trials"][0])
        with self.assertRaises(ValueError):
            collect(rows)
        del r["trials"]
        with self.assertRaises(ValueError):
            collect(rows)

    def test_all_tied_neighbours_protect_the_entire_segment(self):
        from monobow.continuation import order
        from monobow.phrase import distances
        from tools.continuation_fit import MODEL

        p = json.loads(MODEL.read_bytes())["continuation"]
        selected = 0
        for g in p["groups"]:
            for h, _ in g["examples"]:
                ranked = order(h, g, p["support"], p["margin"])
                if not ranked:
                    continue
                code, _, k = ranked[0]

                def distance(sample, history=h):
                    _, ear, hand = distances(
                        history, [], dict(state=sample[0], score=[])
                    )
                    return ear + hand

                local = sorted(g["examples"], key=distance)[:k]
                effects = [t[1][code] for t in local]
                self.assertTrue(all(e is not None and min(e[:3]) >= 0 for e in effects))
                self.assertLessEqual(sum(e[3] for e in effects), 0)
                self.assertLessEqual(sum(e[4] for e in effects), 0)
                selected += 1
        self.assertGreater(selected, 0)


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tools.continuation_report import REPORT

        cls.report = json.loads(REPORT.read_bytes())

    def test_all_three_comparisons_and_mechanical_gates(self):
        from tools.continuation_report import PAIRS, verify

        verify(self.report)
        for a, b in PAIRS:
            t = self.report["totals"][a + "-" + b]
            self.assertEqual(t[a]["attempted"], 32)
            self.assertEqual(t[b]["attempted"], 32)
            self.assertEqual(t["paired"], t["improved"] + t["worse"] + t["tied"])
            self.assertEqual(
                t[a]["accepted"] - t["change"]["regressed"],
                t["preservation"]["all"]["kept"],
            )
            self.assertEqual(
                t[b]["accepted"] - t[a]["accepted"],
                t["change"]["recovered"] - t["change"]["regressed"],
            )

    def test_fixed_transition_really_uses_the_same_control(self):
        for c in self.report["cases"]:
            left = c["pairs"]["control-launch"]
            right = c["pairs"]["control-continuation"]
            self.assertEqual(left.get("after_pressure"), right.get("after_pressure"))
            for p in c["pairs"].values():
                if p:
                    self.assertLessEqual(p["max_travel_delta_m"], 1e-9)
                    self.assertGreaterEqual(p["prefix_samples"], 0)

    def test_no_overlap_between_cascades_and_isolated_misses(self):
        from tools.continuation_trial import MODES

        for c in self.report["cases"]:
            for mode in MODES:
                t = c[mode]
                if not t["completed"]:
                    self.assertFalse(t["passed"])
                    continue
                failed = {int(v) for v in t["failed"]}
                isolated = {
                    i for i in failed if all(j == i or abs(i - j) > 2 for j in failed)
                }
                cascade = {i for i in failed if i + 1 in failed or i + 2 in failed}
                self.assertEqual(set(t["runs"]["isolated"]), isolated)
                self.assertEqual(set(t["runs"]["cascade_starts"]), cascade)
                self.assertTrue(isolated.isdisjoint(cascade))

    def test_all_three_arms_use_the_same_runtime_sources(self):
        frozen = list(self.report["frozen"].values())
        self.assertEqual(len(frozen), 3)
        for f in frozen[1:]:
            for k in ("sources", "seeds", "runner"):
                self.assertEqual(frozen[0][k], f[k])
        self.assertEqual(len({f["policy"] for f in frozen}), 3)


class Publication(unittest.TestCase):
    def test_uninterrupted_example_really_satisfies_the_original_listener(self):
        from hashlib import sha256

        from scipy.io.wavfile import read

        from monobow.ode import audit
        from tools.continuation_example import MODEL, RECORD, REPORT, WAV, select
        from tools.field_report import STEPS, digest
        from tools.fundamental_fit import NOTES, sha
        from tools.phrase_report import continuity

        seed, ref = select(json.loads(REPORT.read_bytes())["cases"])
        sample = json.loads(RECORD.read_bytes())
        self.assertEqual(sample["world"]["seed"], seed)
        self.assertEqual(sample["coordination_sha256"], sha(MODEL))
        self.assertNotIn("practice", sample)
        self.assertEqual(len(sample["probes"]), 4)
        self.assertEqual(continuity(sample["rows"]), 93)
        self.assertTrue(digest(sample)["passed"])
        self.assertEqual(sample["joints"]["hinges"], 44)
        self.assertEqual(sample["joints"]["steps"], STEPS + sample["pickup"]["steps"])
        self.assertGreater(sample["joints"]["min_limit_margin_deg"], 0)
        self.assertEqual(ref["unloaded"], 0)
        sr, pcm = read(WAV)
        self.assertEqual((sr, pcm.shape, pcm.dtype.name), (24000, (2304000,), "int16"))
        self.assertEqual(sha256(pcm.tobytes()).hexdigest(), ref["pcm"])
        grades = audit(WAV, NOTES)
        self.assertEqual(len(grades), 94)
        self.assertTrue(all(x["passed"] for x in grades))
        self.assertEqual([x["hits"] for x in grades], [x[0] for x in ref["signals"]])

    @staticmethod
    def case(seed, success, changed, prior=False):
        return dict(
            seed=seed,
            control=dict(passed=prior),
            continuation=dict(passed=success, continued=changed),
        )

    def test_no_credit_for_a_baseline_success_or_without_an_intervention(self):
        from tools.continuation_example import select

        cases = [
            self.case(0, True, [3], True),
            self.case(1, True, []),
            self.case(2, False, [2]),
        ]
        with self.assertRaises(ValueError):
            select(cases)
        self.assertEqual(
            select(cases + [self.case(3, True, [2]), self.case(4, True, [3])])[0], 3
        )


class EarlyDecay(unittest.TestCase):
    def sample(self, values, duration=1.0):
        import numpy as np

        from tools.continuation_report import transient

        x = np.zeros((len(values), 6))
        first = 0.21 if duration < 1 else 0.29
        x[:, 0] = first + 0.02 * np.arange(len(values))
        x[:, 4] = values
        return transient(x, duration)

    def test_never_locked_on_is_different_from_a_fall(self):
        d = self.sample([0.21, 0.17, 0.27, 0.22, 0.15, 0.57])
        self.assertTrue(d["weak_entry"])
        self.assertEqual((d["brief"], d["persistent"]), (0, 0))

    def test_exact_threshold_and_recovery_inside_120_ms(self):
        d = self.sample([0.55, 0.38] + [0.3799] * 6 + [0.38, 0.32, 0.41])
        self.assertEqual((d["brief"], d["persistent"]), (2, 0))
        self.assertFalse(d["weak_entry"])

    def test_late_recovery_or_no_audible_recovery_remains_counted(self):
        self.assertEqual(self.sample([0.55] + [0.35] * 7 + [0.53])["persistent"], 1)
        d = self.sample(
            [0.50, 0.50, 0.50, 0.50, 0.50, 0.50, 0.50, 0.50, 0.31, 0.42], 0.5
        )
        self.assertEqual((d["brief"], d["persistent"]), (0, 1))

    def test_falls_after_early_sustain_are_separate(self):
        self.assertEqual(self.sample([0.50] * 11 + [0.12, 0.58])["brief"], 0)


class Prefix(unittest.TestCase):
    def test_original_passes_and_new_weak_windows_do_not_cancel(self):
        from tools.continuation_report import preservation

        def side(misses, low):
            return dict(
                played=4,
                completed=True,
                failed={str(i): "tone" for i in misses},
                early=[dict(low=v, drop=v > 0) for v in low],
            )

        a, b = side([3], [0, 3, 2, 0]), side([1], [2, 0, 0, 1])
        p = preservation([dict(a=a, b=b, after_pressure=[2, 3, 4])], ("a", "b"))
        self.assertEqual((p["all"]["previous"], p["all"]["kept"]), (3, 2))
        self.assertEqual(p["all"]["added_weak"], 3)
        self.assertEqual(p["all"]["removed_weak"], 3)
        self.assertEqual(p["all"]["new_drop"], 2)
        self.assertEqual(p["fixed"]["kept"], 2)
        self.assertEqual(p["fixed"]["added_weak"], 1)

    def test_new_contiguous_block_cannot_appear_in_the_learner(self):
        from tools.continuation_trial import BLOCK, roster
        from tools.launch_trial import BLOCK as DEVELOPMENT

        self.assertEqual(len(BLOCK), 32)
        self.assertEqual(BLOCK, tuple(range(BLOCK[0], BLOCK[-1] + 1)))
        self.assertEqual(roster(DEVELOPMENT), BLOCK)
        with self.assertRaises(ValueError):
            roster((*DEVELOPMENT, BLOCK[0]))

    def test_three_pairings_keep_different_control_denominators(self):
        from tools.continuation_report import comparison

        scenes = [
            dict(
                seed=1,
                control="a",
                launch="b",
                continuation="c",
                pairs={
                    "control-launch": dict(after_pressure=[1]),
                    "control-continuation": dict(after_pressure=[1]),
                    "launch-continuation": dict(after_pressure=[2, 3]),
                },
            )
        ]
        a = comparison(scenes, ("control", "continuation"))[0]
        b = comparison(scenes, ("launch", "continuation"))[0]
        self.assertEqual(a["after_pressure"], [1])
        self.assertEqual(b["after_pressure"], [2, 3])
        self.assertNotIn("control", b)
        self.assertNotIn("launch", a)

    def test_compare_two_executed_launches_and_an_eventual_withdrawal(self):
        from tools.launch_report import prefix

        a = dict(entry=1, bow="old", phrase=dict(launch=dict(spec=[1])))
        b = dict(entry=2, bow="second", phrase=dict(launch=dict(spec=[2])))
        steady = dict(a, phrase=dict(launch=dict(spec=[1], blocked=1)))
        withdrawn = dict(
            entry=2, bow="original", phrase=dict(launch=dict(spec=None, previous=[2]))
        )
        self.assertEqual(prefix([a, b], [steady, withdrawn]), 2)
        self.assertIsNone(prefix([a, b], [a, b]))
        with self.assertRaises(ValueError):
            prefix([a], [dict(steady, bow="unlogged")])

    def test_new_record_cannot_hide_a_change_in_the_inherited_plan(self):
        from tools.launch_report import prefix

        a = dict(entry=1, bow="parent", phrase=dict(code=1))
        b = dict(entry=1, bow="trial", phrase=dict(code=2, launch=dict(spec=[3])))
        with self.assertRaises(ValueError):
            prefix([a], [b])


class Branches(unittest.TestCase):
    def test_failures_load_the_training_bank_without_identifying_notes_at_runtime(self):
        from tools.continuation_train import starting_points
        from tools.launch_report import REPORT

        cases = json.loads(REPORT.read_bytes())["cases"]
        offered, exposed = starting_points(cases)
        self.assertEqual(len(offered), 10)
        self.assertIn(39, exposed)
        self.assertIn(40, offered)
        self.assertNotIn(40, exposed)
        self.assertNotIn(39, offered)

    def test_same_start_independent_continuation_and_sensor_state(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from tools.launch_followup import branch

        rig = SimpleNamespace(fork=lambda: SimpleNamespace(traction=SimpleNamespace()))
        player = SimpleNamespace(
            history=[[1]], base=SimpleNamespace(history=[[2]]), rules={}
        )
        observer = SimpleNamespace(choose=lambda cue, history: history[-1][0])
        with patch("tools.launch_followup.boundary", return_value="same"):
            arm, actor = branch(rig, player, observer)
        actor.history.append([3])
        actor.base.history.append([4])
        self.assertEqual(arm.traction.decay(None), 3)
        self.assertEqual(player.history, [[1]])
        self.assertEqual(player.base.history, [[2]])
