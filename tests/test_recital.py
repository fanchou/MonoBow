"""Random pickup, tactile recovery and a complete score without transferred strokes."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, replace
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from monobow.acquire import SPAN, random_rack
from monobow.explore import Station
from monobow.listener import GATES
from monobow.ode import audit, score
from monobow.seek import Skill, seeking_factory
from monobow.solo import read_score
from monobow.steady import recover
from monobow.transfer import Apprentice, gesture, main
from tests.test_freebow import ROOT, result
from tools.pad_audit import joint_audit


class RandomPickupTests(unittest.TestCase):
    def test_cli_replays_drawn_layout_including_seed_zero(self):
        profile = ROOT / "evidence/acquisition.json"
        rig = SimpleNamespace(skill=Skill(**result("acquisition")["skill"]))
        with TemporaryDirectory() as tmp:
            base = [
                "transfer",
                "--out",
                tmp + "/take",
                "--pickup",
                str(profile),
                "--random-rack",
            ]
            for suffix in ([], ["0"]):
                with (
                    self.subTest(suffix=suffix),
                    patch("sys.argv", base + suffix),
                    patch("secrets.randbits", return_value=0) as draw,
                    patch("monobow.orient.rehearse", return_value=(rig, [])) as scan,
                    patch("monobow.seek.seeking_factory") as factory,
                    patch(
                        "monobow.transfer.study",
                        return_value=({"passed": True, "grip_safety": {}}, None),
                    ),
                    patch("monobow.transfer.export"),
                    redirect_stdout(io.StringIO()) as log,
                ):
                    main()
                    self.assertEqual(draw.call_count, int(not suffix))
                    self.assertIn("Rack seed 0", log.getvalue())
                    self.assertEqual(factory.call_args.args[0]["rack_seed"], 0)
                    offset, yaw = random_rack(0)
                    np.testing.assert_array_equal(scan.call_args.args[0], offset)
                    self.assertEqual(scan.call_args.args[2], yaw)
                    np.testing.assert_array_equal(factory.call_args.args[1], offset)
                    self.assertEqual(factory.call_args.kwargs["rack_yaw"], yaw)

    def test_cli_rejects_conflicting_layouts_and_invalid_seeds(self):
        for args in (
            [],
            ["--pickup", "--rack-yaw-deg", "0"],
            ["--pickup", "--rack-offset-mm", "0", "0", "0"],
            ["-1", "--pickup"],
            [str(2**32), "--pickup"],
        ):
            with (
                self.subTest(args=args),
                patch(
                    "sys.argv", ["transfer", "--out", "take", "--random-rack", *args]
                ),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as error,
            ):
                main()
            self.assertEqual(error.exception.code, 2)

    def test_unseen_layouts(self):
        cases = result("random-racks")["tests"]
        self.assertEqual(len(cases), 12)
        self.assertEqual(len(set(r["rack_seed"] for r in cases)), len(cases))
        for case in cases:
            xy, yaw = random_rack(case["rack_seed"])
            np.testing.assert_array_equal(xy, case["offset"])
            self.assertTrue((np.abs(xy) <= SPAN).all())
            self.assertAlmostEqual(np.rad2deg(yaw), case["degrees"])
            self.assertLessEqual(abs(case["degrees"]), 35)
            self.assertTrue(case["passed"])
            self.assertEqual(case["failed_trials"], [])
            self.assertLess(case["center_error_mm"], 0.01)
            self.assertLess(case["heading_error_deg"], 0.01)
            self.assertGreater(case["minimum_N"], 0)
            self.assertLess(case["drift_mm"], 2)
            self.assertLess(case["peak_N"], 12)

    def test_signed_flexion_and_limits(self):
        profile = result("acquisition")
        offset, yaw = random_rack(20270101)
        rig = seeking_factory(profile, offset, rack_yaw=yaw)()
        q = np.repeat(rig.d.qpos[None], 3, axis=0)
        self.assertEqual(joint_audit(rig, q)["hinges"], 44)
        # Negative curl is permitted by the thumb's hinge range but
        # would extend the finger in the wrong anatomical direction.
        q[1, rig.angles[-1]] = -0.1
        with self.assertRaisesRegex(ValueError, "Reversed left thumb"):
            joint_audit(rig, q)
        q[1] = q[0]
        q[1, rig.arm_q[3]] = -0.1
        with self.assertRaisesRegex(ValueError, "bow_elbow"):
            joint_audit(rig, q)
        for setting in ({"roll_scale": 1.21}, {"brace_rise_ms": 1}):
            g = gesture(next(r["bow"] for r in result("orient")["rows"] if r["run"]))
            with self.assertRaisesRegex(ValueError, "grip transient"):
                rig.play(replace(next(recover(g, None)), **setting))

    def test_tactile_retry_uses_time_of_failure(self):
        d = result("orient")
        note = read_score(d["score"])[0]
        audio = next(r["audio"] for r in d["rows"] if r.get("selected"))
        for lost, rise, roll in [(2.5, 2, 1.0), (32.5, 12, 1.12)]:
            p = Apprentice([Station(**s) for s in d["stations"]], 17, 1, [])
            p.require_pads = p.learned_pickup = True
            attempts = []

            def hear(b, label, attempts=attempts, lost=lost):
                attempts.append(b)
                return audio, len(attempts) == 3, lost if len(attempts) < 3 else None

            self.assertEqual(p.select(note, hear, 3), 2)
            best = attempts[-1]
            self.assertEqual(best.brace_rise_ms, rise)
            self.assertEqual(best.roll_scale, roll)
            self.assertEqual(best.brace, attempts[1].brace)
            self.assertEqual(best, gesture(asdict(best)))


class RecitalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lesson = result("recital")
        cls.final = [r for r in cls.lesson["rows"] if r["run"]]

    def test_cold_score_and_frozen_audio(self):
        d = self.lesson
        self.assertTrue(d["passed"])
        self.assertEqual(d["transfer_size"], 0)
        self.assertEqual(d["gate"], GATES)
        self.assertEqual(d["limit"], 32)
        self.assertEqual(d["score"]["bars"], score()[0]["bars"])
        self.assertEqual(d["pickup"]["skill"], result("acquisition")["skill"])
        offset, yaw = random_rack(d["pickup"]["rack_seed"])
        np.testing.assert_array_equal(d["pickup"]["scene_offset"], offset)
        self.assertEqual(d["pickup"]["rack_yaw"], yaw)
        notes = read_score(d["score"])
        self.assertEqual([r["index"] for r in self.final], list(range(94)))
        self.assertEqual({r["hand"]["wire"] for r in self.final}, set("GDAE"))
        audio = audit(ROOT / "docs/media/recital.wav", notes)
        self.assertEqual([r["audio"] for r in self.final], audio)
        self.assertTrue(all(a["passed"] for a in audio))
        self.assertTrue(
            all(a["vibrato"] for n, a in zip(notes, audio, strict=True) if n.beats == 2)
        )
        selected = [r for r in d["rows"] if r.get("selected")]
        self.assertEqual(
            [gesture(r["bow"]) for r in selected],
            [gesture(r["bow"]) for r in self.final],
        )
        self.assertTrue(
            all(
                r["grip_ok"]
                and r["audio"]["passed"]
                and not r["unloaded_steps"]
                and r["review_peak_N"] <= 1
                and r["peak_slip_mm"] < 2
                for r in selected
            )
        )

    def test_decisions_from_heard_and_tactile_feedback(self):
        # Replay observations, not the next motor target. Every proposal
        # must be reproducible from the score and preceding observations.
        d = self.lesson
        p = Apprentice(
            [Station(**s) for s in d["stations"]], d["seed"], d["expression"], []
        )
        p.require_pads = p.learned_pickup = p.arm_shift = True
        for index, note in enumerate(read_score(d["score"])):
            trials = [r for r in d["rows"] if not r["run"] and r["index"] == index]
            remaining = iter(trials)

            def hear(b, label, remaining=remaining):
                r = next(remaining)
                self.assertEqual(gesture(r["bow"]), b)
                self.assertEqual(r["rule"], label)
                ok = r["grip_ok"] and r["review_peak_N"] <= 1
                lost = r["first_unload_step"]
                return (
                    r["audio"],
                    ok,
                    lost * 1000 / d["physics_hz"] if lost else None,
                    r["peak_slip_mm"] / 1000,
                )

            with self.subTest(note=index + 1):
                selected = p.select(note, hear, d["limit"])
                self.assertIsNotNone(selected)
                self.assertTrue(trials[selected]["selected"])
                self.assertIsNone(next(remaining, None))
                p.prior_slip = trials[selected]["peak_slip_mm"] / 1000

    def test_full_rate_checks_and_visible_mesh(self):
        d = self.lesson
        pad = result("recital-pads")
        self.assertEqual(pad["matched_pcm"], 96 * 24000)
        self.assertEqual(pad["steps"], 96 * 4000)
        self.assertEqual(pad["unloaded_steps"], 0)
        self.assertGreater(min(pad["min_digit_N"]), 0)
        self.assertLess(d["pad_safety"]["max_drift_m"], 0.002)
        self.assertLessEqual(d["arm_safety"]["peak_bow_N"], 1)
        q = pad["mechanics"]
        self.assertEqual(q["steps"], d["pickup"]["steps"] + pad["steps"])
        self.assertEqual(len(q["range_deg"]), 44)
        self.assertGreaterEqual(q["min_limit_margin_deg"], 0)
        for joint in ("bow_elbow", "neck_elbow"):
            self.assertGreater(q["range_deg"][joint][0], 0)
        self.assertEqual(q["peak_overlap_m"], d["safety"]["peak_overlap_m"])
        self.assertLess(max(q["peak_overlap_m"].values()), 0.00006)
        mesh = result("recital-geometry")
        self.assertEqual(mesh["intersections"], {})
        self.assertEqual(mesh["frames"], d["frames"])
        failed_audio = sum(not r["audio"]["passed"] for r in d["rows"])
        self.assertGreater(failed_audio, 0)
        for event in ("contacts", "recoils", "rebounds", "resets"):
            self.assertEqual(mesh["feedback"][event], failed_audio)
        self.assertLess(mesh["ranges"]["graspConnectionMm"]["max"], 0.25)
        self.assertLess(mesh["ranges"]["palmAngleDeg"]["max"], 20)
        self.assertFalse(any(k.startswith("floor-") for k in mesh["ranges"]))
        self.assertEqual(mesh["pickupFrames"], round(d["pickup"]["steps"] * 60 / 4000))
        self.assertEqual(mesh["final"], sum(r["frames"] for r in self.final))
