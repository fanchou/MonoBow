"""Regression checks for physical contacts, selection and retry limits."""

import json
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import mujoco as mj
import numpy as np

from monobow.physics import ARM, Rig, check_contacts, solve
from monobow.robust import panels, perform, select, selection_grid
from monobow.train import TRAIN

ROOT = Path(__file__).resolve().parents[1]


class ContactGuards(unittest.TestCase):
    def pose(self, plunge, obstacle=False):
        xml = ARM.read_text(encoding="utf8")
        if obstacle:
            xml = xml.replace(
                "<worldbody>",
                """<worldbody>
                <geom name="obstacle" type="box" pos="0 -.07 .2"
                      size=".01 .01 .01" contype="1" conaffinity="0"/>""",
            )
        model = mj.MjModel.from_xml_string(xml)
        pair = model.geom("string").id, model.geom("hair").id
        d = mj.MjData(model)
        d.qpos[:] = [*solve(-0.329, -0.07), plunge]
        mj.mj_forward(model, d)
        return model, d, pair

    def test_lift_and_soft_contact(self):
        self.assertIsNone(check_contacts(*self.pose(0.003)))
        c = check_contacts(*self.pose(-20e-6))
        self.assertAlmostEqual(c.dist, -20e-6)
        self.assertEqual(c.dim, 1)

    def test_cannot_skip_through_string(self):
        args = self.pose(-0.005)
        self.assertEqual(args[1].ncon, 0)
        with self.assertRaisesRegex(RuntimeError, "crossed string"):
            check_contacts(*args)

    def test_obstacle_aborts_even_with_an_acoustic_contact(self):
        args = self.pose(-20e-6, obstacle=True)
        self.assertGreater(args[1].ncon, 1)
        with self.assertRaisesRegex(RuntimeError, "obstacle"):
            check_contacts(*args)


class ListeningPolicy(unittest.TestCase):
    def test_no_shared_rigs(self):
        rigs = TRAIN + selection_grid() + sum(panels().values(), [])
        self.assertEqual(len(rigs), len(set(rigs)))

    def test_retry_only_after_audio_failure(self):
        policy = json.loads((ROOT / "evidence/robust-frozen.json").read_text("utf8"))
        rig = panels()["test"][4]
        with TemporaryDirectory() as folder:
            seq = perform(Path(folder), "check", rig, policy)
            self.assertEqual([r["trial"] for r in seq], [31, 36])
            self.assertEqual([r["audio"]["passed"] for r in seq], [False, True])
            self.assertTrue(all(r["rig"] == asdict(rig) for r in seq))
            for row in seq:
                with np.load(Path(folder) / (row["key"] + ".npz")) as tr:
                    self.assertEqual(tr["trace"].shape, (2500, 10))

    def test_stop_after_three_failures(self):
        policy = json.loads((ROOT / "evidence/robust-frozen.json").read_text("utf8"))
        with patch(
            "monobow.robust.record",
            side_effect=lambda *args: dict(audio=dict(passed=False)),
        ) as record:
            seq = perform(None, "check", Rig(), policy)
            self.assertEqual([r["trial"] for r in seq], [31, 36, 32])
            self.assertEqual(record.call_count, 3)

    def test_no_eligible_candidate(self):
        with self.assertRaisesRegex(ValueError, "no trial"):
            select([dict(passed=False)], True, selection_grid())
