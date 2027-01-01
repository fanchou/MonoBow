"""Screen paired launch alternatives. A new failure cannot be bought with wins."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from monobow.launch import FORMAT, SUPPORT, rank, route
from monobow.listener import GATES
from monobow.phrase import safe, state
from tools.decay_report import SECOND
from tools.decay_trial import CONFIRM, confirmation
from tools.fundamental_fit import BASE, NOTES, sha, store
from tools.launch_train import risk

TRAIN = BASE / "launch-training.json"
MODEL = BASE / "launch-policy.json"
MARGINS = (0.0, 0.003, 0.008, 0.016, 0.026, 0.045, 0.07)


def cost(q):
    ok, stable, _, _, slip, load, peak, _, _ = q["signals"]
    # Certification dominates. Prefer trajectories that need less recapture
    # and have larger acoustic and mechanical reserves on tied passes.
    return round(
        (1 - ok)
        + 0.14 * (1 - stable)
        + 0.005 * q["low"]
        + 0.01 * q["drop"]
        + 0.026 * q["corrections"]
        + 0.07 * (0.70 - min(0.70, q["minimum"]))
        + 0.035 * max(0, slip - 1.4)
        + 0.018 * max(0, 0.4 - load)
        + 0.014 * max(0, peak - 0.55),
        8,
    )


def eligible(pairs):
    valid = [(a, b) for a, b in pairs if b.get("error") != "unavailable"]
    if len(valid) < SUPPORT or any(
        "error" in b or not safe(b["signals"]) or a["signals"][0] > b["signals"][0]
        for a, b in valid
    ):
        return False
    return all(sum(b[k] - a[k] for a, b in valid) <= 0 for k in ("low", "drop"))


def collect(worlds):
    old = json.loads(SECOND.read_bytes())
    watch = risk()
    if old["policy"] != sha(CONFIRM) or [w["seed"] for w in worlds] != list(
        confirmation()
    ):
        raise ValueError("Wrong launch development partition")
    groups = defaultdict(list)
    for w, case in zip(worlds, old["cases"], strict=True):
        ref = case["decay"]
        rows = w["rows"]
        if (
            w["seed"] != case["seed"]
            or w["policy"] != old["policy"]
            or w["pcm"] != ref["pcm"]
            or len(rows) != len(NOTES)
            or {i for i, r in enumerate(rows) if "attempts" in r} != set(watch)
        ):
            raise ValueError("Unmatched launch replay")
        steps = 0
        for i, r in enumerate(rows):
            base = r["base"]
            if (
                base["signals"][0] != int(str(i + 1) not in ref["failed"])
                or base["low"] != ref["early"][i]["low"]
                or base["drop"] != ref["early"][i]["drop"]
                or r["score"][0] != round(NOTES[i].hz, 3)
            ):
                raise ValueError("Original outcome or score changed")
            if i in watch:
                entry = r["entry"]
                if (
                    entry["steps"] != steps
                    or any(
                        len(bytes.fromhex(entry[k])) != 32 for k in ("motion", "waves")
                    )
                    or len(r["attempts"]) != 10
                    or len({tuple(x["spec"]) for x in r["attempts"]}) != 10
                ):
                    raise ValueError("Incomplete matched training data")
                hist = [x["base"]["signals"] for x in rows[max(0, i - 3) : i]]
                if all(map(safe, hist)) and hist[-1][4] < 1.86:
                    score = [x["score"] for x in rows[i : i + 3]]
                    prev = rows[i - 1]["score"]
                    groups[route(prev, score)].append(
                        dict(
                            seed=w["seed"],
                            state=state(hist),
                            score=score,
                            previous=prev,
                            base=base,
                            actions={tuple(v["spec"]): v for v in r["attempts"]},
                        )
                    )
            steps += round(4000 * NOTES[i].duration)
    return list(groups.values())


def screen(rows):
    if len({r["seed"] for r in rows}) < SUPPORT:
        return None
    specs = list(rows[0]["actions"])
    options = []
    for spec in specs:
        pairs = [
            (r["base"], r["actions"].get(spec, dict(error="unavailable"))) for r in rows
        ]
        if (
            len(
                {
                    r["seed"]
                    for r, (_, b) in zip(rows, pairs, strict=True)
                    if "error" not in b
                }
            )
            < SUPPORT
        ):
            continue
        if eligible(pairs):
            options.append(spec)
    if not options:
        return None
    examples = []
    for r in rows:
        costs = [cost(r["base"])]
        for spec in options:
            item = r["actions"].get(spec)
            costs.append(cost(item) if item and "error" not in item else None)
        examples.append([r["state"], costs])
    return dict(
        score=rows[0]["score"],
        previous=rows[0]["previous"],
        options=list(map(list, options)),
        examples=examples,
    )


def validation(groups):
    scores = [
        dict(margin=m, recovered=0, regressed=0, retained=0, missed=0) for m in MARGINS
    ]
    for rows in groups:
        for seed in sorted({r["seed"] for r in rows}):
            train = screen([r for r in rows if r["seed"] != seed])
            if not train:
                continue
            for r in rows:
                if r["seed"] != seed:
                    continue
                for code, gain in rank(r["state"], train["examples"]):
                    alt = r["actions"].get(tuple(train["options"][code - 1]))
                    if not alt or alt.get("error") == "unavailable":
                        continue
                    a = r["base"]["signals"][0]
                    b = alt["signals"][0] if "signals" in alt else 0
                    label = (("missed", "recovered"), ("regressed", "retained"))[a][b]
                    for s in scores:
                        if gain > s["margin"]:
                            s[label] += 1
                    break
    for s in scores:
        s["value"] = round(
            s["recovered"]
            - 3 * s["regressed"]
            - 0.02 * s["retained"]
            - 0.1 * s["missed"],
            3,
        )
    return scores


def fit(path=TRAIN):
    groups = collect(json.loads(path.read_bytes()))
    validation_grid = validation(groups)
    best = max(validation_grid, key=lambda q: (q["value"], q["margin"]))
    model = json.loads(CONFIRM.read_bytes())
    valid = [g for rows in groups if (g := screen(rows))]
    return dict(
        model,
        development=sorted(set(model["development"]) | set(confirmation())),
        launch=dict(
            format=FORMAT,
            gate=GATES,
            parent=sha(CONFIRM),
            training=sha(path),
            groups=valid,
            margin=best["margin"],
            validation=validation_grid,
        ),
    )


def save(path, data):
    # One line per world makes baseline comparisons and exports inexpensive.
    lines = [json.dumps(w, allow_nan=False, separators=(",", ":")) for w in data]
    path.write_text("[\n" + ",\n".join(lines) + "\n]\n", encoding="utf8", newline="\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path)
    a = p.parse_args()
    if a.root:
        save(
            TRAIN,
            [json.loads((a.root / f"{s}.json").read_bytes()) for s in confirmation()],
        )
    result = fit()
    store(MODEL, result)
    print(len(result["launch"]["groups"]), result["launch"]["margin"])
    for score in result["launch"]["validation"]:
        print(score)
