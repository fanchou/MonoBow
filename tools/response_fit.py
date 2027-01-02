"""Screen all observed starts before predicting three-stroke response costs."""

import argparse
import json
from pathlib import Path

from monobow.listener import GATES
from monobow.response import FORMAT, MIN_SCENES, rank
from tools.continuation_fit import label, matched
from tools.continuation_report import REPORT as PRIOR
from tools.continuation_report import verify
from tools.continuation_trial import BLOCK
from tools.fundamental_fit import BASE, sha, store
from tools.launch_fit import cost, save
from tools.response_train import PARENT, starting_points

TRAIN = BASE / "response-training.json"
MODEL = BASE / "response-policy.json"
SIZES = (4, 6, 8, 12, 16, 24, 30)


def loss(rows):
    return round(
        sum(w * cost(r) for w, r in zip((1.0, 0.9, 0.8), rows, strict=True)), 8
    )


def outcome(base, trial):
    """Track stable-note losses separately, including subthreshold frames."""
    effects = label(base, trial)
    if effects is None:
        return None
    rows = trial["results"]
    if any(
        (x["signals"][0] or j > 0) and (y["low"] > x["low"] or y["drop"] > x["drop"])
        for j, (x, y) in enumerate(zip(base, rows, strict=True))
    ):
        return None
    return [*effects[:5], loss(base), loss(rows)]


def collect(worlds):
    old = json.loads(PRIOR.read_bytes())
    verify(old)
    if tuple(w["seed"] for w in worlds) != BLOCK:
        raise ValueError("Unknown response training roster")
    offered = starting_points(old["cases"])
    return matched(
        worlds, old["cases"], sha(PARENT), "continuation", offered, set(), outcome
    )


def screen(rows):
    """Allow repeated physical gestures without inflating independent support."""
    if len({(r["seed"], r.get("entry")) for r in rows}) != len(rows):
        raise ValueError("Duplicate response start")
    worlds = len({r["seed"] for r in rows})
    if worlds < MIN_SCENES:
        return None
    options = []
    best = 0
    for spec in sorted({s for r in rows for s in r["labels"]}):
        values = [r["labels"].get(spec) for r in rows]
        if not spec or any(v is None for v in values):
            continue
        wins = sum(v[0] for v in values)
        if (
            not wins
            or wins < best
            or any(sum(v[j] for v in values) > 0 for j in (3, 4))
        ):
            continue
        if wins > best:
            best = wins
            options = []
        options.append(spec)
    if not options:
        return None
    examples = []
    for r in rows:
        values = [r["labels"][s] for s in options]
        if len({v[5] for v in values}) != 1:
            raise ValueError("Mismatched reference")
        examples.append([r["state"], [values[0][5], *[v[6] for v in values]]])
    return dict(
        previous=rows[0]["previous"],
        score=rows[0]["score"],
        options=list(map(list, options)),
        examples=examples,
        worlds=worlds,
        wins=best,
    )


def validation(groups):
    grid = [
        dict(neighbors=k, interventions=0, recovered=0, vetoed=0, benefit=0.0)
        for k in SIZES
    ]
    for rows in groups:
        for scene in sorted({r["seed"] for r in rows}):
            policy = screen([r for r in rows if r["seed"] != scene])
            if not policy:
                continue
            for r in rows:
                if r["seed"] != scene:
                    continue
                for setting in grid:
                    code = rank(r["state"], policy["examples"], setting["neighbors"])[
                        0
                    ][0]
                    if not code:
                        continue
                    setting["interventions"] += 1
                    v = r["labels"].get(tuple(policy["options"][code - 1]))
                    if v is None:
                        setting["vetoed"] += 1
                    else:
                        setting["recovered"] += v[0]
                        setting["benefit"] += v[5] - v[6]
    for z in grid:
        z["benefit"] = round(z["benefit"], 6)
        z["value"] = round(z["benefit"] - 4 * z["vetoed"], 6)
    return grid


def candidates(path=TRAIN):
    from tools.response_select import replicated

    groups = collect(json.loads(path.read_bytes()))
    grid = validation(groups)
    best = max(grid, key=lambda z: (z["value"], z["neighbors"]))
    parent = json.loads(PARENT.read_bytes())
    draft = dict(
        parent,
        development=sorted(set(parent["development"]) | set(BLOCK)),
        response=dict(
            format=FORMAT,
            gate=GATES,
            parent=sha(PARENT),
            training=sha(path),
            prior=sha(PRIOR),
            validation=grid,
            neighbors=best["neighbors"],
            groups=[g for rows in groups if (g := screen(rows))],
        ),
    )
    return dict(all=draft, replicated=replicated(draft, groups))


def fit(path=TRAIN):
    from tools.response_select import REPORT, select

    return select(candidates(path), json.loads(REPORT.read_bytes()))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path)
    a = p.parse_args()
    if a.root:
        save(TRAIN, [json.loads((a.root / f"{s}.json").read_bytes()) for s in BLOCK])
    data = fit()
    store(MODEL, data)
    print(len(data["response"]["groups"]), data["response"]["neighbors"])
    for item in data["response"]["validation"]:
        print(item)


if __name__ == "__main__":
    main()
