"""Train only on paired three-note outcomes. Subsequent strokes use live feedback."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from monobow.continuation import FORMAT, SPAN, SUPPORT, order
from monobow.launch import route
from monobow.listener import GATES
from monobow.phrase import safe, state
from tools.continuation_train import starting_points
from tools.fundamental_fit import BASE, NOTES, sha, store
from tools.launch_fit import MODEL as PARENT
from tools.launch_fit import cost, save
from tools.launch_report import REPORT as PRIOR
from tools.launch_trial import BLOCK

TRAIN = BASE / "continuation-training.json"
MODEL = BASE / "continuation-policy.json"
SIZES = (SUPPORT, 20, 24, 28, 30)
MARGINS = (0.0, 0.025, 0.05, 0.08, 0.12)


def label(base, trial):
    """Never count a recovery bought by losing another stable note."""
    if "error" in trial:
        return None
    rows = trial["results"]
    if len(rows) != SPAN or any(not safe(s["signals"]) for s in rows):
        return None
    wins = [b["signals"][0] - a["signals"][0] for a, b in zip(base, rows, strict=True)]
    if min(wins) < 0:
        return None
    changes = [
        sum(b[k] - a[k] for a, b in zip(base, rows, strict=True))
        for k in ("low", "drop")
    ]
    gain = sum(
        (cost(a) - cost(b)) * weight
        for a, b, weight in zip(base, rows, (1.0, 0.9, 0.8), strict=True)
    )
    return [*wins, *changes, round(gain, 8)]


def collect(worlds):
    old = json.loads(PRIOR.read_bytes())
    if old["policy"] != sha(PARENT) or tuple(w["seed"] for w in worlds) != BLOCK:
        raise ValueError("Wrong continuation development partition")
    offered, exposed = starting_points(old["cases"])
    return matched(
        worlds, old["cases"], old["policy"], "launch", offered, exposed, label
    )


def matched(worlds, cases, policy, arm, offered, exposed, evaluate):
    """Reconcile every parent trajectory before deriving offline labels."""
    groups = defaultdict(list)
    for w, case in zip(worlds, cases, strict=True):
        ref = case[arm]
        if case["seed"] != w["seed"]:
            raise ValueError("Mismatched scene")
        if not ref["completed"]:
            if w != dict(seed=case["seed"], rejection=ref["error"]):
                raise ValueError("Missing pickup rejection")
            continue
        rows = w["rows"]
        if (
            w["pcm"] != ref["pcm"]
            or w["policy"] != policy
            or len(rows) != len(NOTES)
            or {i for i, r in enumerate(rows) if "trials" in r} != offered | exposed
        ):
            raise ValueError("Incomplete or altered replay")
        specs = {d["note"]: d["spec"] for d in ref["launches"]}
        steps = 0
        for i, r in enumerate(rows):
            a = r["base"]
            if (
                a["signals"][0] != int(str(i + 1) not in ref["failed"])
                or a["low"] != ref["early"][i]["low"]
                or a["drop"] != ref["early"][i]["drop"]
                or r["actual"] != specs.get(i + 1)
                or r["score"][0] != round(NOTES[i].hz, 3)
                or r["entry"]["steps"] != steps
                or any(
                    len(bytes.fromhex(r["entry"][k])) != 32 for k in ("motion", "waves")
                )
            ):
                raise ValueError("Mismatched parent feedback")
            steps += round(4000 * NOTES[i].duration)
            if "trials" not in r:
                continue
            trials = r["trials"]
            actions = {tuple(t["spec"]) for t in trials}
            if (
                len(actions) != len(trials)
                or (() in actions) != bool(r["actual"])
                or (i in offered and not any(actions))
            ):
                raise ValueError("Missing candidate or duplicate trial")
            hist = [x["base"]["signals"] for x in rows[max(0, i - SPAN) : i]]
            if not trials or not all(map(safe, hist)) or hist[-1][4] >= 1.86:
                continue
            segment = rows[i : i + SPAN]
            previous = rows[i - 1]["score"]
            score = [s["score"] for s in segment]
            base = [s["base"] for s in segment]
            labels = {tuple(t["spec"]): evaluate(base, t) for t in trials}
            groups[route(previous, score)].append(
                dict(
                    seed=w["seed"],
                    entry=r["entry"]["motion"],
                    state=state(hist),
                    previous=previous,
                    score=score,
                    labels=labels,
                )
            )
    return list(groups.values())


def screen(rows, support):
    if len({r["seed"] for r in rows}) != len(rows):
        raise ValueError("Duplicate scene in physical context")
    if len(rows) < support:
        return None
    options = []
    for spec in sorted({s for r in rows for s in r["labels"]}):
        values = [r["labels"].get(spec) for r in rows]
        valid = [v for v in values if v is not None]
        if len(valid) < support or (not spec and len(valid) != len(rows)):
            continue
        wins = sum(bool(v[0] if spec else sum(v[:3])) for v in valid)
        if wins >= 2:
            options.append(spec)
    if not options:
        return None
    return dict(
        previous=rows[0]["previous"],
        score=rows[0]["score"],
        options=list(map(list, options)),
        examples=[[r["state"], [r["labels"].get(s) for s in options]] for r in rows],
    )


def validation(groups):
    """Select the neighbourhood size and minimum gain leaving out entire scenes."""
    grid = []
    for support in SIZES:
        options = [
            dict(
                support=support,
                margin=m,
                recovered=0,
                successors=0,
                vetoed=0,
                unchanged=0,
            )
            for m in MARGINS
        ]
        for rows in groups:
            if len(rows) <= support:
                continue
            for hold in rows:
                model = screen([r for r in rows if r["seed"] != hold["seed"]], support)
                if not model:
                    continue
                ranked = order(hold["state"], model, support, 0.0)
                if not ranked:
                    continue
                code, gain, _ = ranked[0]
                value = hold["labels"].get(tuple(model["options"][code]))
                for p in options:
                    if gain <= p["margin"]:
                        continue
                    if value is None:
                        p["vetoed"] += 1
                    else:
                        p["recovered"] += value[0]
                        p["successors"] += value[1] + value[2]
                        p["unchanged"] += int(not any(value[:3]))
        for p in options:
            p["value"] = round(
                p["recovered"]
                + 0.85 * p["successors"]
                - 4 * p["vetoed"]
                - 0.015 * p["unchanged"],
                4,
            )
        grid.extend(options)
    return grid


def fit(path=TRAIN):
    groups = collect(json.loads(path.read_bytes()))
    grid = validation(groups)
    best = max(grid, key=lambda p: (p["value"], p["support"], p["margin"]))
    accepted = [g for rows in groups if (g := screen(rows, best["support"]))]
    parent = json.loads(PARENT.read_bytes())
    return dict(
        parent,
        development=sorted(set(parent["development"]) | set(BLOCK)),
        continuation=dict(
            format=FORMAT,
            gate=GATES,
            span=SPAN,
            parent=sha(PARENT),
            training=sha(path),
            prior=sha(PRIOR),
            validation=grid,
            groups=accepted,
            support=best["support"],
            margin=best["margin"],
        ),
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path)
    a = p.parse_args()
    if a.root:
        save(TRAIN, [json.loads((a.root / f"{s}.json").read_bytes()) for s in BLOCK])
    result = fit()
    store(MODEL, result)
    data = result["continuation"]
    print(len(data["groups"]), data["support"], data["margin"])
    for entry in data["validation"]:
        print(entry)


if __name__ == "__main__":
    main()
