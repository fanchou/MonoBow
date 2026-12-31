"""Replay the same actions three times, ablating one timing decision per control."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np

from monobow.ensemble import verify
from monobow.phrasing import gesture
from monobow.physics import HZ
from monobow.train import write


def metrics(plan, folder):
    with np.load(folder / "performance.npz") as f:
        palm = f["trace"][:, 35]
    take = json.loads((folder / "take.json").read_text(encoding="utf8"))
    reports = take["reports"]
    starts = np.cumsum([0] + [round(g.duration * HZ) for g in plan[:-1]])
    errors = [
        abs(palm[t + round(0.05 * HZ)] - g.shift) * 1000
        for t, g in zip(starts, plan, strict=True)
        if g.lead
    ]
    return dict(
        passed=sum(r["passed"] for r in reports),
        missed=[i + 1 for i, r in enumerate(reports) if not r["passed"]],
        hits=sum(r["hits"] for r in reports),
        frames=sum(r["frames"] for r in reports),
        shifts=len(errors),
        mean_palm_error_mm_50ms=float(np.mean(errors)) if errors else None,
        peak_palm_speed_m_s=float(np.max(abs(np.diff(palm))) * HZ),
    )


def compare(take, out):
    out.mkdir(parents=True, exist_ok=False)
    plan = [gesture(g) for g in take["actions"]]
    results = {}
    for key, change in [
        ("full", {}),
        ("no_transfer", {"transfer": 0}),
        ("no_lead", {"lead": 0}),
    ]:
        folder = out / key
        folder.mkdir()
        verify(folder, take, [replace(g, **change) for g in plan])
        # Measure the very same boundaries even with pre-positioning disabled.
        results[key] = metrics(plan, folder)
    write(out / "controls.json", results)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("take", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    print(
        json.dumps(
            compare(json.loads(args.take.read_text(encoding="utf8")), args.out),
            indent=2,
        )
    )
