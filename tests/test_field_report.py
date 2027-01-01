"""Validate paired denominators, recovery accounting and two-note rollback."""

import unittest
from dataclasses import asdict, replace
from unittest.mock import Mock, patch

from monobow.explore import Station
from monobow.memory import SkillBank
from monobow.rehearsal import consolidate, pregrip, repairs
from monobow.solo import read_score
from monobow.transfer import Apprentice, gesture
from tests.test_freebow import result
from tools.field_report import digest, outcome


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.d = result("recital")
        self.notes = read_score(self.d["score"])
        self.rows = [r for r in self.d["rows"] if r["run"]]

    def test_ordinary_learner_consumes_bank(self):
        b = SkillBank.learn(self.d)
        p = Apprentice([Station(**s) for s in self.d["stations"]], 17, 1, b)
        sent = []

        def try_one(action, label):
            sent.append(action)
            return next(r["audio"] for r in self.d["rows"] if r.get("selected")), True

        self.assertEqual(p.select(self.notes[0], try_one, 1), 0)
        self.assertEqual(sent, [gesture(self.rows[0]["bow"])])
        p = Apprentice([Station(**s) for s in self.d["stations"]], 17, 1, SkillBank())
        self.assertEqual(p.select(self.notes[0], try_one, 1), 0)
        self.assertEqual(len(sent), 2)

    def test_recent_verified_pair_wins_over_acceptable_isolated_note(self):
        bank = SkillBank()
        n = self.notes[0]
        a = self.rows[0]["audio"]
        old = gesture(self.rows[0]["bow"])
        new = replace(old, balance=-0.045)
        bank.observe(n, 0, None, old, a, True, "first", certified=True)
        row = dict(
            x=0,
            bow=asdict(new),
            rule="before crossing",
            passed=True,
            grip=True,
            peak_N=0.18,
            audio=a,
        )
        consolidate(bank, [n], [[row]], [row])
        self.assertEqual(bank.rank(n, 0, None, 0.179), [new, old])
        self.assertEqual(sum(e["wins"] for e in bank.data["entries"]), 2)

    def test_late_unloading_requires_steady_grip(self):
        b = replace(gesture(self.rows[0]["bow"]), squeeze=4.8, balance=0.0)
        r = dict(
            audio=self.rows[0]["audio"],
            unloaded=1,
            first_unload_step=1841,
            slip_mm=1.95,
            peak_N=0.17,
        )
        corrected, reason = next(repairs(b, r, None))
        self.assertEqual(reason, "sustain grip")
        self.assertGreater(corrected.squeeze, b.squeeze)
        self.assertEqual(b.stroke, corrected.stroke)
        self.assertNotEqual(
            next(repairs(b, dict(r, first_unload_step=1), None))[1], reason
        )

    def test_pregrip_cannot_replace_only_one_note(self):
        lead = gesture(self.rows[52]["bow"])
        tail = gesture(self.rows[53]["bow"])
        earlier = [dict(bow=asdict(lead))]
        current = [dict(passed=False)]
        rig = Mock(x=0.01, travel_limit=0.179)
        mid = rig.fork.return_value
        mid.x = 0.15
        mid.travel_limit = 0.179

        def trial(passed):
            return dict(passed=passed), None, None

        with (
            patch("monobow.rehearsal.verify_contacts"),
            patch("monobow.rehearsal.measure", side_effect=[trial(True), trial(False)]),
        ):
            self.assertIsNone(
                pregrip(rig, lead, tail, self.notes[52:54], None, earlier, current, 2)
            )
        self.assertEqual(len(earlier), 2)
        self.assertEqual(len(current), 2)
        self.assertEqual(earlier[-1]["bow"], asdict(lead))
        with (
            patch("monobow.rehearsal.verify_contacts"),
            patch("monobow.rehearsal.measure", side_effect=[trial(True), trial(True)]),
        ):
            pair = pregrip(
                rig, lead, tail, self.notes[52:54], None, earlier, current, 3
            )
        self.assertEqual(earlier[-1]["bow"], asdict(pair[2]))
        self.assertEqual(current[-1]["bow"], asdict(pair[3]))
        self.assertIs(pair[0], mid)
        self.assertIs(pair[1], mid.fork.return_value)

    def test_report_rejects_invalid_inputs(self):
        row = dict(
            audio=self.rows[0]["audio"],
            grip=True,
            peak_N=0.15,
            slip_mm=1.1,
            unloaded=0,
            load_N=0.3,
            passed=True,
        )
        self.assertEqual(outcome(row), "ok")
        for key, value in [
            ("unloaded", 1),
            ("load_N", 0),
            ("peak_N", 1.001),
            ("slip_mm", 2.0),
        ]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "verdict"):
                outcome({**row, key: value})
        with self.assertRaisesRegex(ValueError, "certificate"):
            digest(dict(rows=[row], passed=True))
        report = digest(dict(rows=[row], passed=False, error="stopped"))
        self.assertFalse(report["completed"])
        self.assertFalse(report["passed"])
        row["events"] = [dict(ms=0, kind="pitch")]
        with self.assertRaisesRegex(ValueError, "causal"):
            digest(dict(rows=[row], passed=False, error="stopped"))
