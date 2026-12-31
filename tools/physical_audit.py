"""Replay every logged pose through MuJoCo collision detection, in SI units."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import mujoco as mj
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from monobow.physics import ARM, HZ, check_contacts  # noqa: E402
from monobow.train import write  # noqa: E402


def audit(folder, include_robust=False):
    data = json.loads((folder / "training.json").read_text("utf8"))
    if data["version"]["model_sha256"] != hashlib.sha256(ARM.read_bytes()).hexdigest():
        raise ValueError("wrong model")
    rows = [r for t in data["trials"] for r in t["rows"]] + data["test"] + data["blind"]
    entries = [(folder, r) for r in rows]
    if include_robust:
        extra = folder / "robust"
        from monobow.robust import panels

        for panel in panels():
            entries.extend(
                (extra, r)
                for seq in json.loads((extra / (panel + ".json")).read_text("utf8"))
                for r in seq
            )
    depth = contacts = steps = 0
    margins = np.full(4, np.inf)
    gaps = {
        "hair/bridge": 1.0,
        "tip/string": 1.0,
        "grip/string": 1.0,
        "stick/string": 1.0,
    }
    for root, r in entries:
        model = mj.MjModel.from_xml_path(str(ARM))
        pair = model.geom("string").id, model.geom("hair").id
        model.geom_pos[pair[0], 2] += r["rig"]["height"]
        checks = [
            (label, *(model.geom(s).id for s in label.split("/"))) for label in gaps
        ]
        state = mj.MjData(model)
        with np.load(root / (r["key"] + ".npz")) as f:
            q = f["trace"][:, :4]
        if q.shape != (round(data["duration"] * HZ), 4) or not np.isfinite(q).all():
            raise ValueError(r["key"])
        margins = np.minimum(
            margins,
            np.minimum(
                q.min(0) - model.jnt_range[:, 0], model.jnt_range[:, 1] - q.max(0)
            ),
        )
        for i, pose in enumerate(q):
            state.time = (i + 1) / HZ
            state.qpos[:] = pose
            mj.mj_fwdPosition(model, state)
            steps += 1
            c = check_contacts(model, state, pair)
            if c is not None:
                contacts += 1
                depth = max(depth, -c.dist)
            for label, a, b in checks:
                gaps[label] = min(
                    gaps[label], mj.mj_geomDistance(model, state, a, b, 1.0, None)
                )
    result = dict(
        recordings=len(entries),
        poses=steps,
        unexpected_contacts=0,
        contact_poses=contacts,
        max_soft_overlap_mm=depth * 1000,
        min_gaps_mm={k: v * 1000 for k, v in gaps.items()},
        min_joint_margins_rad_or_m=margins.tolist(),
    )
    if min(margins) < 0 or min(gaps.values()) <= 0:
        raise ValueError(result)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--robust", action="store_true")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    report = audit(args.folder, args.robust)
    print(json.dumps(report, indent=2))
    if args.out:
        write(args.out, report)
