"""Regression tests for the assisted two-arm instrument."""

import json
import subprocess
import unittest
from dataclasses import asdict
from pathlib import Path

import mujoco as mj
import numpy as np

from monobow.arms import (
    ACT_START,
    ARMS,
    BOUNDS,
    JOINT_START,
    JOINTS,
    NATIVE,
    ORIGIN,
    PEDESTAL_RISE,
    SCALE,
    STAGE,
    DualViolin,
)
from monobow.explore import PROBE, Player, calibrate
from monobow.ode import audit, score
from monobow.solo import read_score
from monobow.violin import PhraseGesture

ROOT = Path(__file__).resolve().parents[1]


class Mechanics(unittest.TestCase):
    def test_simultaneous_drives_and_coupling(self):
        rig = DualViolin()
        m, d = rig.m, rig.d
        self.assertEqual((m.nq, m.nu, m.neq, d.ne), (49, 39, 2, 12))
        self.assertEqual(m.opt.timestep, 0.00025)
        self.assertTrue(m.actuator_forcelimited[ACT_START:].all())
        self.assertTrue((m.actuator_forcerange[ACT_START:, 1] > 0).all())
        for i, arm in enumerate(ARMS):
            for j, name in enumerate(JOINTS):
                k = JOINT_START + 7 * i + j
                self.assertEqual(m.joint(arm.side + "_" + name).id, k)
                self.assertEqual(m.actuator_trnid[ACT_START + 7 * i + j, 0], k)
                np.testing.assert_allclose(m.jnt_range[k], BOUNDS[j])
            self.assertGreater(m.jnt_range[JOINT_START + 7 * i + 3, 0], 0)
            # Perturb just one arm motor. The connected carriage must respond
            # even with unchanged guide commands and no IK update.
            other = rig.fork()
            other.d.ctrl[ACT_START + 7 * i + 3] += 0.05
            base = rig.fork()
            for _ in range(8):
                mj.mj_step(m, base.d)
                mj.mj_step(m, other.d)
            idx = slice(4) if i == 0 else slice(4, 6)
            self.assertGreater(
                np.linalg.norm(other.d.qpos[idx] - base.d.qpos[idx]), 1e-8
            )

    def test_synchronised_joint_samples(self):
        rig = DualViolin()
        g = PhraseGesture(PROBE, 0.5, angle=-0.36)
        _, trace = rig.play(g)
        self.assertEqual(trace.shape, (500, NATIVE + 26))
        self.assertGreater(np.ptp(trace[:, NATIVE + 3]), 0.01)
        self.assertLess(rig.max_gap, 0.00006)
        self.assertGreater(rig.peak_effort.min(), 0.0)
        self.assertTrue(
            (rig.peak_effort <= rig.m.actuator_forcerange[ACT_START:, 1]).all()
        )
        check = mj.MjData(rig.m)
        for row in trace[::13]:
            check.qpos[JOINT_START:] = row[NATIVE : NATIVE + 14]
            mj.mj_forward(rig.m, check)
            measured = np.stack(
                [check.xpos[rig.elbows], check.site_xpos[rig.arm_sites[::2]]], axis=1
            )
            np.testing.assert_allclose(measured.ravel(), row[NATIVE + 14 :], atol=1e-11)

    def test_faults_are_rejected(self):
        rig = DualViolin()
        with self.assertRaisesRegex(ValueError, "unreachable"):
            ARMS[0].solve(4, 4, 4, 0)
        q = rig.d.qpos.copy()
        q[JOINT_START + 3] = -0.01
        with self.assertRaisesRegex(RuntimeError, "Joint limit"):
            rig.check_limits(q)
        rig.d.eq_active[0] = False
        mj.mj_forward(rig.m, rig.d)
        with self.assertRaisesRegex(RuntimeError, "coupling"):
            rig.inspect(np.zeros(rig.columns), np.zeros(6))
        rig.d.eq_active[0] = True
        # Move the fixed chest envelope into a forearm.
        rig.m.geom("chest").pos[:] = rig.d.geom("bow_radius").xpos
        mj.mj_forward(rig.m, rig.d)
        with self.assertRaisesRegex(RuntimeError, "Collision"):
            rig.inspect(np.zeros(rig.columns), np.zeros(6))


class DualRecording(unittest.TestCase):
    slug = "dual"
    soft_landing = False

    def test_mesh_audit_covers_lesson_and_recital(self):
        data = json.loads((ROOT / f"evidence/{self.slug}.json").read_text())
        report = json.loads((ROOT / f"evidence/{self.slug}-geometry.json").read_text())
        first = next(r["start"] for r in data["rows"] if r["run"])
        self.assertEqual(report["frames"], data["frames"])
        self.assertEqual(report["final"], data["frames"] - first)
        self.assertGreaterEqual(report["checks"], 492 * report["frames"])
        self.assertFalse(report["intersections"])
        ranges = report["ranges"]
        self.assertFalse(any(k.startswith("floor-") for k in ranges))
        for side in ("bow", "neck"):
            self.assertGreater(ranges[side + "ElbowDeg"]["min"], 0)
            self.assertLessEqual(ranges[side + "InterpolationMm"]["max"], 0.25)
        self.assertLessEqual(ranges["palmAngleDeg"]["max"], 20)

    def test_original_gates_and_learned_actions(self):
        data = json.loads((ROOT / f"evidence/{self.slug}.json").read_text())
        self.assertTrue(data["passed"])
        self.assertEqual(data["score"], score()[0])
        notes = read_score(data["score"])
        rows = data["rows"]
        takes = [r for r in rows if r["run"]]
        self.assertEqual(len(takes), 94)
        self.assertEqual(set(r["hand"]["wire"] for r in takes), set("GDAE"))
        reports = audit(ROOT / f"docs/media/{self.slug}.wav", notes)
        self.assertTrue(all(a["passed"] for a in reports))
        for r, a in zip(takes, reports, strict=True):
            for key, val in a.items():
                self.assertEqual(r["audio"][key], val)
        self.assertEqual(sum(a.get("vibrato", False) for a in reports), 6)
        self.assertEqual(data["safety"]["substeps"], 384000)
        self.assertGreater(data["safety"]["thumb_min_N"], 0)
        self.assertLess(data["arm_safety"]["max_gap_m"], 0.00006)
        probes = iter(data["probes"])

        def hear(g):
            probe = next(probes)
            self.assertEqual(asdict(g), probe["bow"])
            return probe["pitch"]

        player = Player(
            calibrate(hear),
            data["seed"],
            data["expression"],
            travel=DualViolin.travel_limit,
            coupled_drives=DualViolin.coupled_drives,
            soft_landing=self.soft_landing,
        )
        self.assertIsNone(next(probes, None))
        practice = iter(r for r in rows if not r["run"])
        for n, take in zip(notes, takes, strict=True):
            group = []

            def listen(g, rule, group=group):
                r = next(practice)
                self.assertEqual((asdict(g), rule), (r["bow"], r["rule"]))
                self.assertEqual("impact" in r["event"], not r["audio"]["passed"])
                group.append(r)
                return r["audio"]

            def admissible(index, group=group):
                return (
                    group[index]["review_peak_N"] <= data["arm_safety"]["peak_limit_N"]
                )

            idx = player.choose(
                n.hz,
                n.duration,
                listen,
                data["limit"],
                admissible=admissible if self.soft_landing else None,
            )
            if self.soft_landing:
                self.assertTrue(admissible(idx))
            self.assertTrue(group[idx]["selected"])
            self.assertEqual(group[idx]["bow"], take["bow"])
        self.assertIsNone(next(practice, None))


class SoftRecording(DualRecording):
    slug = "dual-v2"
    soft_landing = True

    def test_floor_and_visible_clearance(self):
        data = json.loads((ROOT / f"evidence/{self.slug}.json").read_text())
        report = json.loads((ROOT / f"evidence/{self.slug}-geometry.json").read_text())
        lift = data["hand_geometry"]["arms"]["lift"]
        self.assertEqual(lift, PEDESTAL_RISE)
        self.assertEqual(report["lift"], lift)
        # Convert the physical floor's top face back into the display frame.
        floor = DualViolin().m.geom("floor")
        top = (floor.pos @ STAGE[:, 1] + floor.size[1]) * SCALE + ORIGIN[1]
        self.assertAlmostEqual(top + lift, 0, places=5)
        first = next(r["start"] for r in data["rows"] if r["run"])
        for phase in ("practice", "recoil", "recital"):
            for part in ("bow", "fist", "bowWrist"):
                sample = report["clearanceMm"][phase][part]
                self.assertGreater(sample["min"], 0)
                self.assertEqual(sample["frame"] >= first, phase == "recital")

    def test_reaction_timing(self):
        data = json.loads((ROOT / f"evidence/{self.slug}.json").read_text())
        report = json.loads((ROOT / f"evidence/{self.slug}-geometry.json").read_text())
        count = sum(not r["audio"]["passed"] for r in data["rows"])
        self.assertGreater(count, 0)
        for key in ("contacts", "recoils", "rebounds", "resets"):
            self.assertEqual(report["feedback"][key], count)
        # Re-evaluate real response clocks out of order, including seeks at
        # subframe precision and audio passes vetoed by the force check.
        script = (ROOT / "monobow/web/director.js").read_text()
        script += """
        const edit = {fps:60};
        const assert = require("node:assert/strict");
        for (const [e,passed] of JSON.parse(require("fs").readFileSync(0,"utf8"))) {
          const k=e.impact ?? e.verdict;
          assert.equal(e.impact==null,passed);
          const sample = n=>waistResponse(e,k+n);
          assert.equal(sample(0),0);
          assert.equal(sample(-.1),0);
          assert.equal(waistResponse(e,e.ready),0);
          if(passed){
            assert.equal(sample(7),0);
            assert.equal(sample(25),0);
          } else {
            const peak=sample(7);
            assert.ok(peak>.9 && peak<1.1);
            assert.ok(sample(25)<-.1 && Math.abs(sample(25))<peak);
            assert.ok(Math.abs(sample(59))<.001);
            assert.equal(sample(7),peak);
          }
        }
        """
        subprocess.run(
            ["node", "-e", script],
            input=json.dumps([[r["event"], r["audio"]["passed"]] for r in data["rows"]]),
            text=True,
            check=True,
        )

    def test_force_audit(self):
        comparison = json.loads((ROOT / "evidence/landing-comparison.json").read_text())
        original = comparison["original"]
        transfer = comparison["soft"]
        self.assertEqual(comparison["hz"], 4000)
        for take in (original, transfer):
            self.assertEqual(len(take["notes"]), 94)
            self.assertEqual(take["substeps"], 384000)
            for metric, aggregate in (
                ("peak_N", max),
                ("above_1N", sum),
                ("passed", sum),
            ):
                self.assertEqual(
                    take[metric], aggregate(r[metric] for r in take["notes"])
                )
        self.assertEqual(original["passed"], 94)
        self.assertGreater(original["peak_N"], 4)
        self.assertLess(transfer["peak_N"], 1)
        data = json.loads((ROOT / f"evidence/{self.slug}.json").read_text())
        safety = data["arm_safety"]
        self.assertEqual(safety["peak_limit_N"], 1.0)
        self.assertEqual(
            max(r["review_peak_N"] for r in data["rows"] if r.get("selected")),
            safety["peak_bow_N"],
        )
        vetoed = [r for r in data["rows"] if r.get("review_peak_N", 0) > 1]
        self.assertTrue(vetoed)
        self.assertTrue(all(not r["selected"] for r in vetoed))
        self.assertLessEqual(safety["peak_bow_N"], 1)
        self.assertGreaterEqual(safety["peak_bow_N"], safety["peak_bow_1khz_N"])
        self.assertEqual(safety["above_1N"], 0)
        self.assertGreater(safety["loaded_median_N"], 0.05)
        self.assertLess(safety["peak_step"], data["safety"]["substeps"])
        self.assertEqual(data["limit"], 32)
        self.assertTrue(
            any("余响" in r["rule"] and r.get("selected") for r in data["rows"])
        )
