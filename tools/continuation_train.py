"""Offline branches over three consecutive strokes from the stage XV first takes."""

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from monobow.continuation import library
from monobow.launch import clear, launch
from monobow.phrase import context, safe
from monobow.reserve import Secured
from tools.field_audit import boundary
from tools.fundamental_fit import NOTES, sha, store
from tools.launch_fit import MODEL
from tools.launch_followup import branch, prepare
from tools.launch_report import REPORT
from tools.launch_train import play
from tools.launch_trial import BLOCK


def starting_points(cases):
    """Only historical data determine where to spend the offline rollouts."""
    losses, exposed = Counter(), set()
    for c in cases:
        case = c["launch"]
        if case["completed"]:
            losses.update(int(j) - 1 for j in case["failed"])
            exposed.update(j - 1 for j in case["altered"])
    offered = {i for i, n in losses.items() if n >= 3 and 2 <= i <= len(NOTES) - 3}
    return offered, exposed


def attempt(rig, bank, player, observer, i, plan, b, ref):
    """Use the parent's controller, including updated feedback, after one change."""
    if not clear(player.scan, player.swivel, player.previous, b, plan[i + 1], rig.x):
        return dict(error="clearance")
    arm, actor = branch(rig, player, observer)
    results = []
    for k in range(i, i + 3):
        if k > i:
            actor.path(b, arm.x)
            b, _ = actor.choose(NOTES[k : k + 3], plan[k : k + 3])
        try:
            row, _, current = play(arm, b, NOTES[k], bank)
        except (ValueError, RuntimeError) as exc:
            return dict(error=str(exc), results=results)
        current["end"] = arm.x
        results.append(current)
        if not safe(current["signals"]) or (ref[k] and not row["passed"]):
            return dict(error="regression", results=results)
        actor.observe(row)
    return dict(results=results)


def collect(
    case, root, offered, exposed, *, parent=MODEL, arm="launch", choices=library
):
    seed = case["seed"]
    ref = case[arm]
    if not ref["completed"]:
        store(root / f"{seed}.json", dict(seed=seed, rejection=ref["error"]))
        return seed, 0
    rig, bank, plan, player, observer = prepare(seed, parent)
    passed = [str(i + 1) not in ref["failed"] for i in range(len(NOTES))]
    digest = hashlib.sha256()
    rows = []
    count = 0
    previous = None
    # Check integrated travel against the unmodified parent after it finishes.
    goals = []
    for i, n in enumerate(NOTES):
        args = NOTES[i : i + 3], plan[i : i + 3]
        player.path(previous, rig.x)
        b, info = player.choose(*args)
        item = dict(
            score=context(*args)[0],
            entry=boundary(rig),
            actual=info.get("launch", {}).get("spec"),
        )
        if i in offered or i in exposed:
            original, _ = Secured.choose(player, *args)
            candidates = []
            if item["actual"] and b != original:
                candidates.append(([], original))
            if i in offered:
                for spec in choices(original):
                    change = launch(original, spec)
                    if change != b and change != original:
                        candidates.append((list(spec), change))
            item["trials"] = []
            for spec, c in candidates:
                trial = attempt(rig, bank, player, observer, i, plan, c, passed)
                item["trials"].append(dict(spec=spec, **trial))
                count += 1
            if boundary(rig) != item["entry"]:
                raise ValueError("Mutated parent")
            if i in offered:
                print(
                    seed,
                    i + 1,
                    len(candidates),
                    sum("error" not in t for t in item["trials"]),
                    flush=True,
                )
        row, wave, result = play(rig, b, n, bank)
        if bool(row["passed"]) != passed[i] or result["low"] != ref["early"][i]["low"]:
            raise ValueError("Reference outcome changed")
        digest.update(wave.tobytes())
        goals.append(rig.x)
        item["base"] = result
        rows.append(item)
        previous = b
        player.observe(row)
    rig.joint_report()
    if digest.hexdigest() != ref["pcm"]:
        raise ValueError("Different full recording")
    for i, item in enumerate(rows):
        for trial in item.get("trials", []):
            for k, q in enumerate(trial.get("results", []), i):
                if abs(q.pop("end") - goals[k]) > 1e-9:
                    raise ValueError("Different bow endpoints")
    store(
        root / f"{seed}.json",
        dict(seed=seed, policy=sha(parent), pcm=ref["pcm"], rows=rows),
    )
    return seed, count


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=16)
    a = p.parse_args()
    data = json.loads(REPORT.read_bytes())
    cases = data["cases"]
    if tuple(c["seed"] for c in cases) != BLOCK or data["policy"] != sha(MODEL):
        raise ValueError("Incomplete development roster")
    offered, exposed = starting_points(cases)
    a.root.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        for result in pool.map(
            partial(collect, root=a.root, offered=offered, exposed=exposed), cases
        ):
            print("done", result, flush=True)


if __name__ == "__main__":
    main()
