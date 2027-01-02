"""Check every prior action and all microphone samples through the new cue."""

import argparse
import json
from collections import Counter
from pathlib import Path

from monobow.catch import Catch, eligible, family, predict, recovering
from monobow.decay import Decay
from monobow.phrase import state
from monobow.string import SR
from tools import continuation_report, response_report
from tools.catch_fit import MODEL, PARENT, fit
from tools.catch_trial import BLOCK, MODELS, snapshot
from tools.decay_report import changes
from tools.fundamental_fit import BASE, NOTES, store
from tools.launch_report import compare

REPORT = BASE / "catch-evaluation.json"
FORMAT = "monobow.catch-evaluation/1"


def first_change(left, right):
    for i, (a, b) in enumerate(zip(left, right, strict=True), 1):
        if a == b:
            continue
        fields = ("entry", "bow", "phrase", "prefix_slip_mm")
        if any(a[k] != b[k] for k in fields):
            raise ValueError("Unequal gestures or hand measurements before the action")

        def code(r):
            return next(
                (
                    q["code"]
                    for q in r["events"]
                    if q["kind"] == "decay" and q["ms"] == 200
                ),
                None,
            )

        def earlier(r):
            return [q for q in r["events"] if q["ms"] < 200]

        if (
            code(a) is not None
            or not code(b)
            or earlier(a) != earlier(b)
            or a.get("decay_drift_mm", [])[:1] != b.get("decay_drift_mm", [])[:1]
        ):
            raise ValueError("Unaccounted change before the first recovery")
        return i, 200
    return None, None


def compare_pulse(a, b, left, right, paths):
    return compare(a, b, left, right, paths, clock=first_change)


def decision(policy, cue, history):
    """Remove similarity channels only. Keep the physical eligibility checks."""
    result = dict(code=0, alternatives={})
    if not policy or not eligible(cue, history) or recovering(cue):
        return result
    group = policy.groups.get(family(cue))
    if group is None or cue["frames"][-1][-1] >= group["ceiling"]:
        return result
    recent = state(history)
    return dict(
        code=predict(cue, recent, group),
        alternatives=dict(
            no_audio=predict(cue, recent, group, sound=False),
            no_touch=predict(cue, recent, group, touch=False),
            one_previous=predict(cue, recent[-1:], group),
        ),
    )


class Review(response_report.Review):
    def __init__(self, model):
        super().__init__(model)
        self.parent = Decay(json.loads(PARENT.read_bytes())["decay"])
        self.probes = []

    def record(self, i, row, checks, wave):
        track = super().record(i, row, checks, wave)
        if checks and eligible(checks[0], self.history):
            cue = checks[0]
            if not self.parent.choose(cue, self.history):
                action = decision(self.controller.catch, cue, self.history)
                pulse = next(
                    (
                        x["code"]
                        for x in row["events"]
                        if x["kind"] == "decay" and x["ms"] == 200
                    ),
                    0,
                )
                if pulse != action["code"]:
                    raise ValueError("Unexpected pressure correction")
                self.probes.append(
                    dict(note=i + 1, cue=cue, history=self.history, **action)
                )
        return track

    def finish(self, result, history):
        super().finish(result, history)
        result["probes_200"] = self.probes
        result["catches"] = [r["note"] for r in self.probes if r["code"]]


def effects(cases, mode="catch"):
    scenes = [c[mode] for c in cases if c[mode]["completed"]]
    probes = [r for t in scenes for r in t["probes_200"]]
    actions = [r for r in probes if r["code"]]

    def counts(key):
        return {str(k): v for k, v in sorted(Counter(x[key] for x in actions).items())}

    return dict(
        opportunities=len(probes),
        recovering=sum(recovering(r["cue"]) for r in probes),
        supported=sum(bool(r["alternatives"]) for r in probes),
        scenes=sum(bool(t["catches"]) for t in scenes),
        interventions=len(actions),
        after_pressure=sum(
            j in t["own_pressure"] for t in scenes for j in t["catches"]
        ),
        changed={
            k: sum(r["code"] != r["alternatives"][k] for r in actions)
            for k in ("no_audio", "no_touch", "one_previous")
        },
        positions=counts("note"),
        codes=counts("code"),
    )


def validate_probes(row, policy, parent):
    strokes = row["probes_200"]
    visits = [r["note"] for r in strokes]
    commands = {
        e["note"]: e["code"]
        for e in row["commands"]
        if e["kind"] == "decay" and e["ms"] == 200
    }
    if (
        visits != sorted(set(visits))
        or row["catches"] != [r["note"] for r in strokes if r["code"]]
        or any(not 4 <= j <= len(NOTES) for j in visits)
    ):
        raise ValueError("Inconsistent pulse locations")
    for r in strokes:
        j = r["note"]
        h = r["history"]
        cue = r["cue"]
        if (
            not eligible(cue, h)
            or parent.choose(cue, h)
            or r != dict(note=j, cue=cue, history=h, **decision(policy, cue, h))
            or r["code"] != commands.get(j, 0)
            or cue["duration"] != NOTES[j - 1].duration
            or abs(cue["load"] - row["pressure"][j - 1]) > 0.000051
            or cue["drift"] > row["signals"][j - 1][7] + 0.000051
        ):
            raise ValueError("Inconsistent pressure evidence")
        for idx, ob in enumerate(h, j - 4):
            sig = row["signals"][idx]
            if (
                ob[0] != int(str(idx + 1) not in row["failed"])
                or abs(ob[1] - sig[0] / sig[1]) > 1e-12
                or round(ob[2] * 100, 2) != sig[3]
                or (None if ob[3] is None else round(ob[3], 2)) != sig[2]
                or round(ob[4], 4) != sig[7]
                or ob[5] != row["pads"][idx]
                or round(ob[6], 4) != sig[6]
                or ob[7] != sig[8]
            ):
                raise ValueError("Inconsistent preceding feedback")


def check_prefix(a, b, first, change):
    """Reconstruct gains and losses and compare observations available at the fork."""
    stop = first - 1 if first else len(a["signals"])

    def measurements(t):
        return [
            (r["note"], r["cue"], r["history"])
            for r in t["probes_200"]
            if first is None or r["note"] <= first
        ]

    if (
        changes(a, b) != change
        or any(j <= stop for k in ("recovered", "regressed") for j in change[k])
        or a["signals"][:stop] != b["signals"][:stop]
        or measurements(a) != measurements(b)
        or (not first and a["pcm"] != b["pcm"])
    ):
        raise ValueError("Unmatched feedback or note changes")


def verify(data):
    response_report.verify(data, BLOCK, MODELS, FORMAT)
    parent = Decay(json.loads(PARENT.read_bytes())["decay"])
    policy = Catch(json.loads(MODEL.read_bytes())["decay"]["catch"])
    for case in data["cases"]:
        a, b = [case[m] for m in MODELS]
        pair = case["pairs"]["response-catch"]
        if not a["completed"] or not b["completed"]:
            if a != b or pair:
                raise ValueError("Different acquisition outcome")
            continue
        validate_probes(a, None, parent)
        validate_probes(b, policy, parent)
        first = next(iter(b["catches"]), None)
        check_prefix(a, b, first, pair["change"])
        expected = (
            sum(n.duration for n in NOTES[: first - 1]) + 0.20
            if first
            else sum(n.duration for n in NOTES)
        )
        if (
            pair["first"] != first
            or pair["ms"] != (200 if first else None)
            or pair["prefix_samples"] != round(expected * SR)
            or not 0 <= pair["max_travel_delta_m"] <= 1e-9
            or pair["after_pressure"] != a["own_pressure"]
        ):
            raise ValueError("Inconsistent first change")
    if data["catch_effects"] != effects(data["cases"]) or data[
        "pulse_proximity"
    ] != response_report.proximity(data["cases"], "response", "catch", "catches"):
        raise ValueError("Inconsistent pressure totals")


def report(root, jobs):
    if fit() != json.loads(MODEL.read_bytes()):
        raise ValueError("Pressure screening has changed")
    data = continuation_report.campaign(
        root, jobs, MODELS, BLOCK, snapshot, FORMAT, Review, compare_fn=compare_pulse
    )
    data["reserve"] = {m: response_report.profile(data["cases"], m) for m in MODELS}
    data["response_effects"] = response_report.effects(data["cases"], "catch")
    data["proximity"] = response_report.proximity(data["cases"], "response", "catch")
    data["catch_effects"] = effects(data["cases"])
    data["pulse_proximity"] = response_report.proximity(
        data["cases"], "response", "catch", "catches"
    )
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
    print(result["catch_effects"])
    print(result["pulse_proximity"])
