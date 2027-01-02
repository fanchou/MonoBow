"""Causal pressure corrections and the conditions under which they are withheld."""

import copy
import unittest


def cue(frac=0.25, slip=1.1, rho=0.97):
    return dict(
        ms=200,
        angle=0.12,
        finger=4,
        duration=1.0,
        distance=0.032,
        speed=0.2,
        load=0.198,
        drift=slip,
        frames=[[180, -1.2, -27.9, 0.95, 0.32], [200, -0.8, -28.0, rho, frac]],
    )


def history(frac=0.55, slip=1.05):
    return [[1, 1.0, frac, 1.3, slip, 0.7, 0.23, 0, 1] for _ in range(3)]


def event(index, low=0.28, good=False, veto=False):
    label = [
        int(not good),
        0,
        0,
        -3 if not good else 0,
        0,
        1.1 if not good else 0.03,
        0.02,
    ]
    return dict(
        seed=index,
        cue=cue(low),
        history=[q[1:7] for q in history()],
        effects=[None, None, None if veto else label, *([None] * 9)],
    )


class Trust(unittest.TestCase):
    def test_require_low_fundamental_with_established_pitch_and_contact(self):
        from monobow.catch import eligible

        self.assertTrue(eligible(cue(), history()))
        for bad in [
            cue(0.38),
            cue(slip=1.50),
            cue(rho=0.82),
            dict(cue(), ms=300),
            dict(cue(), duration=0.5),
        ]:
            self.assertFalse(eligible(bad, history()))
        for k, val in [(1, None), (1, 15.2), (2, -38), (4, float("nan"))]:
            bad = cue()
            bad["frames"][-1][k] = val
            self.assertFalse(eligible(bad, history()))
        self.assertFalse(eligible(cue(), history()[-1:]))
        damaged = history()
        damaged[0][7] = 1
        self.assertFalse(eligible(cue(), damaged))

    def test_regression_in_one_start_excludes_the_pulse(self):
        from tools.catch_fit import screen

        rows = [event(i) for i in range(8)]
        self.assertEqual(screen(rows)["codes"], [3])
        rows[-1] = event(7, veto=True)
        self.assertIsNone(screen(rows))

    def test_natural_recovery_near_the_threshold_shrinks_the_trigger_region(self):
        from tools.catch_fit import screen

        rows = [event(i) for i in range(8)]
        rows.append(event(8, low=0.355, good=True, veto=True))
        chosen = screen(rows)
        self.assertLessEqual(chosen["ceiling"], 0.355)
        self.assertGreater(chosen["ceiling"], 0.28)
        self.assertEqual(chosen["worlds"], 8)

    def test_repeat_visits_cannot_replace_independent_support(self):
        from tools.catch_fit import screen

        self.assertIsNone(screen([event(3) for _ in range(12)]))
        self.assertIsNone(screen([event(i, good=i >= 1) for i in range(12)]))

    def test_commands_are_matched_by_contact_and_timing(self):
        from monobow.catch import family

        self.assertEqual(family(cue()), family(dict(cue(), drift=1.15)))
        for other in [
            dict(cue(), angle=-0.12),
            dict(cue(), finger=0),
            dict(cue(), load=0.11),
            dict(cue(), duration=1.5),
        ]:
            self.assertNotEqual(family(cue()), family(other))

    def test_prior_pulse_keeps_priority_and_safety_gates_are_unchanged(self):
        from monobow.catch import Catch
        from monobow.listener import GATES
        from monobow.sustain import PULSES
        from tools.catch_fit import screen

        item = screen([event(i) for i in range(8)])
        data = dict(
            format=Catch.FORMAT,
            gate=GATES,
            pulses=list(map(list, PULSES)),
            groups=[item],
        )
        controller = Catch(data)
        self.assertEqual(controller.choose(cue(0.28), history()), 3)
        self.assertEqual(controller.choose(cue(0.37), history()), 0)
        self.assertEqual(controller.choose(cue(0.28, 1.6), history()), 0)
        self.assertEqual(controller.choose(dict(cue(0.28), angle=-0.12), history()), 0)
        with self.assertRaises(ValueError):
            Catch(dict(data, gate=dict(GATES, fundamental_min=0.34)))
        broken = copy.deepcopy(data)
        broken["groups"][0]["codes"] = [13]
        with self.assertRaises(ValueError):
            Catch(broken)
        with self.assertRaises(ValueError):
            Catch(dict(data, groups=[item, item]))


class Timing(unittest.TestCase):
    @staticmethod
    def note(*events):
        return dict(
            entry=1,
            bow="same",
            phrase=dict(code=0),
            events=list(events),
            prefix_slip_mm=0.91,
        )

    def test_feedback_is_compared_at_the_first_new_pulse_only(self):
        from tools.catch_report import first_change

        old = dict(kind="decay", ms=180, code=3)
        new = dict(kind="decay", ms=200, code=8)
        tone = dict(kind="tone", ms=200)
        before = [self.note(old), self.note(), self.note(tone)]
        after = [self.note(old), self.note(), self.note(new)]
        self.assertEqual(first_change(before, after), (3, 200))
        self.assertEqual(first_change(before, before), (None, None))

    def test_changed_grip_or_earlier_command_invalidates_prefix(self):
        from tools.catch_report import first_change

        new = dict(kind="decay", ms=200, code=8)
        for extra in (
            dict(prefix_slip_mm=1.2),
            dict(phrase=dict(code=1)),
            dict(entry=3),
            dict(bow="later"),
        ):
            with self.assertRaises(ValueError):
                first_change([self.note()], [dict(self.note(new), **extra)])
        with self.assertRaises(ValueError):
            first_change([self.note(dict(kind="pitch", ms=180))], [self.note(new)])
        with self.assertRaises(ValueError):
            first_change([self.note()], [self.note(dict(kind="decay", ms=300, code=8))])


class Guard(unittest.TestCase):
    def test_priority_preserves_existing_pulses(self):
        import json
        from unittest.mock import patch

        from monobow.catch import Catch
        from monobow.decay import Decay
        from monobow.listener import GATES
        from monobow.sustain import PULSES
        from tools.catch_fit import screen
        from tools.response_fit import MODEL

        params = json.loads(MODEL.read_bytes())["decay"]
        group = screen([event(i) for i in range(7)])
        child = dict(format=Catch.FORMAT, gate=GATES, pulses=PULSES, groups=[group])
        old = Decay(params)
        new = Decay(dict(params, catch=child))
        with patch("monobow.decay.decide", return_value=11):
            self.assertEqual(new.choose(cue(), history()), 11)
        with patch("monobow.decay.decide", return_value=0):
            self.assertEqual(old.choose(cue(0.28), history()), 0)
            self.assertEqual(new.choose(cue(0.28), history()), 3)
            self.assertEqual(new.choose(cue(0.28), history()[:2]), 0)
            self.assertEqual(new.choose(cue(0.28), history(slip=2)), 0)

    def test_unreliable_second_frame_and_invalid_history(self):
        from monobow.catch import eligible

        for v in (float("nan"), float("inf"), -float("inf")):
            self.assertFalse(eligible(cue(v), history()))
            self.assertFalse(eligible(cue(slip=v), history()))
            self.assertFalse(eligible(cue(), history(frac=v)))
            bad = cue()
            bad["frames"][0][2] = v
            self.assertFalse(eligible(bad, history()))
        bad = cue()
        bad["frames"][0][0] = 170
        self.assertFalse(eligible(bad, history()))

    def test_support_alone_cannot_license_a_pulse(self):
        from tools.catch_fit import screen

        rows = [event(i) for i in range(6)]
        for column in (3, 4):
            changed = copy.deepcopy(rows)
            changed[-1]["effects"][2][column] = 1
            self.assertIsNone(screen(changed))
        rows[-1]["effects"] = rows[-1]["effects"][:-1]
        with self.assertRaises(ValueError):
            screen(rows)

    def test_unchanged_prior_cost_beats_tied_corrections(self):
        from monobow.catch import predict
        from monobow.phrase import state

        h = state(history())
        g = dict(codes=[1, 2], examples=[[cue(), h, [0.2, 0.2, 0.2]]] * 6)
        self.assertEqual(predict(cue(), h, g), 0)
        g["examples"] = [[cue(), h, [0.3, 0.25, 0.1]]] * 6
        self.assertEqual(predict(cue(), h, g), 2)
        self.assertEqual(predict(cue(slip=0), h, g), 0)

    def test_transfer_uses_both_modalities_and_older_history(self):
        from monobow.catch import predict
        from monobow.phrase import state

        a, b = state(history()), state(history(0.28, 1.74))
        b[-1] = a[-1]
        samples = [[cue(), a, [0.9, 0.1, 0.75]]] * 5 + [
            [cue(), b, [0.9, 0.75, 0.1]]
        ] * 5
        g = dict(codes=[3, 8], examples=samples)
        self.assertEqual(predict(cue(), a, g), 3)
        self.assertEqual(predict(cue(), b, g), 8)
        self.assertEqual(predict(cue(), b[-1:], g), 3)
        self.assertEqual(predict(cue(), a, dict(g, examples=samples[::-1])), 3)
        for idx in (2, 4):
            c = copy.deepcopy(a)
            for row in c[:-1]:
                row[idx] = 0.3 if idx == 2 else 1.55
            f = dict(g, examples=samples[:5] + [[cue(), c, [0.9, 0.75, 0.1]]] * 5)
            self.assertEqual(predict(cue(), c, f), 8)
            kwargs = {"sound": False} if idx == 2 else {"touch": False}
            self.assertEqual(predict(cue(), c, f, **kwargs), 3)


class PairedDevelopment(unittest.TestCase):
    def test_unseen_scenes_are_excluded_together(self):
        from tools.catch_fit import validation

        rows = [event(i) for i in range(5)]
        # No fold can retain support if every visit to that scene is removed.
        self.assertEqual(validation([rows + rows])["interventions"], 0)
        rows.append(event(6))
        stats = validation([rows])
        self.assertEqual(stats["interventions"], 6)
        self.assertEqual(stats["recovered"], 6)
        self.assertEqual(stats["vetoed"], 0)
        rows[-1] = event(6, veto=True)
        self.assertEqual(validation([rows])["vetoed"], 1)

    def test_action_bank_must_be_complete_and_paired(self):
        from tools.catch_fit import observations

        item = dict(cue=cue(), trials=[dict(code=7)] * 12)
        with self.assertRaises(ValueError):
            observations([dict(seed=0, rows=[item])])

    def test_successors_keep_all_passes_and_early_margins(self):
        from tools.response_fit import outcome

        base = [
            dict(signals=row, low=0, drop=0, corrections=0, minimum=0.57)
            for row in history()
        ]
        base[0]["signals"][0] = 0
        trial = copy.deepcopy(base)
        trial[0]["signals"][0] = 1
        self.assertEqual(outcome(base, dict(results=trial))[0], 1)
        for j in (1, 2):
            for field in ("drop", "low"):
                worse = copy.deepcopy(trial)
                worse[j][field] = 1
                self.assertIsNone(outcome(base, dict(results=worse)))
            spoiled = copy.deepcopy(trial)
            spoiled[j]["signals"][0] = 0
            self.assertIsNone(outcome(base, dict(results=spoiled)))

    def test_pair_is_frozen_and_disjoint_from_development(self):
        from tools.catch_trial import BLOCK, MODELS, roster

        self.assertEqual(BLOCK, tuple(range(81000, 81064)))
        self.assertEqual(tuple(MODELS), ("response", "catch"))
        self.assertEqual(roster([79000, 80031]), BLOCK)
        with self.assertRaises(ValueError):
            roster([81063])


class Attribution(unittest.TestCase):
    def test_changing_an_already_executed_pulse_is_not_a_rescue(self):
        from tools.catch_report import first_change

        a = Timing.note(dict(kind="decay", ms=200, code=3))
        b = Timing.note(dict(kind="decay", ms=200, code=8))
        with self.assertRaises(ValueError):
            first_change([a], [b])
        with self.assertRaises(ValueError):
            first_change([b], [Timing.note()])
        with self.assertRaises(ValueError):
            first_change(
                [dict(Timing.note(), decay_drift_mm=[0.98])],
                [dict(b, decay_drift_mm=[0.99])],
            )

    def test_matching_sound_extends_to_exactly_the_decision_time(self):
        from pathlib import Path
        from unittest.mock import patch

        import numpy as np

        from monobow.string import SR
        from tools.catch_report import compare_pulse
        from tools.fundamental_fit import NOTES

        a, b = Timing.note(), Timing.note(dict(kind="decay", ms=200, code=8))
        for row in (a, b):
            row.update(bow={"stroke": {"load": 0.12}}, x_end=0.05)
        before = dict(rows=[a, a])
        after = dict(rows=[a, b])
        count = round((NOTES[0].duration + 0.2) * SR)
        x = np.zeros(count + 30, dtype=np.int16)
        y = x.copy()
        y[count] = 7
        r = dict(completed=True, failed={}, played=2, runs=dict(isolated=[]))

        def pair():
            with patch(
                "tools.launch_report.wavfile.read", side_effect=[(SR, x), (SR, y)]
            ):
                return compare_pulse(before, after, r, r, [Path("a"), Path("b")])

        self.assertEqual(pair()["prefix_samples"], count)
        self.assertEqual(pair()["ms"], 200)
        y[count - 1] = 1
        with self.assertRaisesRegex(ValueError, "sound"):
            pair()

    def test_unseen_and_safe_histories_do_not_generate_corrections(self):
        from monobow.catch import Catch
        from monobow.listener import GATES
        from monobow.sustain import PULSES
        from tools.catch_fit import screen
        from tools.catch_report import decision

        group = screen([event(i) for i in range(6)])
        policy = Catch(
            dict(format=Catch.FORMAT, gate=GATES, pulses=PULSES, groups=[group])
        )
        self.assertEqual(decision(policy, cue(0.28), history())["code"], 3)
        self.assertEqual(decision(policy, cue(0.37), history())["code"], 0)
        self.assertEqual(decision(policy, dict(cue(), finger=1), history())["code"], 0)
        self.assertEqual(decision(policy, cue(), history()[-1:])["code"], 0)


class RecoverySlope(unittest.TestCase):
    @staticmethod
    def rising(a, b):
        obs = cue(b)
        obs["frames"][0][-1] = a
        return obs

    def test_forecast_to_the_start_of_scoring_is_causal(self):
        from monobow.catch import recovering

        self.assertTrue(recovering(self.rising(0.07, 0.135)))
        self.assertFalse(recovering(self.rising(0.14, 0.16)))
        self.assertFalse(recovering(self.rising(0.31, 0.20)))
        self.assertFalse(recovering(self.rising(0.21, 0.21)))
        self.assertTrue(recovering(self.rising(0.2, 0.23)))
        self.assertFalse(recovering(self.rising(0.2, 0.229)))

    def test_rising_examples_do_not_count_as_support_and_keep_their_original_action(
        self,
    ):
        from monobow.catch import Catch
        from monobow.listener import GATES
        from monobow.sustain import PULSES
        from tools.catch_fit import screen

        rows = [event(i) for i in range(5)]
        rising = event(5, veto=True)
        rising["cue"] = self.rising(0.08, 0.15)
        self.assertIsNone(screen(rows[:4] + [rising]))
        g = screen([*rows, rising])
        self.assertEqual(g["worlds"], 5)
        observer = Catch(
            dict(format=Catch.FORMAT, gate=GATES, pulses=PULSES, groups=[g])
        )
        self.assertEqual(observer.choose(rising["cue"], history()), 0)
        self.assertEqual(observer.choose(cue(0.28), history()), 3)
        self.assertIsNone(screen([*rows, rising], forecast=False))


class DevelopmentCheck(unittest.TestCase):
    def test_only_first_change_can_be_predicted_from_a_frozen_parent(self):
        from monobow.catch import Catch
        from monobow.listener import GATES
        from monobow.sustain import PULSES
        from tools.catch_check import expected
        from tools.catch_fit import screen

        policy = Catch(
            dict(
                format=Catch.FORMAT,
                gate=GATES,
                pulses=PULSES,
                groups=[screen([event(i) for i in range(5)])],
            )
        )
        rows = [dict(base={"signals": r}) for r in history() * 3]
        self.assertIsNone(expected(dict(rows=rows), policy))
        rows[5].update(cue=cue(0.28), prefix="hash")
        rows[6].update(cue=cue(0.28), prefix="again")
        self.assertEqual(
            expected(dict(rows=rows), policy), dict(note=6, code=3, prefix="hash")
        )
        self.assertIsNone(expected(dict(seed=1, rejection="collision"), policy))


class FrozenLibrary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json

        from tools.catch_fit import MODEL, TRAIN

        cls.worlds = json.loads(TRAIN.read_bytes())
        cls.data = json.loads(MODEL.read_bytes())

    def test_all_matched_histories_rebuild_the_frozen_policy(self):
        import json

        from monobow.listener import GATES
        from monobow.sustain import PULSES
        from tools.catch_fit import DEVELOPMENT, PARENT, TRAIN, fit
        from tools.fundamental_fit import sha

        self.assertEqual(fit(), self.data)
        d = self.data["decay"]["catch"]
        self.assertEqual(d["training"], sha(TRAIN))
        self.assertEqual(d["gate"], GATES)
        self.assertEqual(d["pulses"], list(map(list, PULSES)))
        self.assertEqual(d["parent"], sha(PARENT))
        original = json.loads(PARENT.read_bytes())
        before = copy.deepcopy(self.data)
        before["decay"].pop("catch")
        self.assertEqual(
            before.pop("development"),
            sorted(set(original["development"]) | set(DEVELOPMENT)),
        )
        original.pop("development")
        self.assertEqual(before, original)
        self.assertEqual(tuple(w["seed"] for w in self.worlds), DEVELOPMENT)
        self.assertEqual(len(DEVELOPMENT), 64)
        self.assertTrue(d["groups"])

    def test_changing_partition_or_dropping_a_pulse_is_rejected(self):
        from tools.catch_fit import collect, observations

        with self.assertRaises(ValueError):
            collect(self.worlds[1:])
        with self.assertRaises(ValueError):
            collect([self.worlds[1], *self.worlds[1:]])
        altered = copy.deepcopy(self.worlds)
        test = next(r for w in altered for r in w.get("rows", []) if "cue" in r)
        test["trials"].pop()
        with self.assertRaises(ValueError):
            observations(altered)

    def test_tampered_entry_or_pre_action_feedback_fails_matching(self):
        import json

        from monobow.decay import Decay
        from tools.catch_fit import SOURCES, matched

        reader = SOURCES["continuation"]
        original = json.loads(reader.REPORT.read_bytes())["cases"]
        parent = Decay(json.loads(reader.MODEL.read_bytes())["decay"])
        index = next(
            i
            for i, w in enumerate(self.worlds)
            if any("cue" in r for r in w.get("rows", []))
        )
        for field in ("steps", "history", "base", "prefix", "pcm"):
            w = copy.deepcopy(self.worlds[index])
            r = next(row for row in w["rows"] if "cue" in row)
            if field == "steps":
                r["entry"]["steps"] += 1
            elif field == "history":
                r["history"][0][1] += 0.004
            elif field == "base":
                r["base"]["signals"][5] += 0.002
            elif field == "prefix":
                r["prefix"] = "00"
            else:
                w["pcm"] = "0" * 64
            with self.assertRaises(ValueError):
                matched(w, original[index], "continuation", w["policy"], parent)

    def test_screened_pulses_never_spoil_a_historical_pass(self):
        from monobow.catch import Catch
        from tools.catch_fit import observations

        policy = Catch(self.data["decay"]["catch"])
        rescued = 0
        for rows in observations(self.worlds):
            for r in rows:
                history = [[1, *h, 0, 1] for h in r["history"]]
                code = policy.choose(r["cue"], history)
                if not code:
                    continue
                y = r["effects"][code - 1]
                self.assertIsNotNone(y)
                self.assertGreaterEqual(min(y[:3]), 0)
                self.assertLessEqual(max(y[3:5]), 0)
                rescued += y[0]
        self.assertGreater(rescued, 0)


class Playback(unittest.TestCase):
    def test_two_arm_player_has_one_pair_and_rejects_malformed_blocks(self):
        from pathlib import Path

        from tools.continuation_view import groups

        modes = ("response", "catch")
        data = dict(cases=[], notes=[], totals={"response-catch": {"accepted": 2}})
        output = groups(
            Path("."), data, modes, dict(response="原动作", catch="纠偏"), {}, "XVIII"
        )
        self.assertEqual(len(output), 1)
        self.assertEqual(output[0]["names"], ["原动作", "纠偏"])
        self.assertEqual(output[0]["totals"], dict(accepted=2))
        with self.assertRaises(ValueError):
            groups(Path("."), data, modes[:1], {}, {}, "bad")

    def test_200_ms_decisions_have_their_own_navigation_and_timing(self):
        from pathlib import Path

        from tools.catch_view import NAMES

        page = Path("monobow/web/launch.html").read_text(encoding="utf8")
        self.assertEqual(tuple(NAMES), ("response", "catch"))
        for item in (
            'id="rescue"',
            'id="rising"',
            'id="cueMark"',
            "b.catches",
            "probes_200",
            "current.pulses",
        ):
            self.assertIn(item, page)


class ChainAudit(unittest.TestCase):
    def test_different_history_must_not_be_attributed_to_a_match(self):
        from tools.catch_report import check_prefix
        from tools.decay_report import changes

        probe = dict(note=2, cue=cue(), history=history())
        ref = dict(
            played=3,
            failed={"2": "fundamental"},
            runs=dict(isolated=[2]),
            probes_200=[dict(probe, code=0)],
            signals=[[1], [0], [1]],
            pcm="p",
        )
        test = dict(
            ref,
            failed={},
            runs=dict(isolated=[]),
            probes_200=[dict(probe, code=9)],
            signals=[[1], [1], [1]],
            pcm="q",
        )
        diff = changes(ref, test)
        check_prefix(ref, test, 2, diff)
        for key, value in [
            ("signals", [[0], [1], [1]]),
            ("probes_200", []),
            ("probes_200", [dict(probe, history=history(0.62), code=9)]),
        ]:
            with self.assertRaises(ValueError):
                check_prefix(ref, dict(test, **{key: value}), 2, diff)
        with self.assertRaises(ValueError):
            check_prefix(ref, test, 2, dict(diff, recovered=[]))
        with self.assertRaises(ValueError):
            check_prefix(ref, test, None, diff)
        check_prefix(ref, ref, None, changes(ref, ref))

    def test_all_predicted_interventions_are_checked_from_pickup(self):
        import json

        from tools.catch_check import MODEL, PRIOR, REPORT, TRAIN, affected
        from tools.fundamental_fit import sha
        from tools.response_check import summary

        report = json.loads(REPORT.read_bytes())
        model = json.loads(MODEL.read_bytes())
        _, cases, first = affected(
            model,
            json.loads(TRAIN.read_bytes()),
            json.loads(PRIOR.read_bytes())["cases"],
        )
        self.assertEqual(report["prior"], sha(PRIOR))
        self.assertEqual(report["policy"], sha(MODEL))
        self.assertEqual(report["first"], first)
        self.assertEqual(report["totals"], summary(report["cases"]))
        for parent, action, actual in zip(cases, first, report["cases"], strict=True):
            self.assertEqual(parent["seed"], actual["seed"])
            self.assertEqual(parent["response"]["pcm"], actual["parent_pcm"])
            self.assertEqual(action["note"], actual["actions"][0])
            self.assertEqual(actual["after"], 94 - len(actual["failed"]))
            self.assertFalse(actual["change"]["regressed"])


class Qualification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json

        from tools.catch_report import REPORT

        cls.report = json.loads(REPORT.read_bytes())

    def test_each_take_reconciles_with_the_frozen_control(self):
        from tools.catch_report import BLOCK, MODELS, verify
        from tools.continuation_report import summarize
        from tools.decay_report import changes

        verify(self.report)
        cases = self.report["cases"]
        self.assertEqual([c["seed"] for c in cases], list(BLOCK))
        self.assertEqual(self.report["totals"], summarize(cases, MODELS))
        for c in cases:
            left, right = c["response"], c["catch"]
            if not left["completed"]:
                self.assertEqual(left, right)
                continue
            pair = c["pairs"]["response-catch"]
            self.assertEqual(changes(left, right), pair["change"])
            self.assertEqual(pair["first"], next(iter(right["catches"]), None))
            if not right["catches"]:
                self.assertEqual(left["pcm"], right["pcm"])
                self.assertEqual(left["signals"], right["signals"])

    def test_unsupported_or_mistimed_catch_is_rejected(self):
        from tools.catch_report import verify

        cases = self.report["cases"]
        i = next(i for i, c in enumerate(cases) if c["catch"].get("catches"))
        for field in ("prefix", "hand", "alternative", "command"):
            case = copy.deepcopy(cases[i])
            d = case["catch"]
            obs = next(r for r in d["probes_200"] if r["code"])
            if field == "prefix":
                case["pairs"]["response-catch"]["prefix_samples"] -= 1
            elif field == "hand":
                obs["history"][0][4] += 0.02
            elif field == "alternative":
                obs["alternatives"]["no_audio"] = -1
            else:
                event = next(
                    e
                    for e in d["commands"]
                    if e["note"] == obs["note"]
                    and e["kind"] == "decay"
                    and e["ms"] == 200
                )
                event["ms"] = 220
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(dict(self.report, cases=[*cases[:i], case, *cases[i + 1 :]]))

    def test_even_a_lost_perfect_scene_stays_in_the_denominator(self):
        c = next(c for c in self.report["cases"] if c["seed"] == 81017)
        self.assertTrue(c["response"]["passed"])
        self.assertFalse(c["catch"]["passed"])
        self.assertIn(72, c["pairs"]["response-catch"]["change"]["regressed"])
        self.assertIn(81017, self.report["totals"]["response-catch"]["lost_perfect"])

    def test_original_first_take_passes_the_unmodified_grader(self):
        import json

        from tools.catch_example import MODEL, RECORD, WAV, Review, select
        from tools.launch_example import certify

        seed, ref = select(self.report["cases"], "catch", "response", "catches")
        raw = json.loads(RECORD.read_bytes())
        self.assertNotIn("practice", raw)
        self.assertEqual(seed, 81013)
        self.assertEqual(raw["world"]["seed"], seed)
        self.assertGreater(len(ref["catches"]), 0)
        self.assertEqual(ref["links"], 93)
        self.assertEqual(len(raw["probes"]), 4)
        result = certify(RECORD, WAV, seed, ref, MODEL, Review)
        self.assertEqual((result["played"], result["accepted"]), (94, 94))
        self.assertEqual((result["stable"], result["windows"]), (2545, 2546))
        self.assertEqual(result["unloaded"], 0)
        self.assertEqual(result["pcm"], ref["pcm"])
