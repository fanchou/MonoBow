"""Causal controls for the free bow, using a fresh plant for each intervention."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

import mujoco as mj
import numpy as np

from monobow.freebow import FreeBow
from monobow.grip import START
from monobow.physics import HZ
from monobow.train import write


def intervention(disable, player=None):
    if player is None:
        player = FreeBow()
    m, d = player.m, player.d
    origin = d.qpos[:3].copy()
    if hasattr(player, "palm_id"):
        palm = d.xpos[player.palm_id].copy()
    # Same grasp and controller setpoints. Knock out only the selected motors
    # after preloading. No motion commands or bow/string contact during the test.
    if disable == "open":
        d.ctrl[player.grip_control] = getattr(player, "opening", -0.04)
    elif disable:
        ids = [
            j
            for j, (joint, _) in enumerate(m.actuator_trnid)
            if m.joint(joint).name.startswith(disable)
        ]
        if not ids:
            raise RuntimeError("No such actuator group")
        m.actuator_biasprm[ids] = 0
        m.actuator_gainprm[ids] = 0
    mj.mj_step(m, d, nstep=120)
    if d.qfrc_applied[:6].any() or d.xfrc_applied.any():
        raise RuntimeError("Non-contact bow input")
    delta = d.qpos[:3] - origin
    pads = set()
    for pair in d.contact.geom.tolist():
        kind, finger, _ = player.pairs[tuple(sorted(pair))]
        if kind == "grip":
            pads.add(finger)
    report = dict(
        displacement_mm=float(1000 * np.linalg.norm(delta)),
        fall_mm=float(1000 * np.dot(m.opt.gravity, delta) / 9.81),
        pads_in_contact=len(pads),
    )
    if hasattr(player, "palm_id"):
        # Align the Cartesian measurement with the integrated bow state.
        mj.mj_kinematics(m, d)
        report["palm_displacement_mm"] = float(
            1000 * np.linalg.norm(d.xpos[player.palm_id] - palm)
        )
    return report


def pickup_audit():
    """Repeat from exactly the same lifted state. Never share the modified motor model."""
    from monobow.pickup import PickupBow

    rig = PickupBow()
    mj.mj_kinematics(rig.m, rig.d)
    groups = {
        "held": None,
        "open_hand": "open",
        "fingers_off": "right_",
        "wrist_off": "bow_wrist_",
        "elbow_off": "bow_elbow",
        "shoulder_off": "bow_shoulder_",
        "left_wrist_off": "neck_wrist_",
        "left_elbow_off": "neck_elbow",
        "left_shoulder_off": "neck_shoulder_",
    }
    return {
        "duration_ms": 30,
        **{k: intervention(v, deepcopy(rig)) for k, v in groups.items()},
    }


def audit():
    return dict(
        duration_ms=30,
        held=intervention(None),
        open_hand=intervention("open"),
        fingers_off=intervention("right_"),
        wrist_off=intervention("bow_wrist_"),
        elbow_off=intervention("bow_elbow"),
        shoulder_off=intervention("bow_shoulder_"),
    )


def contact_review(run):
    """Read every 1 kHz sample, including changes too short for viewer playback."""
    result = json.loads((run / "lesson.json").read_text(encoding="utf8"))
    if not result["passed"] or not result.get("free_safety"):
        raise ValueError("Expected a certified free-bow run")
    with np.load(run / "performance.npz") as f:
        trace = f["trace"]
    ends = np.cumsum([round(HZ * n["duration"]) for n in result["notes"]])
    if len(trace) != ends[-1] or not np.isfinite(trace).all():
        raise ValueError("Incomplete performance")
    loads = trace[:, START + 10 : START + 15]
    drift = np.linalg.norm(trace[:, START + 15 : START + 18], axis=1)
    if (
        np.any(
            loads.max(axis=0) > np.array(result["grip_safety"]["peak_digit_N"]) + 1e-10
        )
        or abs(drift.max() - result["grip_safety"]["max_mount_drift_m"]) > 1e-10
    ):
        raise ValueError("Inconsistent grip recording")
    if np.any(loads[:, 4] <= 0) or np.any(loads[:, :4].sum(axis=1) <= 0):
        raise ValueError("Loss of thumb opposition")

    def event(i):
        return dict(note=int(ends.searchsorted(i, side="right")) + 1, sample=int(i))

    incomplete = np.flatnonzero(np.any(loads <= 0, axis=1))
    return dict(
        hz=HZ,
        samples=len(loads),
        all_five_loaded=len(loads) - len(incomplete),
        partial_load=[dict(**event(i), loads_N=loads[i].tolist()) for i in incomplete],
        peak_slip=dict(**event(drift.argmax()), mm=float(drift.max() * 1000)),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--run", type=Path, help="Also check all performance samples")
    cli.add_argument("--out", type=Path, help="Save the report as JSON")
    cli.add_argument(
        "--pickup", action="store_true", help="Test both arms following rack pickup"
    )
    args = cli.parse_args()
    data = pickup_audit() if args.pickup else audit()
    if args.run:
        data["contacts"] = contact_review(args.run)
    if args.out:
        write(args.out, data)
    print(json.dumps(data, indent=2))
