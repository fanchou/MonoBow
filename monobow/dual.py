"""Learn the unmarked Ode with coupled arms and controlled bow landings."""

import argparse
from pathlib import Path

import numpy as np

from .arms import DualViolin, SoftViolin
from .build import b64, page
from .hand import SUBSTEPS
from .melody import replay
from .physics import HZ
from .solo import train


def export(out, result, media):
    """Attach every final bow-force sample without expanding the JSON arrays."""
    if not result["passed"]:
        raise ValueError("Uncertified take. Review lesson.json.")
    data = replay(result, media, packed="peak_step" in result["arm_safety"])
    if "peak_step" in result["arm_safety"]:
        with np.load(out / "performance.npz") as recording:
            force = recording["trace"][
                :, SoftViolin.bow_samples : SoftViolin.bow_samples + SUBSTEPS
            ].reshape(-1)
        safety = result["arm_safety"]
        if (
            len(force) != result["safety"]["substeps"]
            or force.max() != safety["peak_bow_N"]
            or force.argmax() != safety["peak_step"]
        ):
            raise ValueError("Mismatched bow force trace")
        offset = 0
        for row in data["rows"]:
            if row["run"]:
                stop = offset + round(row["bow"]["duration"] * HZ * SUBSTEPS)
                row["bowForce"] = b64(force[offset:stop].astype("<f4"))
                offset = stop
        if offset != len(force):
            raise ValueError("Incomplete bow force recording")
    name = "MonoBow-Grip.html" if result.get("grip_safety") else "MonoBow-Dual.html"
    if result.get("free_safety"):
        name = "MonoBow-Free.html"
    if result.get("pad_safety"):
        name = "MonoBow-Steady.html"
    if result.get("pickup"):
        name = "MonoBow-Pickup.html"
    if result.get("pickup", {}).get("search"):
        name = (
            "MonoBow-Orient.html"
            if "rack_yaw" in result["pickup"]
            else "MonoBow-Seek.html"
        )
    if "rack_seed" in result.get("pickup", {}):
        name = "MonoBow-Recital.html"
    (out / name).write_text(page(data, melody=True), encoding="utf8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--seed", type=int, default=17)
    cli.add_argument(
        "--legacy", action="store_true", help="Use the original dual-arm controller"
    )
    args = cli.parse_args()
    factory = DualViolin if args.legacy else SoftViolin
    result, media = train(args.out, seed=args.seed, factory=factory)
    if not result["passed"]:
        raise SystemExit("Uncertified take. Review lesson.json.")
    print(result["safety"], flush=True)
    export(args.out, result, media)
