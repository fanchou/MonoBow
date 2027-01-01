"""Independent checks of the mechanics, accepted audio and visible poses."""

import json
import unittest
from pathlib import Path

import mujoco as mj
import numpy as np

from monobow.freebow import FreeBow, S
from monobow.grip import START
from monobow.melody import pcm
from monobow.ode import audit
from monobow.solo import read_score
from monobow.transfer import feedback, gesture
from tools.free_audit import audit as motor_controls

ROOT = Path(__file__).resolve().parents[1]


def result(name="free"):
    return json.loads((ROOT / f"evidence/{name}.json").read_text(encoding="utf8"))


class BowTests(unittest.TestCase):
    def test_free_body_is_passive_and_starts_clear(self):
        class Probed(FreeBow):
            def settle(self, k):
                if not k:
                    mj.mj_forward(self.m, self.d)
                    self.initial_pads = any(
                        self.pairs[tuple(sorted(pair))][0] == "grip"
                        for pair in self.d.contact.geom.tolist()
                    )
                super().settle(k)

        r = Probed()
        m, d = r.m, r.d
        self.assertEqual((m.nq, m.nv, m.nu, m.neq), (62, 61, 45, 1))
        self.assertEqual(m.joint(0).type[0], mj.mjtJoint.mjJNT_FREE)
        self.assertEqual(m.body_parentid[r.bid], 0)
        self.assertFalse(r.initial_pads)
        self.assertTrue((r.pressures > 0).all())
        self.assertAlmostEqual(np.linalg.norm(m.opt.gravity), 9.81, places=5)
        self.assertFalse((m.actuator_trnid[:, 0] == 0).any())
        self.assertEqual(m.site(m.eq_obj1id[0]).name, "neck_end")
        self.assertEqual(m.site(m.eq_obj2id[0]).name, "neck_mount")
        self.assertTrue(m.actuator_forcelimited[21:28].all())
        self.assertTrue(m.actuator_forcelimited[r.grip_control].all())
        self.assertFalse(d.qfrc_applied[:6].any())
        self.assertFalse(d.xfrc_applied.any())
        self.assertFalse(
            {"bridge", "height", "tilt", "travel"}
            & {m.joint(i).name for i in range(m.njnt)}
        )
        for joint in ["bow_elbow", "right_thumb_1", "bow_wrist_roll"]:
            j = m.joint(joint).id
            bad = d.qpos.copy()
            bad[m.jnt_qposadr[j]] = m.jnt_range[j, 0] - 0.001
            with self.assertRaisesRegex(RuntimeError, joint):
                r.check_limits(bad)

    def test_release_and_motor_interventions(self):
        controls = motor_controls()
        self.assertEqual(controls["held"]["pads_in_contact"], 5)
        self.assertEqual(controls["open_hand"]["pads_in_contact"], 0)
        self.assertLess(controls["held"]["displacement_mm"], 0.02)
        self.assertGreater(controls["open_hand"]["fall_mm"], 3)
        for group in ("fingers", "wrist", "elbow", "shoulder"):
            self.assertGreater(controls[group + "_off"]["displacement_mm"], 0.25)

    def test_contact_statistics(self):
        measured = result("free-ablation")["contacts"]
        summary = result()
        self.assertEqual(measured["hz"], 1000)
        self.assertEqual(measured["samples"] * 4, summary["safety"]["substeps"])
        partial = measured["partial_load"]
        self.assertEqual(
            measured["all_five_loaded"] + len(partial), measured["samples"]
        )
        self.assertAlmostEqual(
            measured["peak_slip"]["mm"],
            1000 * summary["grip_safety"]["max_mount_drift_m"],
        )
        self.assertGreater(measured["all_five_loaded"], 0)
        for sample in partial:
            fingers = sample["loads_N"]
            self.assertEqual(min(fingers), 0)
            self.assertGreater(min(fingers[-1], sum(fingers[:4])), 0)

    def test_fingers_keep_their_natural_bend(self):
        # A negative hinge displacement is relative to the curled rest shape.
        # Reconstruct the signed bend at both measured extrema. The two
        # distal links form one rigid part. The thumb curls in opposition.
        d = result()
        extrema = np.deg2rad(d["free_safety"]["hinges_deg"])
        self.assertEqual(extrema.shape, (2, 10))
        for i, digit in enumerate(d["hand_geometry"]["grip"]["points"]):
            links = np.diff(np.array(digit)[:, 1:], axis=0)
            axes = np.arctan2(links[:, 1], links[:, 0])
            rest = np.arctan2(np.sin(np.diff(axes)), np.cos(np.diff(axes)))
            direction = -1 if i == 4 else 1
            bend = direction * (rest[0] + extrema[:, 2 * i + 1])
            self.assertGreater(bend.min(), 0)
            self.assertLess(bend.max(), np.pi / 2)
            self.assertGreater(direction * rest[1], 0)
            # The first link must still reach inwards across the frog.
            self.assertTrue((np.cos(axes[0] + extrema[:, 2 * i]) < 0).all())

    def test_microphone_alone_cannot_select_an_unsafe_motion(self):
        rows = [r for r in result()["rows"] if not r["run"]]
        rejected = [r for r in rows if r["audio"]["passed"] and not r["selected"]]
        self.assertTrue(any(r["drift_mm"] >= 2 for r in rejected))
        self.assertTrue(any(r["review_peak_N"] > 1 for r in rejected))
        for row in rows:
            if row["selected"]:
                self.assertTrue(row["audio"]["passed"] and row["grip_ok"])
                self.assertLessEqual(row["review_peak_N"], 1.0)
                self.assertLess(row["drift_mm"], 2.0)
            self.assertEqual(
                row["event"].get("impact") is not None, not row["audio"]["passed"]
            )

    def test_frozen_first_note(self):
        data = result()
        row = next(r for r in data["rows"] if r["run"])
        r = FreeBow()
        w, t = r.play(gesture(row["bow"]))
        self.assertTrue(r.valid_grip())
        self.assertTrue(feedback(pcm(w), read_score(data["score"])[0])[0]["passed"])
        self.assertEqual(t.shape[1], 10 + len(data["hand_fields"]))
        self.assertTrue((np.ptp(t[:, START : START + 10], axis=0) > 0).all())
        self.assertTrue((np.ptp(t[:, 129:136], axis=0) > 0).all())
        np.testing.assert_allclose(np.linalg.norm(t[:, S + 3 :], axis=1), 1, atol=1e-8)
        np.testing.assert_allclose(t[-1, S : S + 3], r.d.xpos[r.bid])
        np.testing.assert_allclose(t[-1, S + 3 :], r.d.xquat[r.bid])
        self.assertEqual(data["hand_geometry"]["free_bow"]["start"], S - 10)
        self.assertTrue(np.any(t[:, 7]))
        self.assertFalse(r.d.qfrc_applied[:6].any())

    def test_free_recital_and_visible_grasp(self):
        d = result()
        self.assertEqual(d["gate"], result("grip")["gate"])
        rec = [r for r in d["rows"] if r["run"]]
        self.assertEqual(len(rec), 94)
        self.assertEqual(d["safety"]["substeps"], 384000)
        self.assertLessEqual(max(d["safety"]["peak_overlap_m"].values()), 0.000060)
        self.assertEqual(d["arm_safety"]["above_1N"], 0)
        self.assertGreater(d["grip_safety"]["min_opposition_N"], 0)
        self.assertLess(d["grip_safety"]["max_mount_drift_m"], 0.002)
        self.assertLess(max(d["grip_safety"]["peak_digit_N"]), 12)
        self.assertFalse(d["free_safety"]["actuated"])
        self.assertTrue(all(r["audio"]["passed"] for r in rec))
        self.assertEqual({r["hand"]["wire"] for r in rec}, set("GDAE"))
        self.assertEqual(
            [r["bow"] for r in rec], [r["bow"] for r in d["rows"] if r.get("selected")]
        )
        reports = audit(ROOT / "docs/media/free.wav", read_score(d["score"]))
        self.assertEqual([r["audio"] for r in rec], reports)
        mesh = result("free-geometry")
        self.assertEqual(mesh["frames"], d["frames"])
        self.assertFalse(mesh["intersections"])
        self.assertLess(mesh["ranges"]["graspConnectionMm"]["max"], 0.25)
        self.assertGreater(mesh["ranges"]["bowElbowDeg"]["min"], 0)
        self.assertGreater(mesh["ranges"]["neckElbowDeg"]["min"], 0)
        self.assertFalse(any(k.startswith("floor-") for k in mesh["ranges"]))
        errors = sum(not r["audio"]["passed"] for r in d["rows"])
        self.assertGreater(errors, 0)
        self.assertTrue(all(v == errors for v in mesh["feedback"].values()))
