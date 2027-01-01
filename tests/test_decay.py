"""Short, causal pressure changes and the stable-note veto."""

import unittest
from types import SimpleNamespace

from monobow import sustain


class DecayTests(unittest.TestCase):
    def test_confirm_fresh_partition(self):
        from tools import decay_trial as tr

        self.assertTrue(hasattr(tr, "confirmation"))
        self.assertEqual(tr.confirmation(), tuple(range(76000, 76024)))
        self.assertFalse(set(tr.confirmation()) & set(tr.roster()))
        with self.assertRaises(ValueError):
            tr.confirmation([76013])

    def test_confirm_requires_persistent_measured_decline(self):
        self.assertTrue(hasattr(sustain, "confirm"))

        def check(f, slip=0.95, corr=0.98):
            samples = [
                (ms, 1, -24, corr, x) for ms, x in zip([360, 380, 400], f, strict=True)
            ]
            return sustain.confirm(samples, slip)

        self.assertTrue(check([0.44, 0.43, 0.42]))
        self.assertFalse(check([0.43, 0.42, 0.43]))
        self.assertFalse(check([0.46, 0.45, 0.44]))
        self.assertFalse(check([0.43, 0.42, 0.40], slip=1.78))
        self.assertFalse(check([0.43, 0.42, 0.40], corr=0.85))

    def test_confirm_wait_and_veto_preserve_original(self):
        b = SimpleNamespace(
            angle=-0.12,
            duration=1.0,
            finger=2,
            stroke=SimpleNamespace(load=0.136, distance=0.057, speed=0.18),
        )
        for recovered in (False, True):
            m = sustain.DecayMonitor(
                440.0,
                1.0,
                {},
                guard=True,
                policy=SimpleNamespace(decay=lambda cue: 2, confirm=True),
            )
            m.start(b)
            m.drift = 0.8
            m.end = 300
            m.samples = [
                (260, 2.0, -24.0, 0.96, 0.52),
                (280, 2.0, -24.0, 0.96, 0.49),
                (300, 2.0, -24.0, 0.96, 0.46),
            ]
            m.inspect_decay()
            self.assertFalse(m.events)
            self.assertEqual(m.control(380, 0.136, 0.18), (0.136, 0.18, 0.0))
            m.samples.extend(
                [
                    (360, 2.0, -24.0, 0.96, 0.44),
                    (380, 2.0, -24.0, 0.96, 0.43),
                    (400, 2.0, -24.0, 0.96, 0.46 if recovered else 0.41),
                ]
            )
            m.end = 400
            m.recheck()
            self.assertEqual(
                m.control(430, 0.136, 0.18)[0], 0.136 if recovered else 0.065
            )
            self.assertEqual([e["ms"] for e in m.events], [] if recovered else [400])

    def test_forecast_only_consistent_fall(self):
        from monobow import decay

        def prediction(xs):
            return decay.falling(
                dict(
                    ms=300,
                    frames=[
                        [t, 1, -24, 0.98, x]
                        for t, x in zip((260, 280, 300), xs, strict=True)
                    ],
                )
            )

        self.assertTrue(prediction([0.501, 0.48, 0.46]))
        self.assertFalse(prediction([0.46, 0.49, 0.45]))
        self.assertFalse(prediction([0.52, 0.518, 0.514]))
        self.assertFalse(prediction([0.40, 0.38, 0.43]))
        self.assertFalse(decay.falling(self.make_cue()))

    def test_unfamiliar_stroke_is_unchanged(self):
        items = [self.example(0, [1, 0]) for _ in range(3)]
        for e in items:
            e["cue"]["finger"] = 4
        self.assertEqual(self.predict(items), 0)

    def test_scheduled_pickup_failure(self):
        from tools import decay_report as dr

        rejection = dict(
            completed=False, played=0, accepted=0, error="rack", passed=False, failed={}
        )
        d = dr.summary([dict(control=rejection)], "control")
        self.assertEqual(
            (d["attempted"], d["completed"], d["played"], d["passed"], d["mechanical"]),
            (1, 0, 0, 0, 0),
        )

    def test_baseline_review_supplies_no_extra_controller(self):
        from tools import decay_report as dr

        self.assertIsNone(dr.Review().bind(0, []))

    def test_invalid_intervention_is_rejected(self):
        for code in (-1, True, 13):
            b = SimpleNamespace(
                angle=-0.12,
                duration=1.0,
                finger=1,
                stroke=SimpleNamespace(load=0.07, distance=0.064, speed=0.18),
            )
            m = sustain.DecayMonitor(
                440.0,
                1.0,
                {},
                guard=True,
                policy=SimpleNamespace(decay=lambda cue, code=code: code),
            )
            m.start(b)
            m.drift = 0.8
            m.end = 200
            m.samples = [(180, 2.0, -24.0, 0.96, 0.19), (200, 2.0, -24.0, 0.96, 0.18)]
            with self.assertRaises(ValueError):
                m.inspect_decay()

    def test_leave_one_scene_out(self):

        from tools.decay_fit import validate

        good = self.example(0, [1, 0])
        self.assertEqual(validate([[good, good], [good]], 0.42)["wins"], 1)
        self.assertEqual(validate([[good], [good], [good]], 0.42)["wins"], 3)
        bad = self.example(1, [0, 1])
        summary = validate([[bad], [good], [good]], 0.42)
        self.assertEqual(summary["losses"], 1)
        self.assertEqual(summary["wins"], 0)

    def test_fit_rejects_tampered_audio(self):

        from tools.decay_fit import examples

        with self.assertRaisesRegex(ValueError, "replay"):
            examples(
                dict(seed=70000, pcm="xx", rows=[{}]), dict(pcm="yy", completed=True)
            )

    def test_first_sustain_fade_is_separate_from_weak_attack(self):
        import numpy as np

        from tools import decay_report as dr

        track = np.zeros((18, 6))
        track[:, 0] = [0.19 + 0.02 * i for i in range(len(track))]
        track[:, 4] = 0.65
        track[8, 4] = 0.37
        self.assertEqual(dr.early(track, 1.0), dict(low=1, windows=10, drop=True))
        track[:, 4] = 0.15
        self.assertEqual(dr.early(track, 0.5), dict(low=8, windows=8, drop=False))
        track[:, 4] = 0.38
        self.assertEqual(dr.early(track, 1.0), dict(low=0, windows=10, drop=False))

    def test_no_changes_before_a_pressure_event(self):
        from tools import decay_report as dr

        x = dict(entry=1, bow=2, events=[], exit=3, x_end=0.05)
        y = dict(x, decay_drift_mm=[0.5])
        with self.assertRaises(ValueError):
            dr.prefix([x], [dict(y, entry=4)])
        self.assertEqual(dr.prefix([x], [y]), (None, None))
        self.assertEqual(
            dr.prefix([x], [dict(y, events=[dict(kind="decay", ms=200)])]), (1, 200)
        )
        with self.assertRaises(ValueError):
            dr.prefix([x], [dict(y, events=[dict(kind="decay", ms=200)], bow=1)])

    def test_wrong_parent_and_gate_are_rejected(self):
        from monobow.decay import FORMAT, Decay
        from monobow.listener import GATES

        record = dict(
            format=FORMAT,
            threshold=0.42,
            gate=GATES,
            pulses=sustain.PULSES,
            examples=[],
        )
        with self.assertRaises(ValueError):
            Decay(dict(record, pulses=[]))
        with self.assertRaises(ValueError):
            Decay(dict(record, gate=dict(GATES, fundamental_min=0.37)))
        with self.assertRaises(ValueError):
            Decay(dict(record, examples=[dict(state=[], effects=[])]))

    def make_cue(self, f=0.2, drift=0.9):
        return dict(
            ms=200,
            angle=-0.12,
            finger=0,
            duration=1.0,
            distance=0.057,
            load=0.13,
            speed=0.176,
            drift=drift,
            frames=[[180, 1, -24, 0.96, f - 0.02], [200, 1, -24, 0.97, f]],
        )

    def predict(self, patterns, *, drift=0.9, history=None, **flags):

        from monobow.decay import decide

        if history is None:
            history = [[1, 0.60, 2, 0.8, 0.5, 0.17]] * 3
        return decide(self.make_cue(drift=drift), history, patterns, **flags)

    def example(self, outcome, effects, history=None):
        if history is None:
            history = [[1, 0.60, 2, 0.8, 0.5, 0.17]] * 3
        return dict(
            cue=self.make_cue(),
            state=history,
            base=outcome,
            effects=[None if ok is None else [ok, 0.95, 0.53] for ok in effects]
            + [None] * (12 - len(effects)),
        )

    def test_protect_matched_success(self):
        repairs = [self.example(0, [1, 0])] * 5
        self.assertEqual(self.predict(repairs), 1)
        self.assertEqual(self.predict(repairs + [self.example(1, [0, 1])]), 0)
        self.assertEqual(self.predict(repairs + [self.example(1, [None, 1])]), 0)

    def test_require_repeated_rescue_and_contact_reserve(self):
        one = self.example(0, [1, 0])
        self.assertEqual(self.predict([one]), 0)
        self.assertEqual(self.predict([one] * 4, drift=1.8), 0)
        self.assertEqual(self.predict([one] * 4, history=[]), 0)

    def test_history_changes_action_selection(self):
        normal = [1, 0.60, 2, 0.8, 0.5, 0.17]
        for column, alternate, flag in ((1, 0.25, "sound"), (3, 1.4, "touch")):
            changed = normal.copy()
            changed[column] = alternate
            before = [changed, changed, normal]
            patterns = [self.example(0, [1, 0])] * 3 + [
                self.example(0, [0, 1], before)
            ] * 3
            self.assertEqual(self.predict(patterns, history=before), 2)
            self.assertEqual(self.predict(patterns, history=before, **{flag: False}), 1)
            self.assertEqual(self.predict(patterns, history=before[-1:]), 1)

    def test_disallow_ambiguous_and_unsafe_sensors(self):
        repairs = [self.example(0, [1, 0])] * 4
        self.assertEqual(self.predict(repairs, drift=float("nan")), 0)
        self.assertEqual(self.predict(repairs, history=[[1, 0.62, 2, 0.8, 0, 0.2]]), 0)
        self.assertEqual(
            self.predict(repairs, history=[[1, 0.62, 2, 1.95, 0.5, 0.2]]), 0
        )
        self.assertEqual(self.predict([self.example(1, [1, 1])] * 4), 0)

    def test_grip_validation(self):
        from tools import traction_report as tr

        self.assertEqual(
            tr.decay_slip(
                dict(decay_drift_mm=[0.7], slip_mm=1.2, prefix_slip_mm=0.8), 0.5
            ),
            0.7,
        )
        self.assertEqual(
            tr.decay_slip(
                dict(decay_drift_mm=[1.1], slip_mm=1.2, prefix_slip_mm=0.8), 1
            ),
            1.1,
        )
        self.assertIsNone(
            tr.decay_slip(dict(decay_drift_mm=[], slip_mm=1.2, prefix_slip_mm=0.8), 1)
        )
        for invalid, seconds in (
            ([0.9], 0.5),
            ([float("nan")], 1),
            ([0.6], 1),
            ([0.8, 1.0], 1),
            ([1.3], 1),
        ):
            with self.assertRaises(ValueError):
                tr.decay_slip(
                    dict(decay_drift_mm=invalid, slip_mm=1.2, prefix_slip_mm=0.8),
                    seconds,
                )

    def test_scattered_counts_only_new_losses(self):

        from tools.decay_report import changes
        from tools.fundamental_report import runs

        def summary(arr):
            return dict(
                played=9,
                failed={str(i): "tone" for i in arr},
                runs=runs([i not in arr for i in range(1, 10)]),
            )

        d = changes(summary([1, 2, 8]), summary([2, 5, 8]))
        self.assertEqual(d["regressed"], [5])
        self.assertEqual(d["new_isolated"], [5])
        self.assertEqual(d["separated"], [2])
        self.assertEqual(d["recovered"], [1])

    def test_holdout(self):

        from tools.decay_train import SEEDS
        from tools.decay_trial import roster

        self.assertEqual(len(set(roster())), 64)
        self.assertTrue(set(roster()).isdisjoint(SEEDS))
        with self.assertRaises(ValueError):
            roster([74003])

    def test_single_replacement_and_release(self):
        b = SimpleNamespace(
            angle=-0.12,
            duration=1.0,
            finger=1,
            stroke=SimpleNamespace(load=0.07, distance=0.064, speed=0.18),
        )
        for k in range(1, len(sustain.PULSES) + 1):
            m = sustain.DecayMonitor(
                440.0,
                1.0,
                {},
                guard=True,
                policy=SimpleNamespace(decay=lambda cue, k=k: k),
            )
            m.start(b)
            m.drift = 0.8
            m.end = 200
            m.samples = [(180, 2.0, -24.0, 0.96, 0.19), (200, 2.0, -24.0, 0.96, 0.18)]
            m.action = {"offset_mm": 4}
            m.events = [dict(kind="tone", ms=200)]
            m.inspect_decay()
            self.assertEqual([e["kind"] for e in m.events], ["decay"])
            self.assertEqual(m.control(200, 0.07, 0.18), (0.07, 0.18, 0.0))
            for j in (210, 225, 250, 300, 600, 950):
                load, v, _ = m.control(j, 0.07, 0.18)
                self.assertTrue(0.0099 <= load <= 0.25)
                self.assertEqual(v, 0.18)
                self.assertTrue(0.025 <= m.bridge(j, 0.064) <= 0.085)
            self.assertEqual(m.control(950, 0.07, 0.18), (0.07, 0.18, 0.0))
            self.assertEqual(m.bridge(950, 0.064), 0.064)

    def test_weak_short_needs_early_attention(self):
        b = SimpleNamespace(angle=-0.12, duration=0.5)
        self.assertTrue(sustain.checkpoint(b, [(180, 2, -24, 0.97, 0.18)]))
        self.assertFalse(sustain.checkpoint(b, [(180, 2, -24, 0.97, 0.50)]))
        self.assertFalse(sustain.checkpoint(b, [(200, 2, -24, 0.97, 0.18)]))

    def test_clean_attack_then_fade(self):
        b = SimpleNamespace(angle=-0.12, duration=1.0)
        early = [(180, 1, -25, 0.96, 0.52), (200, 1, -25, 0.95, 0.55)]
        self.assertFalse(sustain.checkpoint(b, early))
        late = early + [
            (t, 1, -25, 0.99, f)
            for t, f in zip(
                range(220, 301, 20), (0.53, 0.49, 0.46, 0.44, 0.43), strict=True
            )
        ]
        self.assertTrue(sustain.checkpoint(b, late))
        self.assertFalse(sustain.checkpoint(b, late[:-1]))
        self.assertFalse(sustain.checkpoint(b, late[:-1] + [(300, 1, -25, 0.99, 0.56)]))
