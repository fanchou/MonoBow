"""Fit gesture-specific approaches on development outcomes only."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from monobow.fundamental import FORMAT, MEMORY
from monobow.listener import GATES
from monobow.phrase import safe, shape, state
from tools.coordination_fit import BASE, FROZEN, POLICY, sha, store
from tools.debut_report import NOTES

MODEL = BASE / "fundamental-policy.json"
TRAIN = BASE / "fundamental-training.json"
SEEDS = tuple(range(68000, 68016))
PARENTS = (
    "coordination",
    "coordination-confirm",
    "coordination-guard",
    "coordination-final",
)


def load_runs(root):
    worlds = []
    for folder in ("short", "extra"):
        for seed in SEEDS:
            data = json.loads((root / folder / f"{seed}.json").read_bytes())
            if data["seed"] != seed or len(data["rows"]) != len(NOTES):
                raise ValueError("Invalid training data")
            worlds.append(
                dict(
                    seed=seed,
                    rows=[
                        {k: r[k] for k in ("score", "signals", "code")}
                        for r in data["rows"]
                    ],
                )
            )
    return worlds


def history():
    losses = Counter()
    used = (
        set(json.loads(FROZEN.read_bytes())["development"])
        | set(SEEDS)
        | set(range(63000, 63014))
    )
    for first in (61000, 62000):
        used.update(range(first, first + 6))
    for name in PARENTS:
        a = json.loads((BASE / f"{name}.json").read_bytes())
        for c in a["cases"]:
            used.add(c["world"]["seed"])
            for m in ("control", "coordination"):
                losses.update(int(i) - 1 for i in c[m]["failed"])
    return used, losses


def fit(path=TRAIN, *, minimum=0.08):
    worlds = json.loads(path.read_bytes())
    if [w["seed"] for w in worlds] != list(SEEDS) * 2:
        raise ValueError("Wrong development partition")
    used, losses = history()

    def group(s):
        return s[0], s[1], s[3], s[4]

    local = defaultdict(list)
    pool = defaultdict(list)
    examples = {}
    risk = defaultdict(list)
    for idx, w in enumerate(worlds):
        rows = w["rows"]
        if len(rows) != len(NOTES):
            raise ValueError("Missing training note")
        for i, r in enumerate(rows):
            score = [q["score"] for q in rows[i : i + MEMORY]]
            key = shape(score)
            if idx == 0:
                examples[key] = score
                risk[key].append(losses[i] / 48)
            code = r["code"]
            if not code:
                continue
            if code != 1 + 4 * (idx // len(SEEDS)) + (w["seed"] + i // 3) % 4:
                raise ValueError("Incorrect training rotation")
            now = r["signals"]
            future = [x["signals"] for x in rows[i + 1 : i + 3]]
            prev = state([q["signals"] for q in rows[max(0, i - MEMORY) : i]])
            curve = [now[0], now[2], now[1], sum(1 - x[0] for x in future)]
            local[key, code].append((prev, curve, safe(now)))
            pool[group(score[0]), code].append(now[0])
    library = []
    for key, score in examples.items():
        prior = sum(risk[key]) / len(risk[key])
        if prior < minimum:
            continue
        options = []
        for code in range(1, 9):
            observations = local[key, code]
            pooled = pool[group(score[0]), code]
            if len(observations) < 4 or not all(x[2] for x in observations):
                continue
            loss = sum(1 - c[0] for _, c, _ in observations) / len(observations)
            if loss >= max(0.001, prior) or loss > 0.25:
                continue
            if sum(c[1] < GATES["fundamental_min"] for _, c, _ in observations) / len(
                observations
            ) >= max(0.001, prior):
                continue
            options.append(
                dict(
                    code=code,
                    pooled=round(1 - sum(pooled) / len(pooled), 6),
                    samples=[[p, c] for p, c, _ in observations],
                )
            )
        if options:
            library.append(dict(score=score, prior=prior, options=options))
    return dict(
        format=FORMAT,
        gate=GATES,
        memory=MEMORY,
        development=sorted(used),
        phrase_sha256=sha(POLICY),
        traction_sha256=sha(FROZEN),
        training_sha256=sha(path),
        library=library,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path)
    a = p.parse_args()
    if a.root:
        store(TRAIN, load_runs(a.root))
    model = fit()
    store(MODEL, model)
    print("Contexts", len(model["library"]))
    for item in model["library"]:
        print(
            item["score"][0],
            round(item["prior"], 3),
            [r["code"] for r in item["options"]],
        )
