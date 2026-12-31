"""Compare original training reports, studio timing, mixed audio and optional mesh audit."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from monobow.studio import MODES, montage, reasons  # noqa: E402


def verify(folder, mode, trials, geometry=None):
    edit, pcm = montage(folder, mode=mode)
    rows = edit["takes"]
    fps, sr = edit["fps"], edit["sr"]
    expected = []
    for trial in trials:
        reports = trial["rows"]
        results = [r["audio"]["passed"] for r in reports]
        if all(results) != trial["passed"]:
            raise ValueError(f"Inconsistent training report at trial {trial['id']}")
        if mode == "bows":
            expected.extend((r["key"], r["audio"]["passed"]) for r in reports)
        elif mode == "standard":
            expected.append((reports[0]["key"], results[0]))
        else:
            worst = min(
                reports, key=lambda r: (r["audio"]["passed"], r["audio"]["score"])
            )
            expected.append((worst["key"], trial["passed"]))
    cursor = 0
    strikes = {}
    for row, (key, passed) in zip(rows, expected, strict=True):
        e = row["event"]
        if (
            key != row["key"]
            or row["audio"]["passed"] != passed
            or bool(reasons(row["audio"])) == passed
        ):
            raise ValueError(f"Unexpected listening decision for {key}")
        if row["start"] != cursor or e["verdict"] != round(row["stop"] * fps):
            raise ValueError(f"Broken timeline before {key}")
        cursor = row["end"]
        start, stop = (round(row[k] * sr) for k in ("stop", "end"))
        if passed:
            if (
                "impact" in e
                or "wind" in e
                or "confirm" not in e
                or pcm[start:stop].any()
            ):
                raise ValueError(
                    f"Unexpected reaction after successful recording {key}"
                )
        else:
            if (
                not e["verdict"] < e["look"] < e["wind"] < e["impact"] < e["ready"]
                or "confirm" in e
            ):
                raise ValueError(f"Wrong order of events for {key}")
            hit = round(e["impact"] * sr / fps)
            if pcm[start : round(e["wind"] * sr / fps)].any():
                raise ValueError(f"Early sound for {key}")
            if (
                min(
                    np.abs(pcm[i : i + sr // 50]).max()
                    for i in (hit - round(0.045 * sr), hit)
                )
                < 1000
            ):
                raise ValueError(f"Missing snap or shoulder sound for {key}")
            strikes[key] = e["impact"]
    if cursor != edit["duration"] or round(cursor * sr) != len(pcm):
        raise ValueError("Timeline and mix differ")
    if geometry is not None and (
        geometry["errors"] or geometry["touches"] != list(strikes.values())
    ):
        raise ValueError("Rendered contacts differ from measured failures")
    return dict(
        played=len(rows),
        passed=len(rows) - len(strikes),
        strikes=len(strikes),
        seconds=cursor,
        fps=fps,
        impact_frames=strikes,
    )


def audit(folder, geometry=None):
    run = json.loads((folder / "training.json").read_text(encoding="utf8"))
    result = dict(seed=run["seed"], trials=len(run["trials"]))
    for mode in MODES:
        result[mode] = verify(
            folder, mode, run["trials"], geometry if mode == "bows" else None
        )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--geometry", type=Path, help="Check the full per-bow mesh report"
    )
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = audit(
        args.folder, json.loads(args.geometry.read_text()) if args.geometry else None
    )
    output = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.write_text(output, encoding="utf8")
    print(output, end="")
