"""Use same-prefix rollouts and veto damage to either of the two successors."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from monobow.catch import (
    CEILINGS,
    SUPPORT,
    WINS,
    Catch,
    eligible,
    family,
    predict,
    recovering,
)
from monobow.decay import Decay
from monobow.listener import GATES
from monobow.phrase import state
from monobow.sustain import PULSES
from tools.catch_audit import SOURCES
from tools.fundamental_fit import BASE, NOTES, sha, store
from tools.launch_fit import save
from tools.response_fit import MODEL as PARENT
from tools.response_fit import outcome

MODEL = BASE / "catch-policy.json"
TRAIN = BASE / "catch-training.json"
DEVELOPMENT = tuple(s for src in SOURCES.values() for s in src.BLOCK)


def screen(rows, *, forecast=True):
    """Require independent gains, with every prior pass and early margin protected."""
    if not rows:
        return None
    key = family(rows[0]["cue"])
    if any(family(r["cue"]) != key or len(r["effects"]) != len(PULSES) for r in rows):
        raise ValueError("Different gesture or missing pulse")
    if forecast:
        rows = [r for r in rows if not recovering(r["cue"])]
    chosen = None
    best = None
    for limit in CEILINGS:
        subset = [r for r in rows if r["cue"]["frames"][-1][-1] < limit]
        worlds = len({r["seed"] for r in subset})
        if worlds < SUPPORT:
            continue
        options = defaultdict(list)
        for j in range(len(PULSES)):
            labels = [r["effects"][j] for r in subset]
            if any(x is None or x[3] > 0 or x[4] > 0 for x in labels):
                continue
            winners = {r["seed"] for r, y in zip(subset, labels, strict=True) if y[0]}
            if len(winners) < WINS or len(winners) * 2 < worlds:
                continue
            options[len(winners)].append(j + 1)
        if not options:
            continue
        wins = max(options)
        codes = options[wins]
        merit = (wins, -len(subset), -limit)
        if best is not None and best >= merit:
            continue
        examples = []
        for r in subset:
            scores = [r["effects"][k - 1] for k in codes]
            if len({s[5] for s in scores}) != 1:
                raise ValueError("Unmatched base costs")
            examples.append(
                [r["cue"], r["history"], [scores[0][5], *[s[6] for s in scores]]]
            )
        chosen = dict(
            family=list(key),
            worlds=worlds,
            wins=wins,
            ceiling=limit,
            codes=codes,
            examples=examples,
        )
        best = merit
    return chosen


def observations(worlds):
    groups = defaultdict(list)
    for w in worlds:
        rows = w.get("rows", [])
        for i, q in enumerate(rows):
            if "cue" not in q:
                continue
            trials = q["trials"]
            if [t["code"] for t in trials] != list(range(1, len(PULSES) + 1)):
                raise ValueError("Incomplete or duplicate pressure test")
            base = [x["base"] for x in rows[i : i + 3]]
            group = groups[family(q["cue"])]
            group.append(
                dict(
                    seed=w["seed"],
                    cue=q["cue"],
                    history=q["history"],
                    effects=[outcome(base, t) for t in trials],
                )
            )
    return list(groups.values())


def matched(w, case, mode, policy, parent):
    """Reconcile the entire replay, including the hand state of every successor."""
    ref = case[mode]
    if w["seed"] != case["seed"]:
        raise ValueError("Different development scene")
    if not ref["completed"]:
        if w != dict(seed=case["seed"], rejection=ref["error"]):
            raise ValueError("Missing pickup refusal")
        return
    if w["pcm"] != ref["pcm"] or w["policy"] != policy or len(w["rows"]) != len(NOTES):
        raise ValueError("Different parent recording or policy")
    history = []
    steps = 0
    for i, r in enumerate(w["rows"]):
        a = r["base"]
        x = a["signals"]
        v = ref["signals"][i]
        early = ref["early"][i]
        if (
            x[0] != int(str(i + 1) not in ref["failed"])
            or abs(x[1] - v[0] / v[1]) > 1e-12
            or round(x[2] * 100, 2) != v[3]
            or (None if x[3] is None else round(x[3], 2)) != v[2]
            or round(x[4], 4) != v[7]
            or x[5] != ref["pads"][i]
            or round(x[6], 4) != v[6]
            or x[7] != v[8]
            or a["low"] != early["low"]
            or a["drop"] != early["drop"]
            or not 0 <= a["minimum"] <= 1
            or (mode == "response" and a["minimum"] != ref["reserve"][i]["minimum"])
            or set(r)
            not in ({"base"}, {"base", "cue", "entry", "history", "prefix", "trials"})
        ):
            raise ValueError("Unmatched development measurements")
        if "cue" in r:
            cue = r["cue"]
            position, pressure, speed, mm, _, finger = ref["motions"][i]
            if (
                not 3 <= i <= len(NOTES) - 3
                or not eligible(cue, history)
                or parent.choose(cue, history)
                or r["history"] != state(history)
                or r["entry"]["steps"] != steps
                or any(
                    len(bytes.fromhex(h)) != 32
                    for h in (r["entry"]["motion"], r["entry"]["waves"], r["prefix"])
                )
                or cue["duration"] != NOTES[i].duration
                or cue["finger"] != finger
                or abs(cue["load"] - pressure) > 0.000051
                or abs(cue["speed"] * 1000 - speed) > 0.051
                or abs(cue["distance"] * 1000 - mm) > 0.051
                or not 0 <= cue["drift"] <= x[4]
            ):
                raise ValueError("Unmatched pressure cue or history")
        history = history[-2:] + [x]
        steps += round(4000 * NOTES[i].duration)


def collect(worlds):
    if tuple(w["seed"] for w in worlds) != DEVELOPMENT:
        raise ValueError("Wrong pressure development partition")
    offset = 0
    for mode, source in SOURCES.items():
        previous = json.loads(source.REPORT.read_bytes())
        source.verify(previous)
        digest = sha(source.MODEL)
        parent = Decay(json.loads(source.MODEL.read_bytes())["decay"])
        for case in previous["cases"]:
            matched(worlds[offset], case, mode, digest, parent)
            offset += 1
    return observations(worlds)


def validation(groups, *, forecast=True):
    """Fit the screening rule anew for every entirely unseen scene."""
    result = dict(probes=0, interventions=0, recovered=0, vetoed=0)
    for rows in groups:
        for seed in sorted({r["seed"] for r in rows}):
            g = screen([r for r in rows if r["seed"] != seed], forecast=forecast)
            for r in rows:
                if r["seed"] != seed:
                    continue
                result["probes"] += 1
                if (
                    not g
                    or r["cue"]["frames"][-1][-1] >= g["ceiling"]
                    or (forecast and recovering(r["cue"]))
                ):
                    continue
                k = predict(r["cue"], r["history"], g)
                if not k:
                    continue
                result["interventions"] += 1
                y = r["effects"][k - 1]
                if y is None or y[3] > 0 or y[4] > 0:
                    result["vetoed"] += 1
                else:
                    result["recovered"] += y[0]
    return result


def fit(path=TRAIN):
    groups = collect(json.loads(path.read_bytes()))
    parent = json.loads(PARENT.read_bytes())
    policy = dict(
        format=Catch.FORMAT,
        gate=GATES,
        pulses=list(map(list, PULSES)),
        parent=sha(PARENT),
        training=sha(path),
        sources={name: sha(src.REPORT) for name, src in SOURCES.items()},
        validation=validation(groups),
        without_forecast=validation(groups, forecast=False),
        groups=[g for rows in groups if (g := screen(rows))],
    )
    Catch(policy)
    return dict(
        parent,
        development=sorted(set(parent["development"]) | set(DEVELOPMENT)),
        decay=dict(parent["decay"], catch=policy),
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path)
    args = p.parse_args()
    if args.root:
        save(
            TRAIN,
            [
                json.loads((args.root / name / f"{seed}.json").read_bytes())
                for name, src in SOURCES.items()
                for seed in src.BLOCK
            ],
        )
    data = fit()
    store(MODEL, data)
    model = data["decay"]["catch"]
    print(model["validation"])
    for g in model["groups"]:
        print({k: v for k, v in g.items() if k != "examples"})


if __name__ == "__main__":
    main()
