"""Independent motor, contact, replay and microphone checks for the five-digit hand."""

import json
import shutil
import subprocess
import unittest
from dataclasses import asdict, replace
from pathlib import Path

import mujoco as mj
import numpy as np
from scipy.io import wavfile

from monobow.build import FPS, WEB
from monobow.dexterous import DIGITS, HAND_FIELDS, LIMIT, LINKS, THUMB, HandViolin
from monobow.explore import PROBE, Player, calibrate
from monobow.hand import HOMES, PAD, RADIUS
from monobow.melody import pcm
from monobow.ode import audit, score, verify_contacts
from monobow.physics import Stroke
from monobow.solo import read_score
from monobow.violin import PhraseGesture, X

ROOT = Path(__file__).resolve().parents[1]
WAV = ROOT / "docs/media/dex.wav"


def stopped(i=0, j=0):
    return PhraseGesture(
        PROBE,
        0.5,
        HOMES[j],
        1 if i % 2 == 0 else -1,
        j + 1,
        2.6,
        (-0.36, -0.12, 0.12, 0.36)[i],
        X[i],
    )


class HandTest(unittest.TestCase):
    def test_all_sixteen_crossings(self):
        rig = HandViolin()
        self.assertEqual(len(rig.angles), 20)
        self.assertTrue(np.all(rig.m.jnt_type[rig.angles] == mj.mjtJoint.mjJNT_HINGE))
        self.assertEqual(len(set(rig.m.actuator_trnid[5:, 0])), 20)
        for j in range(4):
            for i in range(4):
                b = stopped(i, j)
                _, tr = rig.play(b)
                verify_contacts(tr, [b], all_strings=False)
                self.assertEqual(tr[250, 126], j + 1)
                self.assertGreater(tr[250, 14], 0.1)
                self.assertGreater(tr[250, 43], tr[-1, 43])
                self.assertGreater(tr[:, 127].min(), 0)
                self.assertFalse(tr[-1, 126])
                self.assertTrue((np.delete(tr[:, 30:34], j, axis=1) == 0).all())
                # Verify every link including the moving distal pad against
                # the measured hinge axes, independently of the web player.
                for digit in range(len(DIGITS)):
                    p = tr[:, 45 + 12 * digit : 57 + 12 * digit].reshape(-1, 4, 3)
                    a = tr[:, 105 + 4 * digit : 109 + 4 * digit]
                    yaw = a[:, 0, None]
                    flex = np.cumsum(a[:, 1:], axis=1)
                    lengths = np.tile(THUMB if digit == 4 else LINKS, (len(tr), 1))
                    lengths[:, 2] -= tr[:, 125 if digit == 4 else 26 + digit]
                    delta = np.stack(
                        [
                            -np.cos(yaw) * np.cos(flex),
                            -np.sin(yaw) * np.cos(flex),
                            np.sin(flex),
                        ],
                        axis=-1,
                    )
                    np.testing.assert_allclose(
                        np.diff(p, axis=1),
                        delta * lengths[:, :, None],
                        rtol=0,
                        atol=1e-12,
                    )
        self.assertLess(max(rig.peak.values()), LIMIT)

    def test_idle_fingers_fold_outside_the_strings(self):
        rig = HandViolin()
        # Alternate between the two outer strings, then play an open string.
        # Measure pad centres from forward kinematics, not the targets.
        plan = [
            stopped(0, 0),
            stopped(3, 3),
            replace(stopped(0), finger=0, force=0, stop=0),
        ]
        for b in plan:
            _, tr = rig.play(b)
            sounding = tr[tr[:, 4] > 0.001]
            self.assertGreater(len(sounding), 0)
            tips = sounding[:, 45:93].reshape(-1, 4, 4, 3)[:, :, 3, :]
            idle = np.arange(1, 5) != b.finger
            self.assertGreater(tips[:, idle, 0].min() - PAD, max(X) + RADIUS)
            if b.finger:
                np.testing.assert_allclose(
                    tips[:, b.finger - 1, 0], b.lateral, atol=0.0001, rtol=0
                )
            else:
                self.assertTrue(np.all(tr[:, 126] == 0))

    def test_support_loss_stops_performance(self):
        rig = HandViolin()
        # Remove the actual neck collider. A painted or command-based
        # support indicator would incorrectly continue reporting pressure.
        rig.m.geom("neck").contype[0] = 0
        rig.m.geom("neck").conaffinity[0] = 0
        with self.assertRaisesRegex(RuntimeError, "Thumb detached"):
            rig.play(stopped())

    def test_geometric_collision_rejected(self):
        rig = HandViolin()
        rig.m.geom("tip1").size[0] = 0.022
        with self.assertRaisesRegex(RuntimeError, "Collision"):
            rig.play(stopped())

    def test_different_wire_does_not_stop_bowed_string(self):
        rig = HandViolin()
        a = stopped()
        w, t = rig.fork().play(a)
        other, u = rig.play(replace(a, lateral=X[2]))
        self.assertEqual((t[250, 42], u[250, 42]), (0, 2))
        self.assertGreater(np.max(np.abs(w - other)), 0.01)


class SubstepAudit(HandViolin):
    """Audit the frozen performance between the 1 kHz trace points too.

    The calibration probes deliberately stop a different wire from the
    bowed one. Only the independent concert replay has this invariant.
    """

    expected = None
    bowed_steps = 0

    def inspect(self, row, wrench):
        support = super().inspect(row, wrench)
        if self.expected is None:
            return support
        finger, wire = self.expected
        pads, bowed, seats = [], [], set()
        for c, pair in enumerate(self.d.contact.geom.tolist()):
            kind, i, j = self.pairs[tuple(sorted(pair))]
            mj.mj_contactForce(self.m, self.d, c, wrench)
            if kind == "pad":
                if (j + 1, i) != self.expected:
                    raise AssertionError(
                        f"Unintended finger or string at {self.d.time}"
                    )
                if wrench[0] > 0:
                    pads.append((j + 1, i))
            if kind == "seat" and wrench[0] > 0:
                seats.add(i)
            if kind == "bow" and wrench[0] > 0.001:
                bowed.append(i)
        if bowed:
            self.bowed_steps += 1
            if bowed != [wire] or pads != ([self.expected] if finger else []):
                raise AssertionError(f"Bow/hand mismatch at {self.d.time}")
            if finger and seats != {wire}:
                raise AssertionError(f"No fingerboard reaction at {self.d.time}")
        return support


class Recital(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "evidence/dex.json").read_text())
        cls.notes = read_score(cls.data["score"])
        cls.final = [row for row in cls.data["rows"] if row["run"]]

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_long_g_stroke_through_release(self):
        # Trial 83 used to exhaust the right arm 350 ms before the verdict.
        row = self.data["rows"][82]
        b = row["bow"]
        self.assertEqual(row["hand"]["wire"], "G")
        gesture = PhraseGesture(**{**b, "stroke": Stroke(**b["stroke"])})
        cases = []
        for g in (
            gesture,
            replace(
                gesture, angle=-0.48, stroke=replace(gesture.stroke, distance=0.085)
            ),
        ):
            _, trace = HandViolin().play(g)
            tr = trace[::10]
            cases.append(
                dict(
                    start=row["start"] / FPS,
                    stop=row["start"] / FPS + g.duration,
                    event={k: v + row["start"] for k, v in row["event"].items()},
                    audio=row["audio"],
                    pos=tr[:, 8].tolist(),
                    bridge=tr[:, 6].tolist(),
                    gap=(
                        np.maximum(tr[:, 3] - self.data["rig"]["height"], 0)
                        * 154
                        / 0.33
                    ).tolist(),
                    left=tr[:, 10:].tolist(),
                    strokes=1,
                    marks=1,
                    returnTo=0.5,
                    ear=[],
                )
            )
        code = """
        const THREE = require("./vendor/three.min.js");
        THREE.WebGLRenderer = class {setClearColor() {}};
        const assert = require("node:assert/strict");
        const {fps,frames,cases} = JSON.parse(require("fs").readFileSync(0,"utf8"));
        const edit = {fps,melody:true,physical:true,violin:true,dexterous:true};
        const stage = setupStudio(null,true);
        const wrist = stage.scene.getObjectByName("bowWrist");
        const shoulder = new THREE.Vector3(-83,160,8);
        for (const r of cases) {
          edit.takes = [r];
          for (let j=0; j<2*frames; j++) {
            stage.pose(r.start+j/(2*fps),1,{az:0,el:0,zoom:1,lab:true});
            assert.ok(wrist.position.distanceTo(shoulder)<142+157);
          }
        }
        """
        script = "\n".join(
            (WEB / p).read_text(encoding="utf8") for p in ("sculpt.js", "director.js")
        )
        subprocess.run(
            ["node", "-e", script + code],
            input=json.dumps(dict(fps=FPS, frames=row["frames"], cases=cases)),
            text=True,
            check=True,
            cwd=WEB,
        )

    def test_score_and_microphone_recover_frozen_actions(self):
        self.assertEqual(self.data["score"], score()[0])
        probes = iter(self.data["probes"])

        def hear(g):
            r = next(probes)
            self.assertEqual(asdict(g), r["bow"])
            return r["pitch"]

        player = Player(calibrate(hear), self.data["seed"], self.data["expression"])
        self.assertIsNone(next(probes, None))
        practice = iter(r for r in self.data["rows"] if not r["run"])
        for n, frozen in zip(self.notes, self.final, strict=True):
            attempts = []

            def listen(g, rule, attempts=attempts):
                r = next(practice)
                self.assertEqual((asdict(g), rule), (r["bow"], r["rule"]))
                self.assertEqual("impact" in r["event"], not r["audio"]["passed"])
                attempts.append(r)
                return r["audio"]

            winner = player.choose(n.hz, n.duration, listen, self.data["limit"])
            self.assertTrue(attempts[winner]["selected"])
            self.assertEqual(attempts[winner]["bow"], frozen["bow"])
        self.assertIsNone(next(practice, None))

    def test_frozen_replay_and_contact_audit(self):
        rig = SubstepAudit()
        plan, waves, traces = [], [], []
        self.assertEqual(tuple(self.data["hand_fields"]), HAND_FIELDS)
        for r in self.final:
            fields = r["bow"]
            g = PhraseGesture(**{**fields, "stroke": Stroke(**fields["stroke"])})
            rig.expected = g.finger, round(g.lateral * 100 + 1.5)
            w, tr = rig.play(g)
            plan.append(g)
            waves.append(w)
            traces.append(tr)
        trace = np.vstack(traces)
        verify_contacts(trace, plan)
        report = rig.audit_hand(trace, plan)["safety"]
        self.assertEqual(report["substeps"], 384000)
        self.assertGreater(rig.bowed_steps, 0)
        self.assertTrue(all(report["digit_notes"][1:]))
        self.assertGreater(report["thumb_min_N"], 0)
        self.assertLess(max(report["peak_overlap_m"].values()), LIMIT)
        self.assertAlmostEqual(rig.d.time, 96.0, places=5)
        np.testing.assert_allclose(
            pcm(np.concatenate(waves)), wavfile.read(WAV)[1], rtol=0, atol=1
        )

    def test_regrade_recording(self):
        reports = audit(WAV, self.notes)
        self.assertEqual(len(reports), 94)
        self.assertTrue(all(r["passed"] for r in reports))
        self.assertEqual(sum(r["hits"] for r in reports), 2546)
        self.assertEqual(sum(r.get("vibrato", False) for r in reports), 6)
