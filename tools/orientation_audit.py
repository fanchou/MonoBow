"""Check the directed depth estimate separately from physical acquisition."""

import argparse
import json
from pathlib import Path

import numpy as np

from monobow.acquire import SPAN
from monobow.depth import FROG_TOP, NotFound, locate_oriented
from monobow.orient import PIVOT, OrientedBow, rehearse
from monobow.seek import Miss, Skill
from monobow.train import write


class Observation(Exception):
    """Stop immediately after scanning. No arm drive or integration."""


class Scanner(OrientedBow):
    def scan(self, sensor):
        raise Observation(locate_oriented(sensor))


def error(result, degrees, offset):
    delta = np.array(result.center) - PIVOT - offset - [0, 0, FROG_TOP]
    return dict(
        heading_error_deg=abs(
            float((np.rad2deg(result.yaw) - degrees + 180) % 360 - 180)
        ),
        center_error_mm=float(1000 * np.linalg.norm(delta)),
    )


def check(profile, seed=10):
    skill = Skill(**profile["skill"])
    rng = np.random.default_rng(seed)
    scans = []
    for degrees in range(-180, 180, 5):
        offset = rng.uniform(-SPAN, SPAN)
        try:
            Scanner(offset, skill, rack_yaw=np.deg2rad(degrees))
        except Observation as exc:
            scan = error(exc.args[0], degrees, offset)
            scans.append(dict(degrees=degrees, offset=offset.tolist(), **scan))
        else:
            raise AssertionError("Expected a depth-only trial")
    print("scans", len(scans), flush=True)
    cases = [(float(angle), np.zeros(3)) for angle in (-35, -30, -15, 0, 15, 30, 35)]
    for _ in range(12):
        cases.append((float(rng.uniform(-30, 30)), rng.uniform(-SPAN, SPAN)))
    tests = []
    for angle, offset in cases:
        row = dict(degrees=angle, offset=offset.tolist())
        try:
            rig, failures = rehearse(offset, skill, np.deg2rad(angle))
            row.update(
                error(rig.found, angle, offset),
                passed=True,
                failed_trials=failures,
                squeeze=rig.skill.squeeze,
                seconds=rig.prepare_steps * rig.m.opt.timestep,
                posture=rig.preparation()["posture"],
                feasible=sum("cost" in r for r in rig.options),
                peak_N=rig.load_peak,
                minimum_N=rig.air_min,
                drift_mm=rig.air_drift * 1000,
            )
        except (Miss, NotFound) as exc:
            row.update(passed=False, error=str(exc))
        tests.append(row)
        print(round(angle, 3), row.get("error", "ok"), flush=True)
    return dict(seed=seed, skill=profile["skill"], scans=scans, tests=tests)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("profile", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    report = check(json.loads(args.profile.read_text(encoding="utf8")))
    write(args.out, report)
    if not all(r["passed"] for r in report["tests"]) or not all(
        r["heading_error_deg"] < 0.01 and r["center_error_mm"] < 0.01
        for r in report["scans"] + report["tests"]
    ):
        raise SystemExit("Orientation audit failed")
