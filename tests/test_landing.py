"""Physical contact tests for the bow approach, independent of the music grade."""

import unittest
from dataclasses import replace

import numpy as np

from monobow.arms import SoftViolin
from monobow.explore import PROBE
from monobow.hand import SUBSTEPS
from monobow.violin import PhraseGesture


class LandingTests(unittest.TestCase):
    def test_target_is_continuous_and_slows_before_contact(self):
        rig = SoftViolin()
        for t, expected in [
            (rig.approach, 0.004),
            (rig.hover, rig.clearance),
            (rig.seat, 0),
        ]:
            gap, speed = rig.landing(t)
            self.assertAlmostEqual(gap, expected)
            self.assertAlmostEqual(speed, 0)
        points = [rig.landing(t) for t in np.linspace(0, rig.seat, 801)]
        gap, speed = np.asarray(points).T
        self.assertTrue((gap >= 0).all())
        self.assertTrue((np.diff(gap) <= 1e-14).all())
        self.assertLess(abs(speed[gap < rig.clearance]).max(), 0.002)
        self.assertLess(speed.min(), -0.05)

    def test_wide_crossings_substeps_and_unloaded_release(self):
        rig = SoftViolin()
        gestures, parts = [], []
        for lane in [0, 3, 1, 2, 0]:
            bow = PhraseGesture(
                replace(PROBE, load=0.23),
                0.5,
                angle=(-0.36, -0.12, 0.12, 0.36)[lane],
                direction=1 if rig.x <= 0 else -1,
                lateral=(lane - 1.5) / 100,
            )
            _, trace = rig.play(bow)
            force = trace[:, rig.bow_samples :]
            self.assertEqual(force.shape, (500, SUBSTEPS))
            np.testing.assert_array_equal(force[:, -1], trace[:, 4])
            self.assertTrue(np.isfinite(force).all() and (force >= 0).all())
            self.assertGreater(np.median(force[220:380]), 0.1)
            self.assertLess(force.max(), 1.0)
            self.assertFalse(force[-1].any())
            self.assertEqual(np.argmax(trace[:, 36:40].sum(axis=0)), lane)
            parts.append(trace)
            gestures.append(bow)
        trace = np.vstack(parts)
        report = rig.audit_hand(trace, gestures)
        self.assertEqual(report["safety"]["substeps"], 10_000)
        self.assertEqual(
            report["arm_safety"]["peak_bow_N"], trace[:, rig.bow_samples :].max()
        )
        self.assertEqual(len(report["hand_fields"]), trace.shape[1] - 10)
        trace[200, -1] += 0.01
        with self.assertRaisesRegex(RuntimeError, "out of phase"):
            rig.audit_hand(trace, gestures)


class ReplayTests(unittest.TestCase):
    def test_packed_columns_match_browser_precision(self):
        import json
        import subprocess
        from pathlib import Path

        from monobow.melody import pack_pose

        src = (
            Path(__file__).resolve().parents[1] / "monobow/web/melody.js"
        ).read_text()
        code = src[src.index("function dataBytes(") : src.index("const { notes,")]
        matrix = np.array(
            [[49.7548, -0.00138915, 1.001238901, 0], [0, 0.05, 2.17, -44.0]]
        )
        payload = pack_pose(matrix)
        result = subprocess.run(
            [
                "node",
                "-e",
                code
                + """
            const data=JSON.parse(require("fs").readFileSync(0, "utf8"));
            console.log(JSON.stringify(poseFrames(data,2,4).map(v=>Array.from(v))));
            """,
            ],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=True,
        )
        np.testing.assert_array_equal(json.loads(result.stdout), matrix.round(8))
        with self.assertRaises(ValueError):
            pack_pose(np.array([[1.0, np.nan]]))
