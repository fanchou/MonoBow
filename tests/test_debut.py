"""The audition has no knowledge of the rack, score position or outcome."""

import copy
import hashlib
import json
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory

from monobow.adapt import retrieve
from monobow.conditions import World
from monobow.debut import propose, signature
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.selective import select
from monobow.steady import ReleaseStroke
from tools.adaptation_report import combined, compare, motion
from tools.debut_fit import development, fit, simulate
from tools.debut_report import FORMAT, MODES, collect, policies
from tools.field_audit import run
from tools.field_report import NOTES, STEPS

BASE = Path(__file__).resolve().parents[1] / "evidence"


def read(name):
    return json.loads((BASE / (name + ".json")).read_bytes())


class Training(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = read("debut-training")
        cls.policy = read("debut-policy")
        cls.revised = read("debut-revised")
        cls.plan = next(iter(development()[2].values()))

    def test_acoustic_prediction_is_reproducible(self):
        row = self.history["search"]["attacks"][0]
        self.assertEqual(simulate(row["gesture"]), row)
        self.assertEqual(self.history["search"], read("debut-search"))

    def test_only_verified_attacks_reach_the_instrument(self):
        self.assertEqual(self.policy, fit((BASE / "debut-training.json").read_bytes()))
        self.assertTrue(self.policy["attacks"])
        self.assertLess(
            len(self.policy["attacks"]), len(self.history["search"]["attacks"])
        )
        for rule in self.policy["attacks"]:
            self.assertGreaterEqual(rule["worlds"], 3)
            self.assertGreaterEqual(rule["recovered_worlds"], 2)
            self.assertEqual(rule["regressed"], 0)
            self.assertGreater(rule["hits"], rule["original"])
        self.assertTrue(
            any(t["error"] and t["unloaded"] for t in self.history["cases"])
        )

    def test_corrupt_pilot_or_motor_command_rejected(self):
        history = copy.deepcopy(self.history)
        history["cases"].pop()
        with self.assertRaises(ValueError):
            fit(json.dumps(history).encode())
        for key, value in (
            ("offset_mm", 9),
            ("pressure_N", 0.3),
            ("pressure_N", float("nan")),
        ):
            p = copy.deepcopy(self.policy)
            p["attacks"][0][key] = value
            with self.assertRaises(ValueError):
                propose(p, NOTES, self.plan)
        p = copy.deepcopy(self.revised)
        p["rolls"][0]["scale"] = 1.21
        with self.assertRaises(ValueError):
            propose(p, NOTES, self.plan)
        with self.assertRaises(ValueError):
            propose(self.policy, NOTES[:-1], self.plan)

    def test_same_gesture_reused_without_score_index(self):
        rule = self.policy["attacks"][0]
        n, b = next(
            (n, b)
            for n, b in zip(NOTES, self.plan, strict=True)
            if list(signature(n, b)) == rule["gesture"]
        )
        moved = replace(b, stop=b.stop + 0.00001)
        plan, log = propose(self.policy, [n, n], [moved, b])
        self.assertEqual(log["1"], log["2"])
        self.assertEqual(plan[0].stop, moved.stop)
        self.assertEqual(plan[1].stroke.load, rule["pressure_N"])
        other = replace(b, stroke=replace(b.stroke, speed=b.stroke.speed + 0.001))
        self.assertEqual(propose(self.policy, [n], [other]), ([other], {}))

    def test_no_rehearsal_or_cross_partition_fallback(self):
        settings = dict(
            lesson=BASE / "recital.json",
            out=Path(self.enterContext(TemporaryDirectory())),
            profile=BASE / "adaptation-profile.json",
            policy=BASE / "selection-policy.json",
            tone=BASE / "resonance-policy.json",
        )
        for seed, mode, name in [
            (56000, "debut", "policy"),
            (57001, "debut", "revised"),
            (58000, "debut-train", "search"),
            (58000, "debut", "search"),
        ]:
            with self.assertRaisesRegex(ValueError, "partition"):
                run(seed, mode=mode, debut=BASE / f"debut-{name}.json", **settings)
        with self.assertRaisesRegex(ValueError, "without control forks"):
            run(
                58000,
                mode="debut",
                debut=BASE / "debut-revised.json",
                contrast=True,
                **settings,
            )
        with self.assertRaisesRegex(ValueError, "already seen"):
            collect(BASE, 57000, 1, revised=True)

    def test_revision_always_keeps_the_original_contact_line(self):
        self.assertTrue(self.revised["attacks"])
        for r in self.revised["attacks"]:
            self.assertEqual(r["offset_mm"], 0)
            self.assertGreaterEqual(r["support"], 2)
            self.assertGreaterEqual(r["misses"], 3)
            self.assertLessEqual(abs(r["pressure_N"] - r["gesture"][6]), 0.035)
        actions, changes = propose(self.revised, NOTES, self.plan)
        self.assertTrue(any("release" in row for row in changes.values()))
        self.assertTrue(any("roll_scale" in row for row in changes.values()))
        for i, (b, a) in enumerate(zip(self.plan, actions, strict=True)):
            self.assertEqual(replace(b.stroke, load=a.stroke.load), a.stroke)
            if isinstance(a, ReleaseStroke):
                self.assertEqual(a.release_force, self.plan[i + 1].squeeze)
                self.assertNotEqual(a.angle, self.plan[i + 1].angle)


class Audition(unittest.TestCase):
    def check_split(self, revised):
        files, hashed = policies(revised)
        policy = files["debut"]
        data = read("debut-confirm" if revised else "debut")
        first = 58000 if revised else 57000
        self.assertEqual(data["format"], FORMAT)
        self.assertEqual(data["gate"], GATES)
        self.assertEqual((data["first"], data["scheduled"]), (first, 6))
        for k, v in hashed.items():
            self.assertEqual(data[k], v)
        if revised:
            self.assertEqual(
                hashlib.sha256((BASE / "debut.json").read_bytes()).hexdigest(),
                policy["comparison_sha256"],
            )
        bank = SkillBank.learn(read("recital"))
        shared = retrieve(files["profile"], NOTES, bank, 0.179)
        for seed, c in zip(range(first, first + 6), data["cases"], strict=True):
            self.assertNotIn(seed, policy["development"])
            self.assertEqual(
                c["world"], json.loads(json.dumps(asdict(World.draw(seed))))
            )
            self.assertEqual(len(c["probes"]), 4)
            base, _, decisions = select(
                files["policy"], shared, NOTES, c["probes"], bank.data["stations"]
            )
            self.assertEqual(decisions, c["decisions"])
            experiment, log = propose(policy, NOTES, base)
            self.assertEqual(log, c["changes"])
            self.assertEqual(c["change"], compare(c["control"], c["debut"]))
            for k, actions in zip(MODES, (base, experiment), strict=True):
                t = c[k]
                self.assertNotIn("tries", t)
                if not t["completed"]:
                    self.assertTrue(t["rejected_prefix_verified"])
                    self.assertTrue(t["error"].startswith("Collision "))
                    self.assertEqual(t["played"], 2)
                    self.assertFalse(t["passed"])
                    self.assertEqual(t["accepted"] + len(t["failed"]), t["played"])
                    self.assertEqual(
                        t["motions"],
                        [motion(asdict(b)) for b in actions[: t["played"]]],
                    )
                    self.assertIsNone(t["pcm"])
                    self.assertNotIn("joints", t)
                    continue
                self.assertEqual(t["played"], len(NOTES))
                self.assertEqual(t["accepted"] + len(t["failed"]), len(NOTES))
                self.assertEqual(t["passed"], not (t["error"] or t["failed"]))
                self.assertEqual(t["motions"], [motion(asdict(b)) for b in actions])
                self.assertEqual(t["joints"]["steps"], STEPS + c["pickup"]["steps"])
                self.assertEqual(t["joints"]["hinges"], 44)
                self.assertGreater(t["joints"]["min_limit_margin_deg"], 0)
                for i, (a, b) in enumerate(zip(base, actions, strict=True)):
                    self.assertEqual(
                        (a.direction, a.duration, a.stroke.speed, a.stop),
                        (b.direction, b.duration, b.stroke.speed, b.stop),
                    )
                    s = t["signals"][i]
                    if s[8] or s[6] > 1 or s[7] >= 2:
                        self.assertEqual(t["failed"][str(i + 1)], "grip")
        self.assertEqual(data["totals"], {m: combined(data["cases"], m) for m in MODES})

    def test_original_split(self):
        self.check_split(False)

    def test_independent_confirmation(self):
        self.check_split(True)
