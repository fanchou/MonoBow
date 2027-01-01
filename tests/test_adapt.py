"""Validate the sensor boundary, shared search, profile lookup and held-out trials."""

import json
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from monobow.adapt import FORMAT, candidates, probe, proposal, retrieve, retune, tune
from monobow.explore import length
from monobow.listener import GATES
from monobow.memory import SkillBank, context
from monobow.solo import read_score
from tests.test_freebow import result
from tools.field_audit import run
from tools.probe_fit import select


class AdaptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = result("recital")
        cls.bank = SkillBank.learn(cls.source)
        cls.notes = read_score(cls.source["score"])
        cls.roots = cls.bank.plan(cls.notes, 0.179)
        cls.stations = cls.bank.data["stations"]

    def test_calibration_requires_usable_reading_and_stopped_string(self):
        b = self.roots[0]
        n = self.notes[0]
        observation = dict(angle=b.angle, used=True, cents=4.1)
        self.assertLess(tune(b, n, [observation], self.stations).stop, b.stop)
        self.assertGreater(
            tune(b, n, [dict(observation, cents=-4)], self.stations).stop, b.stop
        )
        for bad in (
            dict(observation, used=False, cents=1200),
            dict(observation, angle=0.36),
        ):
            self.assertEqual(tune(b, n, [bad], self.stations), b)
        opened = next(x for x in self.roots if not x.finger and x.angle == b.angle)
        self.assertEqual(tune(opened, n, [observation], self.stations), opened)
        self.assertEqual(probe(self.stations[0]).duration, 0.5)
        self.assertFalse(probe(self.stations[0]).finger)

    def test_probings_require_safety_and_worst_case_stability(self):
        def data(safe, stable):
            return [dict(used=True, safe=safe, stable=stable, fundamental=0.6)] * 4

        a = [data(False, 1), data(True, 0.9), data(True, 1)]
        b = [data(True, 1), data(True, 0.88), data(True, 0.82)]
        self.assertEqual(select([10, 20, 30], [a, b]), [20] * 4)
        with self.assertRaises(ValueError):
            select([1], [a[:1]])

    def test_population_never_mix_and_match_independent_winners(self):
        b = self.roots[0]

        def verdict(ok, safe=True):
            return dict(
                grip=safe,
                passed=ok and safe,
                peak_N=0.2,
                audio=dict(stable=float(ok), passed=ok, timing=True, score=100 * ok),
            )

        results = iter(
            [
                [verdict(True), verdict(False)],
                [verdict(False), verdict(True)],
                [verdict(True), verdict(True)],
            ]
        )
        attempts, winner = candidates(b, b, "first", lambda _: next(results), 3)
        self.assertEqual(winner, 2)
        self.assertEqual(len(attempts), 3)
        self.assertEqual(len(set(r["bow"]["stroke"]["load"] for r in attempts)), 3)
        results = iter(
            [[verdict(False), verdict(True)], [verdict(True, False), verdict(True)]]
        )
        self.assertEqual(candidates(b, b, "initial", lambda _: next(results), 2)[1], 0)

    def test_schedule_changes_preserve_usable_travel(self):
        b = self.roots[12]
        trial, reason = proposal(b, {}, [("timing", [0, 0, 0, 0, 0, -60])], [])
        self.assertIn("release", reason)
        self.assertLess(trial.cutoff, b.cutoff)
        self.assertAlmostEqual(
            trial.stroke.speed * length(trial), b.stroke.speed * length(b)
        )

    def test_profile_fallback_and_tamper_rejection(self):
        b = self.roots[0]
        item = dict(
            hz=self.notes[0].hz,
            reference=asdict(b),
            incoming=context(0, None),
            bow=asdict(b),
            passed=3,
        )
        profile = dict(format=FORMAT, gate=GATES, entries=[item])
        self.assertEqual(retrieve(profile, self.notes, self.bank, 0.179), self.roots)
        item["bow"]["direction"] *= -1
        with self.assertRaises(ValueError):
            retrieve(profile, self.notes, self.bank, 0.179)
        with self.assertRaises(ValueError):
            retrieve(dict(profile, gate={}), self.notes, self.bank, 0.179)

    def test_no_development_seed_in_evaluation(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "profile.json"
            p.write_text(json.dumps(dict(development=[123])))
            for seed in (123, self.source["pickup"]["rack_seed"]):
                with self.assertRaisesRegex(ValueError, "unseen"):
                    run(
                        seed,
                        lesson=Path("evidence/recital.json"),
                        out=Path(temp),
                        mode="adapt",
                        profile=p,
                    )

    def test_reload_preserves_grip_controller_and_nearby_strokes(self):
        from monobow.rehearsal import consolidate

        bank = SkillBank()
        self.assertFalse(bank.balanced)
        action = self.roots[28]
        other = replace(action, stroke=replace(action.stroke, load=0.1632))
        note = self.notes[28]
        good = [r["audio"] for r in self.source["rows"] if r["run"]][28]
        hi, lo = -0.12972, -0.13330
        self.assertEqual(context(hi, None), context(lo, None))
        stroke = dict(
            x=hi,
            audio=good,
            bow=asdict(action),
            grip=True,
            peak_N=0.18,
            passed=True,
            rule="ensemble",
        )
        consolidate(bank, [note], [[stroke]], [stroke], balanced=True)
        bank.observe(note, lo, None, other, good, True, "pressure", certified=True)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "skills.json"
            bank.save(path)
            book = SkillBank(json.loads(path.read_text()))
        self.assertTrue(book.balanced)
        self.assertEqual(book.rank(note, hi, None, 0.179)[0], action)
        self.assertEqual(book.rank(note, lo, None, 0.179)[0], other)

    def test_rehearsal_uses_only_signed_pitch_events(self):
        b = self.roots[0]
        row = dict(
            audio=dict(p95=19),
            events=[dict(kind="level"), dict(kind="pitch", cents=-18)],
        )
        choices = list(retune(b, row, 0.01, 370))
        self.assertEqual(len(choices), 2)
        self.assertTrue(all(c.stop > b.stop for c, _ in choices))
        self.assertFalse(list(retune(b, dict(row, events=[]), 0.01, 370)))


class ReportIntegrity(unittest.TestCase):
    def test_unplayed_tail_is_not_a_recovery(self):
        from tools.adaptation_report import compare

        a = {"played": 4, "failed": {"1": "tone", "3": "pitch", "4": "tone"}}
        b = {"played": 2, "failed": {"2": "grip"}}
        self.assertEqual(compare(a, b), dict(recovered=[1], regressed=[2]))

    def test_report_rejects_out_of_bounds_and_changed_actions(self):
        from tools.adaptation_report import verify_plan
        from tools.field_report import NOTES

        bank = SkillBank.learn(result("recital"))
        root = bank.plan(NOTES, 0.179)
        data = dict(mode="uncalibrated", rows=[dict(x_end=0.2, bow=asdict(root[0]))])
        with self.assertRaisesRegex(ValueError, "travel"):
            verify_plan(data, root, [], bank)
        data["rows"][0]["x_end"] = 0
        data["rows"][0]["bow"]["stroke"]["load"] = 0.151
        with self.assertRaisesRegex(ValueError, "unexpected motion"):
            verify_plan(data, root, [], bank)

    def test_report_rejects_different_recording(self):
        from tools.adaptation_report import verified_wav

        with self.assertRaisesRegex(ValueError, "Recording mismatch"):
            verified_wav(Path("docs/media/recital.wav"), "wrong")

    def test_independent_replay_rejects_probe_or_substituted_pcm(self):
        from tools.reload_audit import verify

        bank = SkillBank()
        bank.data["controller"] = "balanced"
        source = dict(mode="refine", world={}, pickup={}, pcm="a")
        replay = dict(source, mode="retained", probes=[])
        with self.assertRaisesRegex(ValueError, "practice"):
            verify(source, replay, bank)
        replay.pop("probes")
        replay["pcm"] = "b"
        with self.assertRaisesRegex(ValueError, "differs at pcm"):
            verify(source, replay, bank)
