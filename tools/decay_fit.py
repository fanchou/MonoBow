"""Learn a conservative intervention threshold by leaving out whole instruments."""

import argparse
import json
from pathlib import Path

from monobow.decay import FORMAT, decide
from monobow.listener import GATES
from monobow.phrase import safe, state
from monobow.sustain import PULSES
from tools.decay_train import SEEDS
from tools.decay_trial import CONFIRM, MODEL, confirmed
from tools.fundamental_fit import BASE, NOTES, sha, store
from tools.recovery_fit import REVISED

TRAIN = BASE / "decay-training.json"


def previous():
    cached = {}
    for name in ("second", "validation", "extended", "qualification"):
        original = json.loads((BASE / f"fundamental-{name}.json").read_bytes())
        if original.get("policy", original.get("coordination_sha256")) != sha(REVISED):
            raise ValueError("Wrong development controller")
        if "results" in original:
            cached.update((r["seed"], r) for r in original["results"])
        else:
            cached.update(
                (c["world"]["seed"], c["coordination"]) for c in original["cases"]
            )
    return cached


def examples(world, old):
    rows = world["rows"]
    if not old["completed"]:
        if rows or world.get("error") != old["error"]:
            raise ValueError("Unmatched pickup rejection")
        return []
    if (
        world.get("pcm") != old["pcm"]
        or world.get("baseline") != sha(REVISED)
        or len(rows) != len(NOTES)
    ):
        raise ValueError("Not an exact replay of the original recording")
    items = []
    for i, row in enumerate(rows):
        if row["signals"][0] != int(str(i + 1) not in old["failed"]):
            raise ValueError("Replayed note verdict changed")
        if "cue" not in row:
            continue
        history = state([r["signals"] for r in rows[max(0, i - 3) : i]])
        if (
            history != row["history"]
            or len(row["effects"]) != len(PULSES)
            or len(bytes.fromhex(row["prefix"])) != 32
        ):
            raise ValueError("Unmatched prefix or history")
        if not history or not all(safe(r["signals"]) for r in rows[max(0, i - 3) : i]):
            continue
        items.append(
            dict(
                cue=row["cue"],
                state=history,
                base=row["signals"][0],
                effects=[v[:3] if v and safe(v) else None for v in row["effects"]],
            )
        )
    return items


def validate(groups, threshold):
    wins = losses = stable = missed = 0
    for i, world in enumerate(groups):
        other = [r for j, rows in enumerate(groups) if j != i for r in rows]
        for r in world:
            code = decide(r["cue"], r["state"], other, threshold=threshold)
            if not code:
                continue
            y = r["effects"][code - 1]
            ok = bool(y and y[0])
            wins += ok and not r["base"]
            losses += not ok and r["base"]
            stable += ok and r["base"]
            missed += not ok and not r["base"]
    return dict(
        threshold=threshold,
        wins=wins,
        losses=losses,
        stable=stable,
        missed=missed,
        value=round(wins - 5 * losses - 0.22 * stable - 0.1 * missed, 3),
    )


def fit():
    prior = previous()
    worlds = json.loads(TRAIN.read_bytes())
    if [w["seed"] for w in worlds] != list(SEEDS) or set(prior) != set(SEEDS):
        raise ValueError("Wrong development roster")
    groups = [examples(w, prior[w["seed"]]) for w in worlds]
    grid = [
        validate(groups, t) for t in (0.26, 0.35, 0.42, 0.52, 0.62, 0.72, 0.82, 0.90)
    ]
    winner = max(grid, key=lambda x: (x["value"], x["threshold"]))
    model = json.loads(REVISED.read_bytes())
    return dict(
        model,
        development=sorted(set(model["development"]) | set(SEEDS)),
        decay=dict(
            format=FORMAT,
            gate=GATES,
            pulses=list(map(list, PULSES)),
            threshold=winner["threshold"],
            validation=grid,
            source=sha(TRAIN),
            baseline=sha(REVISED),
            examples=[e for g in groups for e in g],
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path)
    a = p.parse_args()
    if a.root:
        store(TRAIN, [json.loads((a.root / f"{s}.json").read_bytes()) for s in SEEDS])
    model = fit()
    store(MODEL, model)
    store(CONFIRM, confirmed(model))
    print(model["decay"]["threshold"], len(model["decay"]["examples"]))
    for row in model["decay"]["validation"]:
        print(row)
