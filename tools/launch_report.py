"""Regrade the unbroken PCM and independently replay the micro- and macro-actions."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.stats import binomtest

from monobow.continuation import performer
from monobow.decay import Decay
from monobow.listener import GATES
from monobow.string import SR
from tools.decay_report import Review, changes, summary
from tools.decay_trial import CONFIRM
from tools.fundamental_fit import BASE, NOTES, sha, store
from tools.launch_fit import MODEL, fit
from tools.launch_trial import BLOCK, MODES, freeze
from tools.qualification import examine

REPORT = BASE / "launch-evaluation.json"


def transitions(rows):
    """One fixed denominator. Nominal changes of at least 20 mN in the control."""
    loads = [r["bow"]["stroke"]["load"] for r in rows]
    return [
        i + 1
        for i in range(1, len(rows))
        if abs(loads[i] - loads[i - 1]) >= 0.020 - 1e-12
    ]


def prefix(left, right):
    for i, (a, b) in enumerate(zip(left, right, strict=True), 1):
        origin, info = a["phrase"].copy(), b["phrase"].copy()
        old = origin.pop("launch", {})
        record = info.pop("launch", {})
        if a["entry"] != b["entry"] or origin != info:
            raise ValueError("Different history before the first change")
        if old.get("spec") != record.get("spec"):
            if a["bow"] == b["bow"]:
                raise ValueError("Unexecuted launch")
            return i
        if dict(a, phrase=origin) != dict(b, phrase=info):
            raise ValueError("Unannounced intervention")
    return None


class Replay(Review):
    def __init__(self, model):
        super().__init__(True, True)
        self.model = json.loads(model.read_bytes())
        self.digest = sha(model)
        self.controller = Decay(self.model["decay"])

    def launch_player(self, phrase, scan, swivel):
        if "launch" in self.model:
            return performer(phrase, self.model, scan, swivel)
        return None

    def finish(self, result, history):
        super().finish(result, history)
        result["launch_diagnostics"] = history["launch_diagnostics"]
        result["launches"] = [
            dict(note=i, **d["launch"])
            for i, d in enumerate(history["decisions"], 1)
            if "launch" in d
        ]
        result["altered"] = [q["note"] for q in result["launches"] if q["spec"]]
        result.pop("decisions")
        result.pop("checks")


def compare(a, b, left, right, paths, *, clock=None):
    """Compare two arms that have each passed independent command replay."""
    if any(
        a.get(k) != b.get(k)
        for k in (
            "world",
            "pickup",
            "probes",
            "scan",
            "postures",
            "decisions",
            "changes",
        )
    ):
        raise ValueError("Different fixture or calibration")
    if not left["completed"] or not right["completed"]:
        if left != right:
            raise ValueError("Different pickup outcomes")
        return {}
    if clock is None:
        first, ms = prefix(a["rows"], b["rows"]), 0
    else:
        first, ms = clock(a["rows"], b["rows"])
    stop = first - 1 if first else len(NOTES)
    samples = round((sum(n.duration for n in NOTES[:stop]) + (ms or 0) / 1000) * SR)
    x, y = [wavfile.read(p.with_suffix(".wav"))[1] for p in paths]
    if not np.array_equal(x[:samples], y[:samples]):
        raise ValueError("Different sound before first change")
    delta = max(
        abs(xa["x_end"] - xb["x_end"])
        for xa, xb in zip(a["rows"], b["rows"], strict=True)
    )
    if delta > 1e-9:
        raise ValueError("Changed integrated bow travel")
    diff = changes(left, right)
    return dict(
        first=first,
        **({"ms": ms} if clock is not None else {}),
        prefix_samples=samples,
        max_travel_delta_m=delta,
        change=diff,
        after_pressure=transitions(a["rows"]),
    )


def pair(seed, root, *, models=(CONFIRM, MODEL), modes=MODES, review=Replay):
    paths = [root / m / f"{seed}.json" for m in modes]
    a, b = (json.loads(p.read_bytes()) for p in paths)
    result = dict(seed=seed)
    for name, model in zip(modes, models, strict=True):
        result[name] = examine(seed, root / name, review=review(model))
    left, right = [result[m] for m in modes]
    result.update(compare(a, b, left, right, paths))
    return result


def totals(cases, modes=MODES):
    before, after = modes
    paired = [c for c in cases if "change" in c]
    out = {name: summary(cases, name) for name in modes}
    for name in modes:
        stats = out[name]
        trials = [c[name] for c in paired]
        fixed = [c[name]["early"][i - 1] for c in paired for i in c["after_pressure"]]
        stats.update(
            after_pressure=dict(
                notes=len(fixed),
                windows=sum(q["windows"] for q in fixed),
                weak=sum(q["low"] for q in fixed),
                drops=sum(q["drop"] for q in fixed),
                missed=sum(
                    str(i) in c[name]["failed"]
                    for c in paired
                    for i in c["after_pressure"]
                ),
            ),
            launch_count=sum(len(t["altered"]) for t in trials),
            blocked=sum(z["blocked"] for t in trials for z in t["launches"]),
            touched=sum(bool(t["altered"]) for t in trials),
            ablations={
                k: sum(len(t["launch_diagnostics"][k]) for t in trials)
                for k in ("no_audio", "no_touch", "one_previous")
            },
        )
    diff = [c[after]["accepted"] - c[before]["accepted"] for c in paired]
    improved, worse = sum(x > 0 for x in diff), sum(x < 0 for x in diff)
    out.update(
        paired=len(diff),
        improved=improved,
        tied=diff.count(0),
        worse=worse,
        sign_test_p=binomtest(improved, improved + worse).pvalue
        if improved + worse
        else 1.0,
        change={
            k: sum(len(c["change"][k]) for c in paired)
            for k in ("recovered", "regressed", "new_isolated", "separated")
        },
        new_perfect=[
            c["seed"] for c in paired if c[after]["passed"] and not c[before]["passed"]
        ],
        lost_perfect=[
            c["seed"] for c in paired if c[before]["passed"] and not c[after]["passed"]
        ],
    )
    return out


def report(root, jobs):
    if fit() != json.loads(MODEL.read_bytes()):
        raise ValueError("Cannot reconstruct frozen model")
    manifests = {}
    for mode, model in zip(MODES, (CONFIRM, MODEL), strict=True):
        frozen = json.loads((root / mode / "frozen.json").read_bytes())
        if frozen != freeze(model):
            raise ValueError("Data are from a different qualification block")
        manifests[mode] = frozen
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(partial(pair, root=root), BLOCK))
    return dict(
        format="monobow.launch-evaluation/1",
        gate=GATES,
        control=sha(CONFIRM),
        policy=sha(MODEL),
        frozen=manifests,
        notes=[dict(name=n.name, bar=n.bar, duration=n.duration) for n in NOTES],
        totals=totals(results),
        cases=results,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--report", type=Path, default=REPORT)
    p.add_argument("--jobs", type=int, default=10)
    a = p.parse_args()
    data = report(a.root, a.jobs)
    store(a.report, data)
    print(json.dumps(data["totals"], indent=2))
