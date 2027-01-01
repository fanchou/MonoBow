"""Learn pressure schedules from development scenes, holding out whole instruments."""

import argparse
import hashlib
import json
from pathlib import Path

from monobow.coordination import (
    FORMAT,
    MEMORY,
    RECIPES,
    choose_schedule,
    matches,
    recent,
    reserve,
)
from monobow.listener import GATES
from monobow.phrase import safe, shape
from tools.coordination_train import SEEDS, segments
from tools.debut_report import BASE, NOTES
from tools.traction_fit import FROZEN, POLICY

TRAIN = BASE / "coordination-training.json"
MODEL = BASE / "coordination-policy.json"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metadata():
    return dict(
        gate=GATES,
        recipes=list(map(list, RECIPES)),
        memory=MEMORY,
        phrase_sha256=sha(POLICY),
        traction_sha256=sha(FROZEN),
    )


def samples(data):
    if any(data.get(k) != v for k, v in metadata().items()):
        raise ValueError("Policy inputs mismatch")
    worlds = data["worlds"]
    if [w["seed"] for w in worlds] != list(SEEDS):
        raise ValueError("Wrong development worlds")
    groups = segments()
    for w in worlds:
        main = w["main"]
        if (
            len(main) != len(NOTES)
            or len(w["probes"]) != 4
            or [e["first"] - 1 for e in w["examples"]] != list(groups)
        ):
            raise ValueError("Missing reference actions")
        for e in w["examples"]:
            first = e["first"] - 1
            span = groups[first][-1] + 3
            ref = main[first : first + span]
            if (
                e["offsets"] != groups[first]
                or len(e["score"]) != span
                or [a["code"] for a in e["trials"]] != list(range(1, len(RECIPES) + 1))
                or e["recent"]
                != [r["signals"] for r in main[max(0, first - MEMORY) : first]]
            ):
                raise ValueError("Invalid comparison window")
            effects = []
            for a in e["trials"]:
                if "error" in a:
                    effects.append(None)
                    continue
                curve = []
                for old, new in zip(ref, a["rows"], strict=True):
                    if abs(old["x"] - new["x"]) > 1e-9:
                        raise ValueError("Pressure arm changed bow budget")
                    x, y = old["signals"], new["signals"]
                    curve.append([y[0] - x[0], y[0], round(y[1] - x[1], 6)])
                effects.append(
                    curve if all(safe(r["signals"]) for r in a["rows"]) else None
                )
            if reserve(e["recent"]):
                yield (
                    w["seed"],
                    dict(
                        score=e["score"],
                        offsets=e["offsets"],
                        state=recent(e["recent"]),
                        effects=effects,
                    ),
                )


def select_params(examples):
    # Do not let overlapping segments from the same world straddle the split.
    groups = {}
    for seed, e in examples:
        groups.setdefault(shape(e["score"]), []).append((seed, e))
    pairs = []
    for group in groups.values():
        for seed, e in group:
            others = [x for s, x in group if s != seed]
            pairs.append((e, list(matches(e["score"], e["state"], others))))
    grid = []
    for width in (1.5, 4.0, 10.0, 24.0):
        for penalty in (0.25, 0.65, 1.1):
            for minimum in (0.035, 0.12, 0.23):
                won = lost = changed = tail_lost = unsafe = intact = 0
                for e, neighbors in pairs:
                    code, _ = choose_schedule(neighbors, width, minimum, penalty)
                    if not code:
                        continue
                    changed += 1
                    effect = e["effects"][code - 1]
                    if effect is None:
                        unsafe += 1
                        continue
                    won += sum(x[0] > 0 for x in effect)
                    lost += sum(x[0] < 0 for x in effect)
                    tail_lost += sum(x[0] < 0 for x in effect[1:])
                    intact += int(all(x[1] for x in effect)) - int(
                        all(x[1] - x[0] for x in effect)
                    )
                quality = (
                    won - 1.25 * lost - 0.50 * tail_lost + 0.5 * intact - 8 * unsafe
                )
                grid.append(
                    dict(
                        params=dict(width=width, minimum=minimum, penalty=penalty),
                        changed=changed,
                        gained=won,
                        lost=lost,
                        downstream_lost=tail_lost,
                        unsafe=unsafe,
                        intact=intact,
                        quality=quality,
                    )
                )
    return sorted(
        grid, key=lambda x: (-x["quality"], x["unsafe"], x["lost"], x["changed"])
    )


def fit(raw):
    examples = list(samples(json.loads(raw)))
    validation = select_params(examples)
    used = set(json.loads(FROZEN.read_bytes())["development"]) | set(SEEDS)
    for first in (61000, 62000):
        used.update(range(first, first + 6))
    return dict(
        format=FORMAT,
        **metadata(),
        development=sorted(used),
        training_sha256=hashlib.sha256(raw).hexdigest(),
        params=validation[0]["params"],
        validation=validation,
        examples=[e for _, e in examples],
    )


def store(path, data):
    path.write_text(
        json.dumps(data, allow_nan=False, ensure_ascii=False, indent=1) + "\n",
        encoding="utf8",
        newline="\n",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--from-runs", type=Path)
    args = p.parse_args()
    if args.from_runs:
        worlds = [
            json.loads((args.from_runs / f"{seed}.json").read_bytes()) for seed in SEEDS
        ]
        store(TRAIN, dict(**metadata(), worlds=worlds))
    model = fit(TRAIN.read_bytes())
    store(MODEL, model)
    print(len(model["examples"]), "contexts")
    for row in model["validation"][:5]:
        print(row)
