"""Verify two unsupported wrists, actual bow pickup and the complete replay."""

import unittest
from collections import Counter

import mujoco as mj
import numpy as np
from scipy.io import wavfile

from monobow.arms import NATIVE
from monobow.grip import START
from monobow.melody import pcm
from monobow.ode import audit
from monobow.pickup import PickupBow
from monobow.solo import read_score
from monobow.transfer import gesture
from tests.test_freebow import ROOT, result
from tools.dashboard_film import shots
from tools.free_audit import pickup_audit


class PickupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lesson = result("pickup")
        cls.rig = PickupBow()
        cls.wav = ROOT / "docs/media/pickup.wav"

    def test_only_rotary_drives(self):
        r = self.rig
        m = r.m
        self.assertEqual((m.nq, m.nv, m.nu, m.neq), (60, 59, 44, 0))
        self.assertEqual(m.body_parentid[r.palm_id], m.body("neck_wrist").id)
        self.assertEqual(m.body_parentid[r.bid], 0)
        self.assertEqual(m.jnt_type[0], mj.mjtJoint.mjJNT_FREE)
        self.assertTrue(m.actuator_forcelimited.all())
        self.assertTrue(
            (m.jnt_type[m.actuator_trnid[:, 0]] == mj.mjtJoint.mjJNT_HINGE).all()
        )
        self.assertEqual(
            {
                m.joint(int(i)).name
                for i in np.flatnonzero(m.jnt_type == mj.mjtJoint.mjJNT_SLIDE)
            },
            {f"bend{i}" for i in range(4)}
            | {
                f"{digit}_skin"
                for digit in ("index", "middle", "ring", "little", "thumb")
            },
        )
        self.assertFalse(r.d.qfrc_applied[:6].any())
        self.assertFalse(r.d.qfrc_applied[10:].any())
        self.assertFalse(r.d.xfrc_applied.any())
        self.assertNotIn("stand", {kind for kind, _, _ in r.pairs.values()})
        for joint in ("neck_elbow", "neck_wrist_flex", "bow_elbow", "right_thumb_1"):
            j = m.joint(joint)
            bad = r.d.qpos.copy()
            bad[j.qposadr[0]] = j.range[0] - 0.001
            with self.assertRaisesRegex(RuntimeError, joint):
                r.check_limits(bad)

    def test_pickup_requires_a_supported_start_and_all_fingers(self):
        class Open(PickupBow):
            def set_grip(self, load):
                self.d.ctrl[self.grip_control] = self.opening

        with self.assertRaisesRegex(RuntimeError, "Do not lift"):
            Open()
        p = self.rig.preparation()
        expected = self.lesson["pickup"]
        self.assertEqual(p["steps"], 6400)
        self.assertLess(0, p["contact_step"])
        self.assertLess(p["contact_step"], p["last_support_step"])
        self.assertGreater(max(p["rest_N"]), 0)
        self.assertGreater(p["air_min_N"], 0)
        self.assertLess(p["air_max_m"], 0.002)
        self.assertLess(p["peak_digit_N"], 12)
        self.assertEqual(
            (p["contact_step"], p["last_support_step"]),
            (expected["contact_step"], expected["last_support_step"]),
        )
        np.testing.assert_allclose(p["poses"], expected["poses"], atol=1e-7)
        samples = self.rig.pick_trace
        self.assertAlmostEqual(
            np.linalg.norm(samples[0, START + 15 : START + 18]), 0.054, places=5
        )
        self.assertTrue((samples[0, START + 10 : START + 15] == 0).all())
        self.assertTrue((samples[44:, START + 10 : START + 15] > 0).all())
        self.assertFalse(np.any(p["rest_N"][53:]))

    def test_no_reverse_curl_on_approach_or_during_play(self):
        d = self.lesson
        hinges = np.vstack(
            [
                self.rig.pick_trace[:, START : START + 10],
                np.deg2rad(d["free_safety"]["hinges_deg"]),
            ]
        )
        for i, digit in enumerate(d["hand_geometry"]["grip"]["points"]):
            links = np.diff(np.array(digit)[:, 1:], axis=0)
            axes = np.arctan2(links[:, 1], links[:, 0])
            rest = np.arctan2(np.sin(np.diff(axes)), np.cos(np.diff(axes)))
            direction = -1 if i == 4 else 1
            bend = direction * (rest[0] + hinges[:, 2 * i + 1])
            self.assertGreater(bend.min(), 0)
            self.assertLess(bend.max(), np.pi / 2)
            self.assertGreater(direction * rest[1], 0)
            self.assertTrue((np.cos(axes[0] + hinges[:, 2 * i]) < 0).all())

    def test_each_arm_group_contributes(self):
        controls = pickup_audit()
        self.assertEqual(controls["held"]["pads_in_contact"], 5)
        self.assertEqual(controls["open_hand"]["pads_in_contact"], 0)
        self.assertGreater(controls["open_hand"]["fall_mm"], 3)
        self.assertLess(controls["held"]["palm_displacement_mm"], 0.01)
        for group in ("fingers", "shoulder", "elbow", "wrist"):
            self.assertGreater(controls[group + "_off"]["displacement_mm"], 0.25)
            if group != "fingers":
                self.assertGreater(
                    controls["left_" + group + "_off"]["palm_displacement_mm"], 0.25
                )

    def test_same_state_into_first_note(self):
        r = self.rig.fork()
        first = next(x for x in self.lesson["rows"] if x["run"])
        w, t = r.play(gesture(first["bow"]))
        rate, samples = wavfile.read(self.wav)
        self.assertEqual(rate, 24000)
        np.testing.assert_array_equal(samples[: len(w)], pcm(w))
        self.assertEqual(r.pad_steps, 4000)
        self.assertTrue(r.valid_grip())
        self.assertTrue((np.ptp(t[:, NATIVE + 7 : NATIVE + 14], axis=0) > 0).all())
        np.testing.assert_allclose(
            t[-1, r.pose_start : r.pose_start + 3], r.d.xpos[r.palm_id], atol=1e-12
        )
        np.testing.assert_allclose(
            t[-1, r.pose_start + 3 :], r.d.xquat[r.palm_id], atol=1e-12
        )
        self.assertFalse(r.d.qfrc_applied[10:].any())
        self.assertFalse(r.d.xfrc_applied.any())

    def test_audio_and_contact_gates(self):
        d = self.lesson
        prev = result("steady")
        self.assertTrue(d["passed"])
        for name in ("score", "gate", "limit", "seed"):
            self.assertEqual(d[name], prev[name])
        self.assertEqual(d["safety"]["limit_m"], prev["safety"]["limit_m"])
        self.assertLess(max(d["safety"]["peak_overlap_m"].values()), 0.00006)
        self.assertLessEqual(d["arm_safety"]["peak_bow_N"], 1.0)
        self.assertLess(max(d["grip_safety"]["peak_digit_N"]), 12.0)
        self.assertGreater(d["safety"]["thumb_min_N"], 0)
        shift = d["shift_safety"]
        self.assertEqual((shift["rails"], shift["welds"]), (0, 0))
        self.assertGreater(np.ptp(shift["range_m"]), 0.04)
        p = d["pad_safety"]
        self.assertEqual((p["steps"], p["hz"]), (384000, 4000))
        self.assertGreater(min(p["min_digit_N"]), 0)
        check = result("pickup-pads")
        self.assertEqual(
            (check["steps"], check["matched_pcm"], check["unloaded_steps"]),
            (384000, 2304000, 0),
        )
        np.testing.assert_allclose(check["min_digit_N"], p["min_digit_N"])
        self.assertLess(p["max_drift_m"], 0.002)
        run = [r for r in d["rows"] if r["run"]]
        practice = [r for r in d["rows"] if not r["run"]]
        selected = [r for r in practice if r["selected"]]
        self.assertLessEqual(
            max(Counter(r["index"] for r in practice).values()), d["limit"]
        )
        self.assertEqual([r["index"] for r in run], list(range(94)))
        self.assertEqual({r["hand"]["wire"] for r in run}, set("GDAE"))
        self.assertEqual([r["bow"] for r in selected], [r["bow"] for r in run])
        self.assertTrue(all(r["grip_ok"] and not r["unloaded_steps"] for r in selected))
        self.assertTrue(
            all(
                (r["event"].get("impact") is not None) == (not r["audio"]["passed"])
                for r in d["rows"]
            )
        )
        self.assertEqual(
            audit(self.wav, read_score(d["score"])), [r["audio"] for r in run]
        )
        self.assertEqual(sum(r["audio"]["hits"] for r in run), 2546)

    def test_grip_then_sound(self):
        a, b, c = [r for r in self.lesson["rows"] if r["index"] == 62 and not r["run"]]
        self.assertGreater(a["unloaded_steps"], 0)
        self.assertTrue(b["grip_ok"] and not b["audio"]["passed"])
        self.assertTrue(c["selected"] and c["audio"]["passed"])
        self.assertEqual(b["bow"]["squeeze"], c["bow"]["squeeze"])
        self.assertEqual(b["bow"]["balance"], c["bow"]["balance"])
        self.assertGreater(c["bow"]["stroke"]["load"], b["bow"]["stroke"]["load"])
        self.assertEqual(c["audio"]["hits"], 25)

    def test_viewer_and_film(self):
        d = self.lesson
        mesh = result("pickup-geometry")
        self.assertEqual(mesh["frames"], d["frames"])
        self.assertEqual(mesh["pickupFrames"], 96)
        self.assertFalse(mesh["intersections"])
        self.assertLess(mesh["ranges"]["palmAngleDeg"]["max"], 20)
        for arm in ("neck", "bow"):
            self.assertGreater(mesh["ranges"][arm + "ElbowDeg"]["min"], 0)
        self.assertEqual(
            set(mesh["feedback"].values()),
            {sum(r["event"].get("impact") is not None for r in d["rows"])},
        )
        final = next(r["start"] / 60 for r in d["rows"] if r["run"])
        short = shots(d, 15)
        self.assertEqual(short[0], (-1.6, 1.6, 7))
        self.assertGreaterEqual(short[-1][0], final)
        for fps in (12, 15, 24):
            full = shots(d, fps, True)
            self.assertEqual(sum(round(t * fps) for _, t, _ in full[:-24]), 60 * fps)
            self.assertEqual(
                [t for t, _, _ in full[-24:]], [final + i for i in range(0, 96, 4)]
            )
