"""Check the frozen split separately from two post-hoc controller experiments."""

import hashlib
import json
import unittest
from dataclasses import asdict
from pathlib import Path

from monobow.adapt import retrieve
from monobow.conditions import World
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.resonance import DECIDE_MS, GRIP_RESERVE_MM, load_rules
from monobow.selective import select
from tools.adaptation_report import compare, motion
from tools.field_report import NOTES, STEPS
from tools.resonance_report import FORMAT, MODES, followup_stats, totals
from tools.selection_report import differences, stats

BASE = Path(__file__).resolve().parents[1] / "evidence"


class ResonanceEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((BASE / "resonance.json").read_bytes())
        cls.cases = cls.data["cases"]

    def test_held_out_same_posture_and_no_extra_practice(self):
        d = self.data
        self.assertEqual(d["format"], FORMAT)
        self.assertEqual(d["gate"], GATES)
        self.assertEqual((d["first"], d["scheduled"]), (56000, 6))
        controller = (BASE / "resonance-policy.json").read_bytes()
        self.assertEqual(d["tone_sha256"], hashlib.sha256(controller).hexdigest())
        self.assertEqual(d["controller"], json.loads(controller))
        source = json.loads((BASE / "recital.json").read_bytes())
        bank = SkillBank.learn(source)
        shared = retrieve(
            json.loads((BASE / "adaptation-profile.json").read_bytes()),
            NOTES,
            bank,
            0.179,
        )
        selector = json.loads((BASE / "selection-policy.json").read_bytes())
        for seed, c in zip(range(56000, 56006), self.cases, strict=True):
            self.assertNotIn(seed, d["controller"]["development"])
            self.assertEqual(
                c["world"], json.loads(json.dumps(asdict(World.draw(seed))))
            )
            self.assertEqual(len(c["probes"]), 4)
            self.assertEqual(c["pickup"]["attempts"], 1)
            actions, _, decisions = select(
                selector, shared, NOTES, c["probes"], bank.data["stations"]
            )
            self.assertEqual(c["decisions"], decisions)
            for mode in (*MODES[:2], "guard"):
                t = c[mode]
                self.assertNotIn("tries", t)
                self.assertEqual(t["motions"], [motion(asdict(a)) for a in actions])
                self.assertEqual(t["played"], len(NOTES))

    def test_isolated_controls_cover_every_trigger_and_preserve_mistakes(self):
        rules = load_rules(self.data["controller"])
        for c in self.cases:
            self.assertEqual(c["change"], compare(c["selective"], c["resonant"]))
            self.assertEqual(
                c["practice_change"], differences(c[MODES[2]], c[MODES[3]])
            )
            self.assertEqual(c["guard_change"], compare(c["resonant"], c["guard"]))
            self.assertEqual(c["modified"], [int(i) for i in c["effects"]])
            for mode, key in (("resonant", "effects"), ("guard", "guard_effects")):
                t = c[mode]
                events = [e for e in t["commands"] if e["kind"] == "tone"]
                self.assertEqual([str(e["note"]) for e in events], list(c[key]))
                for e in events:
                    i = e["note"] - 1
                    self.assertEqual(e["ms"], DECIDE_MS)
                    self.assertGreaterEqual(NOTES[i].duration, 1)
                    angle = c["probes"][t["motions"][i][4]]["angle"]
                    self.assertLess(e["fundamental"], rules[angle]["threshold"])
                    result = c[key][str(i + 1)]
                    self.assertNotIn("error", result)
                    self.assertLess(result["travel_difference_mm"], 1e-6)
                    self.assertEqual(len(result["prefix_sha256"]), 64)
                    a, b = result["before"], result["after"]
                    self.assertEqual(a["curve"][:7], b["curve"][:7])
                    self.assertEqual(b["outcome"], t["failed"].get(str(i + 1), "ok"))
                    self.assertEqual([b["stable"], b["windows"]], t["signals"][i][:2])
                for veto in (e for e in t["commands"] if e["kind"] == "veto"):
                    self.assertEqual(mode, "guard")
                    self.assertGreaterEqual(veto["slip_mm"], 2 - GRIP_RESERVE_MM)
                    self.assertNotIn(str(veto["note"]), c[key])
        self.assertEqual(self.data["comparisons"], totals(self.cases))
        self.assertEqual(
            self.data["comparisons"]["isolated"],
            dict(recovered=13, regressed=1, preserved=4, persistent=22),
        )
        self.assertEqual(
            [self.data["totals"][m]["accepted"] for m in MODES[:2]], [504, 510]
        )

    def test_post_hoc_never_replaces_rejections(self):
        for m in MODES:
            self.assertEqual(stats(self.cases, m), self.data["totals"][m])
        self.assertEqual(followup_stats(self.cases), self.data["followup"])
        self.assertEqual(
            [c["world"]["seed"] for c in self.cases if "supplement" in c],
            [56003, 56005],
        )
        self.assertEqual(len(self.cases[3]["supplement"]["tries"]), 54)
        self.assertFalse(self.cases[3]["supplement"]["passed"])
        self.assertTrue(self.cases[5]["supplement"]["passed"])
        self.assertLess(
            self.cases[5]["supplement"]["phase_notes"]["30"]["p95"],
            GATES["pitch_p95_max"],
        )
        for c in self.cases:
            for key in (*MODES, "guard", "supplement", "release"):
                if key not in c:
                    continue
                t = c[key]
                if "tries" in t:
                    self.assertEqual(t["tries"], list(map(len, t["responses"])))
                    self.assertTrue(all(0 < q <= 32 for q in t["tries"]))
                    self.assertEqual(bool(t["memory"]), t["passed"])
                    if t["passed"]:
                        self.assertTrue(all(r[-1] == "ok" for r in t["responses"]))
                if not t["completed"]:
                    self.assertTrue(t["error"])
                    self.assertFalse(t["passed"])
                    self.assertIsNone(t["pcm"])
                    continue
                self.assertEqual(t["joints"]["steps"], STEPS + c["pickup"]["steps"])
                self.assertEqual(t["joints"]["hinges"], 44)
                self.assertGreater(t["joints"]["min_limit_margin_deg"], 0)
                self.assertEqual(len(t["signals"]), len(NOTES))
                if t["passed"]:
                    self.assertEqual(t["accepted"], 94)
                    self.assertEqual(t["unloaded"], 0)
                    self.assertLess(t["peak_slip_mm"], 2)
                    for p in t.get("phase_notes", {}).values():
                        self.assertTrue(p["vibrato"])
                        self.assertLessEqual(p["p95"], GATES["pitch_p95_max"])

    def test_followup_restores_the_grip_and_preserves_vibrato(self):
        self.assertEqual(self.data["followup"]["guard"]["accepted"], 513)
        self.assertEqual(self.data["followup"]["guard"]["events"]["veto"], 6)
        for j in (1, 3):
            c = self.cases[j]
            self.assertEqual(c["resonant"]["signals"][87][8], 1)
            self.assertEqual(c["guard"]["signals"][87][8], 0)
        t = self.cases[3]["release"]
        self.assertEqual(t["release_actions"]["53"], [5.55, -0.035])
        self.assertEqual(t["strategies"][52], "prepare grip at release")
        self.assertEqual(t["strategies"][53], "cross after pregrip")
        self.assertEqual(t["tries"][52:54], [10, 2])
        self.assertEqual(t["first_unload"][53][0], 10)
        self.assertTrue(t["phase_notes"]["62"]["vibrato"])
        self.assertTrue(
            any(
                e.get("phase") and e["note"] == 62 and e["ms"] == 200
                for e in t["commands"]
            )
        )
        r = self.data["followup"]["release"]
        self.assertEqual(
            (r["accepted"], r["passed"], r["attempts"], r["max_trials"]),
            (564, 6, 658, 11),
        )
        self.assertEqual(self.data["totals"]["resonant-refine"]["passed"], 4)
