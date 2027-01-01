"""Audit complete qualification blocks and distinguish new errors from split clusters."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.decay import Decay
from monobow.listener import GATES
from monobow.ode import grade
from monobow.phrase import signals
from monobow.string import SR
from monobow.sustain import PULSES
from tools.adaptation_report import combined, compare
from tools.decay_trial import BLOCKS, CONFIRM, MODEL, confirmation, confirmed, roster
from tools.fundamental_fit import BASE, NOTES, sha, store
from tools.qualification import examine
from tools.recovery_fit import REVISED


def early(track, duration):
    """First 200 ms of scored sustain, truncated at the last scored frame."""
    start, end = (0.22, 0.38) if duration < 1 else (0.30, 0.50)
    t = track[:, 0]
    weak = track[:, 4] < GATES["fundamental_min"]
    scored = (t >= start) & (t < end)
    # A crossing from the previous frame is distinct from never locking on.
    return dict(
        low=int(sum(weak & scored)),
        windows=int(sum(scored)),
        drop=bool(np.any(scored[1:] & weak[1:] & ~weak[:-1])),
    )


def prefix(left, right):
    for i, (x, y) in enumerate(zip(left, right, strict=True), 1):
        if x["bow"] != y["bow"] or x["entry"] != y["entry"]:
            raise ValueError("Changed action or physics before first pulse")
        pulse = next((e for e in y["events"] if e["kind"] == "decay"), None)
        if pulse:
            return i, pulse["ms"]
        if x != {k: v for k, v in y.items() if k != "decay_drift_mm"}:
            raise ValueError("Changed results before first intervention")
    return None, None


def changes(before, after):
    change = compare(before, after)
    isolated = set(after["runs"]["isolated"])
    new = isolated.intersection(change["regressed"])
    return dict(
        change,
        new_isolated=sorted(new),
        separated=sorted(isolated - new - set(before["runs"]["isolated"])),
    )


REPORT = BASE / "decay-evaluation.json"
SECOND = BASE / "decay-confirmation.json"
MODES = ("control", "decay")


class Review:
    def __init__(self, candidate=False, confirm=False):
        self.confirm = candidate and confirm
        self.digest = sha(
            (CONFIRM if self.confirm else MODEL) if candidate else REVISED
        )
        self.controller = (
            Decay(json.loads(MODEL.read_bytes())["decay"]) if candidate else None
        )
        self.tracks = []
        self.windows = []
        self.checks = []
        self.diagnostics = dict(no_audio=[], no_touch=[], one_previous=[])

    def bind(self, i, rows):
        if not self.controller:
            return None
        self.history = [signals(r) for r in rows[max(0, i - 3) : i]]
        return partial(self.controller.choose, history=self.history)

    def record(self, i, row, checks, wave):
        _, track = grade(wave, NOTES[i])
        self.tracks.append(np.round(track[:, 4] * 100, 1).tolist())
        self.windows.append(early(track, NOTES[i].duration))
        if self.controller is None and "decay_drift_mm" in row:
            raise ValueError("Control arm invoked experimental monitor")
        if checks:
            cue = checks[0]
            act = self.controller.choose
            h = self.history
            code = act(cue, h)
            pulse = next((e for e in row["events"] if e["kind"] == "decay"), None)
            self.checks.append(
                dict(
                    note=i + 1,
                    code=pulse["code"] if pulse else 0,
                    cue=checks[-1],
                    request=cue if len(checks) == 2 else None,
                )
            )
            if act(cue, h, sound=False) != code:
                self.diagnostics["no_audio"].append(i + 1)
            if act(cue, h, touch=False) != code:
                self.diagnostics["no_touch"].append(i + 1)
            if act(cue, h[-1:]) != code:
                self.diagnostics["one_previous"].append(i + 1)
        return track

    def finish(self, result, history):
        result.update(
            fundamentals=self.tracks,
            early=self.windows,
            checks=self.checks,
            pulse_diagnostics=self.diagnostics,
            applied=[x["note"] for x in self.checks if x["code"]],
            decisions=history["decisions"],
            pads=history["minimum_N"],
            pressure=[m[1] for m in result["motions"]],
        )


def pair(seed, root, *, confirm=False):
    paths = [root / m / f"{seed}.json" for m in MODES]
    a, b = (json.loads(p.read_bytes()) for p in paths)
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
        raise ValueError("Different rigs or prelude")
    result = dict(seed=seed)
    for name in MODES:
        result[name] = examine(
            seed, root / name, review=Review(name == "decay", confirm)
        )
    left, right = result["control"], result["decay"]
    if not left["completed"] or not right["completed"]:
        if left != right:
            raise ValueError("Unmatched pickup")
        return result
    n, ms = prefix(a["rows"], b["rows"])
    samples = (
        round((sum(note.duration for note in NOTES[: n - 1]) + ms / 1000) * SR)
        if n
        else round(sum(q.duration for q in NOTES) * SR)
    )
    wav = [wavfile.read(p.with_suffix(".wav"))[1] for p in paths]
    if not np.array_equal(wav[0][:samples], wav[1][:samples]):
        raise ValueError("Prior PCM changed")
    delta = max(
        abs(x["x_end"] - y["x_end"]) for x, y in zip(a["rows"], b["rows"], strict=True)
    )
    if delta > 1e-9:
        raise ValueError("Changed bow travel")
    result.update(
        first=n,
        ms=ms,
        prefix_samples=samples,
        max_travel_delta_m=delta,
        change=changes(left, right),
    )
    return result


def summary(cases, mode):
    valid = [c for c in cases if c[mode]["completed"]]
    trials = [c[mode] for c in valid]
    totals = combined(valid, mode)
    early_windows = [q for t in trials for q in t["early"]]
    totals.update(
        attempted=len(cases),
        mechanical=sum(not t["error"] for t in trials),
        triples=sum(t["runs"]["triples"] for t in trials),
        possible=sum(t["runs"]["possible"] for t in trials),
        isolated=sum(len(t["runs"]["isolated"]) for t in trials),
        cascades=sum(len(t["runs"]["cascade_starts"]) for t in trials),
        best=max((t["accepted"] for t in trials), default=0),
        perfect=[t["seed"] for t in trials if t["passed"]],
        early_low=sum(w["low"] for w in early_windows),
        early_count=sum(w["windows"] for w in early_windows),
        early_drops=sum(w["drop"] for w in early_windows),
    )
    return totals


def summarize(cases):
    valid = [c for c in cases if "change" in c]
    diff = [c["decay"]["accepted"] - c["control"]["accepted"] for c in valid]
    return dict(
        control=summary(cases, "control"),
        decay=summary(cases, "decay"),
        change={
            k: sum(len(c["change"][k]) for c in valid)
            for k in ("recovered", "regressed", "new_isolated", "separated")
        },
        improved=sum(d > 0 for d in diff),
        tied=diff.count(0),
        worse=sum(d < 0 for d in diff),
    )


def report(root, jobs, *, confirm=False):
    from tools.decay_fit import fit

    model = CONFIRM if confirm else MODEL
    data = json.loads(model.read_bytes())
    initial = fit()
    if data != (confirmed(initial) if confirm else initial):
        raise ValueError("Cannot reproduce frozen model")
    seeds = (confirmation if confirm else roster)(data["development"])
    for m in MODES:
        frozen = json.loads((root / m / "frozen.json").read_bytes())
        if frozen["policy"] != sha(model if m == "decay" else REVISED) or frozen[
            "seeds"
        ] != list(seeds):
            raise ValueError("Mismatched frozen cohort")
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(partial(pair, root=root, confirm=confirm), seeds))
    return dict(
        format="monobow.decay-evaluation/1",
        gate=GATES,
        control=sha(REVISED),
        policy=sha(model),
        notes=[dict(name=n.name, bar=n.bar, duration=n.duration) for n in NOTES],
        pulses=PULSES,
        totals=summarize(results),
        blocks=[
            summarize([c for c in results if start <= c["seed"] < start + 32])
            for start in ((76000,) if confirm else BLOCKS)
        ],
        cases=results,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--report", type=Path)
    p.add_argument("--confirm", action="store_true")
    p.add_argument("--jobs", type=int, default=12)
    a = p.parse_args()
    results = report(a.root, a.jobs, confirm=a.confirm)
    store(a.report or (SECOND if a.confirm else REPORT), results)
    print(json.dumps(results["totals"], indent=2))
