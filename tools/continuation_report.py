"""Verify each trajectory once and compare all pairs on the same scenes."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import combinations
from pathlib import Path

from monobow.listener import GATES, HOP_MS
from tools.continuation_fit import MODEL, fit
from tools.continuation_trial import BLOCK, MODELS, MODES, snapshot
from tools.fundamental_fit import BASE, NOTES, store
from tools.launch_report import Replay, compare, totals, transitions
from tools.qualification import examine

REPORT = BASE / "continuation-evaluation.json"
FORMAT = "monobow.continuation-evaluation/1"
PAIRS = tuple(combinations(MODES, 2))


def transient(track, duration):
    """Describe early threshold crossings on unrounded scored frames."""
    start, stop, release = (
        (0.22, 0.38, 0.38) if duration < 1 else (0.30, 0.50, duration - 0.20)
    )
    t = track[:, 0]
    weak = track[:, 4] < GATES["fundamental_min"]
    early = [j for j, time in enumerate(t) if start <= time < stop]
    brief = persistent = 0
    for j in early:
        if not j or not weak[j] or weak[j - 1]:
            continue
        k = j + 1
        while k < len(t) and t[k] <= release and weak[k]:
            k += 1
        if k < len(t) and t[k] <= release and (k - j) * HOP_MS <= 120:
            brief += 1
        else:
            persistent += 1
    return dict(weak_entry=bool(weak[early[0]]), brief=brief, persistent=persistent)


class Review(Replay):
    def __init__(self, model):
        super().__init__(model)
        self.rows = []

    def record(self, i, row, checks, wave):
        track = super().record(i, row, checks, wave)
        extra = transient(track, NOTES[i].duration)
        if self.windows[-1]["drop"] != bool(extra["brief"] + extra["persistent"]):
            raise ValueError("Early decay intervals disagree with the existing count")
        self.windows[-1].update(extra)
        self.rows.append(row)
        return track

    def finish(self, result, history):
        super().finish(result, history)
        result["own_pressure"] = transitions(self.rows)
        result["continuation_diagnostics"] = history["continuation_diagnostics"]
        result["continued"] = [q["note"] for q in result["launches"] if "previous" in q]


def assess(seed, root, models=MODELS, review=Review, *, compare_fn=compare):
    paths = {m: root / m / f"{seed}.json" for m in models}
    original = {m: json.loads(f.read_bytes()) for m, f in paths.items()}
    result = dict(seed=seed, pairs={})
    for m, model in models.items():
        result[m] = examine(seed, root / m, review=review(model))
    for a, b in combinations(models, 2):
        result["pairs"][f"{a}-{b}"] = compare_fn(
            original[a], original[b], result[a], result[b], [paths[a], paths[b]]
        )
    return result


def comparison(cases, modes):
    key = "-".join(modes)
    return [
        dict(seed=c["seed"], **{m: c[m] for m in modes}, **c["pairs"][key])
        for c in cases
    ]


def preservation(cases, modes):
    """Separate all previously accepted notes from the notes being recovered."""
    result = {
        key: dict(
            previous=0, kept=0, added_weak=0, removed_weak=0, new_drop=0, removed_drop=0
        )
        for key in ("all", "fixed")
    }
    for c in cases:
        a, b = [c[m] for m in modes]
        if not a["completed"] or not b["completed"]:
            continue
        fixed = set(c["after_pressure"])
        for j, (x, y) in enumerate(zip(a["early"], b["early"], strict=True), 1):
            if str(j) in a["failed"]:
                continue
            for key, tally in result.items():
                if key == "fixed" and j not in fixed:
                    continue
                tally["previous"] += 1
                tally["kept"] += str(j) not in b["failed"]
                tally["added_weak"] += max(0, y["low"] - x["low"])
                tally["removed_weak"] += max(0, x["low"] - y["low"])
                tally["new_drop"] += y["drop"] and not x["drop"]
                tally["removed_drop"] += x["drop"] and not y["drop"]
    return result


def pressure_profile(cases, mode, fixed):
    selected = [
        c[mode]["early"][i - 1]
        for c in cases
        if c[mode]["completed"]
        for i in (c["after_pressure"] if fixed else c[mode]["own_pressure"])
    ]
    return dict(
        notes=len(selected),
        **{
            key: sum(q[key] for q in selected)
            for key in ("windows", "low", "drop", "weak_entry", "brief", "persistent")
        },
    )


def summarize(cases, modes=MODES):
    results = {}
    for pair in combinations(modes, 2):
        subset = comparison(cases, pair)
        results["-".join(pair)] = dict(
            totals(subset, pair),
            preservation=preservation(subset, pair),
            decay={
                m: dict(
                    fixed=pressure_profile(subset, m, True),
                    actual=pressure_profile(subset, m, False),
                )
                for m in pair
            },
        )
    return results


def effects(cases, mode):
    complete = [c[mode] for c in cases if c[mode]["completed"]]
    visits = [q for c in complete for q in c["launches"] if "previous" in q]
    return dict(
        scenes=sum(bool(c["continued"]) for c in complete),
        interventions=len(visits),
        withdrawals=sum(q["reason"] == "withdraw" for q in visits),
        changed={
            k: sum(len(c["continuation_diagnostics"][k]) for c in complete)
            for k in ("no_audio", "no_touch", "one_previous")
        },
        by_position={
            str(i): sum(i in c["continued"] for c in complete)
            for i in range(1, len(NOTES) + 1)
            if any(i in c["continued"] for c in complete)
        },
    )


def verify(data, block=BLOCK, models=MODELS, version=FORMAT):
    cases = data["cases"]
    if (
        data["format"] != version
        or data["gate"] != GATES
        or tuple(c["seed"] for c in cases) != block
        or data["totals"] != summarize(cases, models)
        or data["effects"] != effects(cases, tuple(models)[-1])
        or data["notes"]
        != [dict(name=n.name, bar=n.bar, duration=n.duration) for n in NOTES]
    ):
        raise ValueError("Inconsistent qualification summary")
    from tools.fundamental_fit import sha

    for name, path in models.items():
        frozen = data["frozen"][name]
        if (
            frozen["policy"] != sha(path)
            or tuple(frozen["seeds"]) != block
            or set(json.loads(path.read_bytes())["development"]).intersection(block)
        ):
            raise ValueError("Unmatched frozen policy")
        for case in cases:
            t = case[name]
            if t["completed"] and (
                (t["played"], t["links"], t["windows"]) != (94, 93, 2546)
                or t["passed"] != (t["accepted"] == len(NOTES) and not t["error"])
            ):
                raise ValueError("Invalid full performance")
            if not t["completed"] and (t["passed"] or t["played"] or not t["error"]):
                raise ValueError("Invalid pickup rejection")


def campaign(
    root, jobs, models, block, snapshot, version, review=Review, *, compare_fn=compare
):
    """Accept only unchanged executables, controllers and complete paired blocks."""
    manifests = {}
    for mode, model in models.items():
        frozen = json.loads((root / mode / "frozen.json").read_bytes())
        if frozen != snapshot(model):
            raise ValueError("Controller or roster changed")
        manifests[mode] = frozen
    task = partial(
        assess, root=root, models=models, review=review, compare_fn=compare_fn
    )
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        cases = list(pool.map(task, block))
    data = dict(
        format=version,
        gate=GATES,
        frozen=manifests,
        notes=[dict(name=n.name, bar=n.bar, duration=n.duration) for n in NOTES],
        cases=cases,
        totals=summarize(cases, models),
        effects=effects(cases, tuple(models)[-1]),
    )
    verify(data, block, models, version)
    return data


def report(root, jobs):
    if fit() != json.loads(MODEL.read_bytes()):
        raise ValueError("Controller cannot be rebuilt")
    return campaign(root, jobs, MODELS, BLOCK, snapshot, FORMAT)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument("--report", type=Path, default=REPORT)
    a = p.parse_args()
    result = report(a.root, a.jobs)
    store(a.report, result)
    print(json.dumps(result["totals"], indent=2))
    print(result["effects"])
