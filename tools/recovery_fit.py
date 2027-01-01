"""Learn when to recover a sustained tone and protect large wrist rotations."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from monobow.phrase import safe, shape
from monobow.reserve import PROFILES, recovery
from monobow.sustain import OPTIONS, WHEN
from tools.fundamental_fit import BASE, MODEL, SEEDS, TRAIN, fit, sha, store

BRANCHES = BASE / "fundamental-recovery.json"
SUPPORT = BASE / "fundamental-support.json"
REVISED = BASE / "fundamental-revised.json"
FIRST = BASE / "fundamental.json"


def interventions(worlds):
    grouped = defaultdict(list)
    for w in worlds:
        for r in w["comparisons"]:
            cue = r["cue"]
            key = cue[0], cue[-1]
            if r["original"] != w["main"][r["index"]]["signals"] or len(
                r["effects"]
            ) != len(OPTIONS):
                raise ValueError("Mismatched recovery arms")
            if recovery([dict(angle=key[0], active=key[1], code=1)], cue):
                grouped[key].append(r)
    rules = []
    for (angle, active), items in sorted(grouped.items()):
        best = 0
        chosen = None
        if len(items) < 8:
            continue
        for j in range(len(OPTIONS)):
            after = [r["effects"][j] for r in items]
            if any(not y or not safe(y) for y in after):
                continue
            pairs = [(r["original"], y) for r, y in zip(items, after, strict=True)]
            wins = sum(y[0] > x[0] for x, y in pairs)
            losses = sum(y[0] < x[0] for x, y in pairs)
            stable = sum(y[1] - x[1] for x, y in pairs)
            merit = wins - 1.5 * losses + 0.15 * stable
            if wins >= 2 and wins >= 2 * losses and stable >= 0 and merit > best:
                best = merit
                chosen = dict(
                    angle=angle,
                    active=active,
                    code=j + 1,
                    wins=wins,
                    losses=losses,
                    contexts=len(items),
                )
        if chosen:
            rules.append(chosen)
    return rules


def supports(first):
    data = json.loads(SUPPORT.read_bytes())
    if data["policy"] != sha(MODEL) or len(data["scenes"]) != 8:
        raise ValueError("Wrong matched support trial")
    for s, c in zip(data["scenes"], first["cases"], strict=True):
        if (
            s["pcm"] != c["coordination"]["pcm"]
            or s["samples"] != 2304000
            or len(s["trials"]) != 5
        ):
            raise ValueError("Wrong original recording")
    holds = []
    for group in zip(*(s["trials"] for s in data["scenes"]), strict=True):
        if len({shape(x["gesture"]) for x in group}) != 1:
            raise ValueError("Mismatched gestures")
        best = None
        for j, arm in enumerate(zip(*(r["arms"] for r in group), strict=True)):
            if any(not a or not safe(a) for a in arm):
                continue
            peak = max(a[6] for a in arm)
            pad = min(a[5] for a in arm)
            hits = sum(a[0] for a in arm)
            merit = (
                hits
                + 0.2 * sum(a[1] for a in arm)
                + min(pad, 0.4)
                - max(0, peak - 0.7) * 1.5
            )
            if not best or merit > best[0]:
                best = (
                    merit,
                    dict(
                        score=group[0]["gesture"],
                        code=j + 1,
                        peak=peak,
                        pad=pad,
                        hits=hits,
                    ),
                )
        if best:
            holds.append(best[1])
    return holds


def revised():
    model = fit()
    worlds = json.loads(BRANCHES.read_bytes())
    first = json.loads(FIRST.read_bytes())
    if (
        first["coordination_sha256"] != sha(MODEL)
        or [w["seed"] for w in worlds] != list(SEEDS)
        or any(w["model"] != sha(MODEL) for w in worlds)
        or [c["world"]["seed"] for c in first["cases"]] != list(range(69000, 69008))
    ):
        raise ValueError("Wrong calibration partition")
    m = model["library"]
    source = json.loads(TRAIN.read_bytes())[0]["rows"]
    counts = Counter()
    failures = Counter()
    for i in range(len(source)):
        key = shape([r["score"] for r in source[i : i + 3]])
        for w in worlds:
            x = w["main"][i]
            counts[key, x["code"]] += 1
            failures[key, x["code"]] += 1 - x["signals"][0]
        for c in first["cases"]:
            x = c["coordination"]
            code = x["decisions"][i]["code"]
            counts[key, code] += 1
            failures[key, code] += int(str(i + 1) in x["failed"])
    # Repeated misses after learning trigger a second comparison. Do not change
    # the support probes by selecting new attacks under them.
    protected = supports(first)
    held = {shape(g["score"]) for g in protected}
    pool = fit(minimum=0)["library"]
    library = {shape(g["score"]): g for g in m}
    rejected = []
    for g in pool:
        k = shape(g["score"])
        if k in held:
            continue
        bad = [
            code
            for code in range(9)
            if counts[k, code] >= 12 and failures[k, code] / counts[k, code] >= 0.24
        ]
        if not bad:
            continue
        options = [
            x
            for x in g["options"]
            if x["code"] not in bad and all(c[0] for _, c in x["samples"])
        ]
        if options:
            library[k] = dict(g, options=options)
            rejected.append(dict(score=g["score"], failed=bad))
    return dict(
        model,
        library=list(library.values()),
        rejected=rejected,
        development=sorted(set(model["development"]) | set(range(69000, 69008))),
        when=WHEN,
        rules=interventions(worlds),
        holds=protected,
        support_profiles=list(map(list, PROFILES)),
        sustain_profiles=list(map(list, OPTIONS)),
        first_sha256=sha(FIRST),
        branches_sha256=sha(BRANCHES),
        support_sha256=sha(SUPPORT),
    )


def reconstruct(model):
    return revised() if "holds" in model else fit()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path)
    a = p.parse_args()
    if a.root:
        store(
            BRANCHES, [json.loads((a.root / f"{s}.json").read_bytes()) for s in SEEDS]
        )
    model = revised()
    store(REVISED, model)
    for k in ("holds", "rules", "rejected"):
        print(k, model[k])
