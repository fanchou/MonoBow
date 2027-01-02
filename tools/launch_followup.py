"""Post-hoc single-action ablation. Never used in a qualifying performance."""

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import copy
from functools import partial
from pathlib import Path

from monobow.continuation import performer
from monobow.decay import Decay
from monobow.launch import clear
from monobow.reserve import Secured, recovery
from tools.field_audit import boundary
from tools.fundamental_fit import BASE, NOTES, POLICY, sha, store
from tools.landing_train import setup
from tools.launch_fit import MODEL
from tools.launch_report import REPORT
from tools.launch_train import play

FOLLOWUP = BASE / "launch-followup.json"


def priority(cases):
    """Most new misses immediately after an executed launch, earliest breaks ties."""
    counts = Counter()
    for case in cases:
        a, b = case["control"], case["launch"]
        if a["completed"] and b["completed"]:
            for j in b["altered"]:
                if str(j + 1) in b["failed"] and str(j + 1) not in a["failed"]:
                    counts[j] += 1
    if counts:
        j = max(counts, key=lambda k: (counts[k], -k))
        return j, counts[j]
    return None


def bind(rig, player, observer):
    rig.traction.recovery = partial(recovery, player.rules)
    rig.traction.confirm = True
    rig.traction.decay = lambda cue: observer.choose(cue, player.history)


def prepare(seed, model=MODEL):
    rig, bank, plan, _ = setup(seed)
    scan = dict(target=rig.target.tolist(), yaw=rig.yaw)
    data = json.loads(model.read_bytes())
    player = performer(json.loads(POLICY.read_bytes()), data, scan, rig.score_swivel)
    observer = Decay(data["decay"])
    bind(rig, player, observer)
    return rig, bank, plan, player, observer


def branch(rig, player, observer):
    arm = rig.fork()
    actor = copy(player)
    actor.base = copy(player.base)
    actor.base.history = list(player.base.history)
    actor.history = list(player.history)
    bind(arm, actor, observer)
    if boundary(arm) != boundary(rig):
        raise ValueError("Unmatched branch")
    return arm, actor


def follow(seed, root, j):
    raw = json.loads((root / "launch" / f"{seed}.json").read_bytes())
    if raw["world"]["seed"] != seed or raw["coordination_sha256"] != sha(MODEL):
        raise ValueError("Unmatched parent")
    rig, bank, plan, player, observer = prepare(seed)
    previous = None
    digest = hashlib.sha256()
    original = []
    alternative = []
    active = False
    for i, n in enumerate(NOTES[: j + 2]):
        args = NOTES[i : i + 3], plan[i : i + 3]
        player.path(previous, rig.x)
        b, info = player.choose(*args)
        old = raw["rows"][i]
        if old["phrase"] != info or old["entry"] != boundary(rig):
            raise ValueError("Controller or incoming state changed")
        if i == j - 1:
            if not info.get("launch", {}).get("spec"):
                return dict(seed=seed, reason="retained")
            arm, actor = branch(rig, player, observer)
            c, _ = Secured.choose(actor, *args)
            if c == b:
                raise ValueError("No intervention")
            if not clear(actor.scan, actor.swivel, previous, c, plan[i + 1], arm.x):
                return dict(seed=seed, reason="clearance")
            active = True
        elif active:
            actor.path(c, arm.x)
            c, _ = actor.choose(*args)
        row, wave, result = play(rig, b, n, bank)
        digest.update(wave.tobytes())
        if (
            old["exit"] != boundary(rig)
            or row["audio"] != old["audio"]
            or row["passed"] != old["passed"]
        ):
            raise ValueError("Recorded outcome changed")
        if active:
            original.append(result)
            try:
                other, _, trial = play(arm, c, n, bank)
            except (RuntimeError, ValueError) as e:
                return dict(seed=seed, reason=str(e), at=i + 1)
            if abs(arm.x - rig.x) > 1e-9:
                raise ValueError("Different travel")
            alternative.append(trial)
            actor.observe(other)
        player.observe(row)
        previous = b
    return dict(
        seed=seed,
        entry=raw["rows"][j - 1]["entry"],
        prefix_through_end=digest.hexdigest(),
        original=original,
        without=alternative,
    )


def summarize(rows):
    paired = [r for r in rows if "without" in r]
    return dict(
        attempted=len(rows),
        matched=len(paired),
        **{
            side: [sum(r[side][i]["signals"][0] for r in paired) for i in range(3)]
            for side in ("original", "without")
        },
        rescued=[
            sum(
                r["without"][i]["signals"][0] > r["original"][i]["signals"][0]
                for r in paired
            )
            for i in range(3)
        ],
        harmed=[
            sum(
                r["without"][i]["signals"][0] < r["original"][i]["signals"][0]
                for r in paired
            )
            for i in range(3)
        ],
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=16)
    args = p.parse_args()
    data = json.loads(REPORT.read_bytes())
    found = priority(data["cases"])
    if not found or data["policy"] != sha(MODEL):
        raise ValueError("Missing matched intervention")
    j, excess = found
    seeds = [c["seed"] for c in data["cases"] if c["launch"]["completed"]]
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(partial(follow, root=args.root, j=j), seeds))
    stats = summarize(rows)
    store(
        FOLLOWUP,
        dict(
            report=sha(REPORT), note=j, new_misses_next=excess, stats=stats, rows=rows
        ),
    )
    print(j, excess, stats)


if __name__ == "__main__":
    main()
