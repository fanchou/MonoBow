"""Reconstruct a paired block and attribute changes to the new contact decisions."""

import argparse
import json
from collections import Counter
from pathlib import Path

from tools import continuation_report
from tools.fundamental_fit import BASE, NOTES, store
from tools.response_fit import MODEL, fit
from tools.response_trial import BLOCK, MODELS, snapshot

REPORT = BASE / "response-evaluation.json"
FORMAT = "monobow.response-evaluation/1"


def positions(row, reason="response"):
    return [q["note"] for q in row["launches"] if q["reason"] == reason]


def diagnostics(row, played):
    """Only count ablations which change a command the robot actually issued."""
    return {
        k: sorted(set(played).intersection(v))
        for k, v in row["launch_diagnostics"].items()
    }


def reserve(track, duration):
    """Unrounded minima for diagnosis, disjoint from all acceptance decisions."""
    start, stop, end = (
        (0.22, 0.38, 0.38) if duration < 1 else (0.30, 0.50, duration - 0.20)
    )
    t, f = track[:, 0], track[:, 4]
    return dict(
        minimum=float(f[(t >= start) & (t <= end)].min()),
        early_minimum=float(f[(t >= start) & (t < stop)].min()),
    )


def profile(cases, mode):
    points = [
        (q, str(j) not in c[mode]["failed"])
        for c in cases
        if c[mode]["completed"]
        for j, q in enumerate(c[mode]["reserve"], 1)
    ]
    return dict(
        notes=len(points),
        low_margin=sum(q["minimum"] < 0.45 for q, _ in points),
        early_low_margin=sum(q["early_minimum"] < 0.45 for q, _ in points),
        accepted_low_margin=sum(ok and q["minimum"] < 0.45 for q, ok in points),
    )


class Review(continuation_report.Review):
    def __init__(self, model):
        super().__init__(model)
        self.reserve = []

    def record(self, i, row, checks, wave):
        track = super().record(i, row, checks, wave)
        self.reserve.append(reserve(track, NOTES[i].duration))
        return track

    def finish(self, result, history):
        super().finish(result, history)
        result["reserve"] = self.reserve
        result["level_std"] = [r["audio"]["sigma"] for r in self.rows]
        result["responses"] = positions(result)
        result["response_diagnostics"] = diagnostics(result, result["responses"])


def effects(cases, mode="response"):
    completed = [c[mode] for c in cases if c[mode]["completed"]]
    actions = [q for r in completed for q in r["launches"] if q["reason"] == "response"]
    counts = Counter(q["note"] for q in actions)
    return dict(
        scenes=sum(bool(r["responses"]) for r in completed),
        interventions=len(actions),
        changed={
            k: sum(len(r["response_diagnostics"][k]) for r in completed)
            for k in ("no_audio", "no_touch", "one_previous")
        },
        positions={
            str(j): dict(
                visits=counts[j],
                variants=len({tuple(q["spec"]) for q in actions if q["note"] == j}),
            )
            for j in sorted(counts)
        },
    )


def proximity(cases, parent="continuation", mode="response", field="responses"):
    """Separate current, protected and later notes without assuming causality."""
    result = {
        k: dict(notes=0, recovered=0, regressed=0, new_isolated=0)
        for k in ("untouched", "current", "successors", "later")
    }
    for c in cases:
        row = c[mode]
        if not row["completed"] or not c[parent]["completed"]:
            continue
        change = c["pairs"][f"{parent}-{mode}"]["change"]
        latest = None
        for j in range(1, len(NOTES) + 1):
            if j in row[field]:
                latest = j
            if latest is None:
                group = "untouched"
            elif j == latest:
                group = "current"
            elif j - latest <= 2:
                group = "successors"
            else:
                group = "later"
            bucket = result[group]
            bucket["notes"] += 1
            for event in ("recovered", "regressed", "new_isolated"):
                if j in change[event]:
                    if latest is None:
                        raise ValueError("Different outcomes before any response")
                    bucket[event] += 1
    return result


def verify(data, block=BLOCK, models=MODELS, version=FORMAT):
    continuation_report.verify(data, block, models, version)
    if data["proximity"] != proximity(data["cases"], *tuple(models)[-2:]):
        raise ValueError("Inconsistent note distances")
    if data["reserve"] != {m: profile(data["cases"], m) for m in models}:
        raise ValueError("Inconsistent diagnostic margins")
    for c in data["cases"]:
        for name in models:
            row = c[name]
            if not row["completed"]:
                continue
            if len(row["reserve"]) != len(NOTES) or any(
                not 0 <= q["minimum"] <= q["early_minimum"] <= 1
                or (q["early_minimum"] < data["gate"]["fundamental_min"])
                != bool(e["low"])
                for q, e in zip(row["reserve"], row["early"], strict=True)
            ):
                raise ValueError("Unmatched sustain margins")
            if len(row["level_std"]) != len(NOTES) or any(
                not 0 <= sd < float("inf")
                or (sd > data["gate"]["level_std_max"] and str(j) not in row["failed"])
                for j, sd in enumerate(row["level_std"], 1)
            ):
                raise ValueError("Unmatched level variation")
            visits = positions(row)
            if row["responses"] != visits or row["response_diagnostics"] != diagnostics(
                row, visits
            ):
                raise ValueError("Unmatched response decisions")
    if data["response_effects"] != effects(data["cases"], tuple(models)[-1]):
        raise ValueError("Unmatched response totals")


def report(root, jobs):
    if fit() != json.loads(MODEL.read_bytes()):
        raise ValueError("Response selection has changed")
    data = continuation_report.campaign(
        root, jobs, MODELS, BLOCK, snapshot, FORMAT, Review
    )
    data["reserve"] = {m: profile(data["cases"], m) for m in MODELS}
    data["response_effects"] = effects(data["cases"])
    data["proximity"] = proximity(data["cases"])
    verify(data)
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=12)
    p.add_argument("--report", type=Path, default=REPORT)
    args = p.parse_args()
    result = report(args.root, args.jobs)
    store(args.report, result)
    print(json.dumps(result["totals"], indent=2))
    print(result["effects"])
    print(result["response_effects"])
