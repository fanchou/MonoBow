"""Retain only actions that independently helped without losses in both replays."""

import json
from collections import defaultdict
from copy import deepcopy

from monobow.phrase import shape
from tools.coordination_fit import BASE, MODEL, TRAIN, sha, store

SCREEN = BASE / "coordination-screen.json"


def screen(policy, training, studies):
    # Map diagnostic positions to gesture sequences. Positions and scene IDs
    # are never queried by the controller when matching a gesture.
    contexts = {}
    for w in training["worlds"]:
        for example in w["examples"]:
            key = shape(example["score"])
            if contexts.setdefault(example["first"], key) != key:
                raise ValueError("Ambiguous score sequence")
    eligible = None
    logs = []
    for i, data in enumerate(studies):
        start = (64000, 65000)[i]
        if (
            data["policy"] != sha(MODEL)
            or [s["seed"] for s in data["scenes"]] != list(range(start, start + 6))
            or data["metrics"]["incomplete"]
        ):
            raise ValueError("Wrong matched study")
        stats = defaultdict(list)
        for scene in data["scenes"]:
            for row in scene["cases"]:
                delta = [
                    int(b == "ok") - int(a == "ok")
                    for a, b in zip(row["without"], row["applied"], strict=True)
                ]
                stats[(contexts[row["first"]], row["code"])].append(delta)
        keep = {
            key
            for key, curves in stats.items()
            if len(curves) >= 4
            and any(sum(c) > 0 for c in curves)
            and all(min(c) >= 0 for c in curves)
        }
        eligible = keep if eligible is None else eligible & keep
        logs.append(dict(worlds=len(data["scenes"]), surviving=len(keep)))
    if len(studies) != 2 or not eligible:
        raise ValueError("No replicated pressure schedule")
    model = deepcopy(policy)
    retained = []
    for e in model["examples"]:
        scores = shape(e["score"])
        accepted = [(scores, k + 1) in eligible for k in range(len(e["effects"]))]
        if any(accepted):
            e["effects"] = [
                c if ok else None for c, ok in zip(e["effects"], accepted, strict=True)
            ]
            retained.append(e)
    used = set(model["development"])
    for start in (64000, 65000, 66000):
        used.update(range(start, start + 6))
    model.update(
        examples=retained,
        development=sorted(used),
        replicated=logs,
        parent_sha256=sha(MODEL),
        retained=len(eligible),
    )
    return model


def fit_screen():
    files = [BASE / f"coordination-probe{suffix}.json" for suffix in ("", "-confirm")]
    result = screen(
        json.loads(MODEL.read_bytes()),
        json.loads(TRAIN.read_bytes()),
        [json.loads(p.read_bytes()) for p in files],
    )
    result["studies_sha256"] = [sha(p) for p in files]
    return result


if __name__ == "__main__":
    model = fit_screen()
    store(SCREEN, model)
    print(model["replicated"], model["retained"], len(model["examples"]))
