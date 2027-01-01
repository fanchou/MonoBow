"""Train on paired real three-note continuations, isolated from performance."""

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from monobow.adapt import calibrate, retrieve
from monobow.conditions import World, acquire
from monobow.debut import propose
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.ode import verify_contacts
from monobow.phrase import (
    ACTIONS,
    FORMAT,
    HORIZON,
    context,
    distances,
    evaluate,
    pressure,
    safe,
    shape,
    signals,
    state,
    utility,
)
from monobow.rehearsal import measure
from monobow.resonance import load_rules
from monobow.seek import Skill
from monobow.selective import select
from monobow.stand import clearance
from monobow.train import write
from tools.debut_report import BASE, NOTES, policies
from tools.field_audit import CheckedBow


def windows():
    losses = Counter()
    for name in ("debut", "debut-confirm"):
        for c in json.loads((BASE / f"{name}.json").read_bytes())["cases"]:
            if len(c["debut"]["signals"]) == len(NOTES):
                losses.update(int(i) - 1 for i in c["debut"]["failed"])
    return sorted(i for i, n in losses.most_common(18) if 2 <= i < len(NOTES) - 2)


def play(rig, bank, n, b):
    r, _, t = measure(rig, b, n, bank, balanced=True)
    rig.flush_poses()
    verify_contacts(t, [b], all_strings=False)
    return signals(r)


def experiment(seed, folder):
    files, _ = policies(True)
    source = json.loads((BASE / "recital.json").read_bytes())
    bank = SkillBank.learn(source)
    rig, _ = acquire(
        World.draw(seed), Skill(**source["pickup"]["skill"]), factory=CheckedBow
    )
    profile = files["profile"]
    probes = calibrate(rig, bank, profile["recipes"])
    ref = retrieve(profile, NOTES, bank, rig.travel_limit)
    plan, _, _ = select(files["policy"], ref, NOTES, probes, bank.data["stations"])
    plan, _ = propose(files["debut"], NOTES, plan)
    plan, postures = clearance(rig.target, rig.yaw, plan, 0.24)
    rig.score_swivel = postures[-1]["swivel"]
    rig.tone_rules = load_rules(files["tone"])
    rig.guard_tone = rig.track_vibrato = True
    starts = windows()
    history = []
    examples = []
    for i, (note, b) in enumerate(zip(NOTES, plan, strict=True)):
        if i in starts:
            item = dict(start=i, alternatives={})
            for action in ACTIONS:
                first = pressure(b, action)
                if first == b:
                    continue
                clone = rig.fork()
                try:
                    future = [
                        play(clone, bank, NOTES[i + j], cmd)
                        for j, cmd in enumerate((first, *plan[i + 1 : i + 3]))
                    ]
                    item["alternatives"][str(action)] = future
                except (RuntimeError, ValueError) as exc:
                    item["alternatives"][str(action)] = dict(error=str(exc))
            examples.append(item)
            print(seed, i + 1, len(examples), flush=True)
        history.append(play(rig, bank, note, b))
    result = dict(
        seed=seed,
        probes=probes,
        history=history,
        examples=examples,
        scan=dict(target=rig.target.tolist(), yaw=rig.yaw),
    )
    write(folder / f"{seed}.json", result)


TRAIN = BASE / "phrase-training.json"
POLICY = BASE / "phrase-policy.json"
SEEDS = tuple(range(58000, 58006))


def training(folder):
    _, hashes = policies(True)
    worlds = [json.loads((folder / f"{s}.json").read_bytes()) for s in SEEDS]
    return dict(gate=GATES, **hashes, worlds=worlds)


def examples(data):
    files, hashes = policies(True)
    if (
        data["gate"] != GATES
        or any(data[k] != v for k, v in hashes.items())
        or [w["seed"] for w in data["worlds"]] != list(SEEDS)
    ):
        raise ValueError("Wrong development scenes or policies")
    bank = SkillBank.learn(json.loads((BASE / "recital.json").read_bytes()))
    base = retrieve(files["profile"], NOTES, bank, 0.179)
    model = []
    for world in data["worlds"]:
        history = world["history"]
        if (
            len(history) != len(NOTES)
            or [r["start"] for r in world["examples"]] != windows()
        ):
            raise ValueError("Incomplete development sample")
        ref, _, _ = select(
            files["policy"], base, NOTES, world["probes"], bank.data["stations"]
        )
        plan, _ = propose(files["debut"], NOTES, ref)
        # Include any contact-line shift in the scanned reference.
        scan = world["scan"]
        plan, _ = clearance(np.array(scan["target"]), scan["yaw"], plan, 0.24)
        for row in world["examples"]:
            i = row["start"]
            score = context(NOTES[i : i + HORIZON], plan[i : i + HORIZON])
            control = history[i : i + HORIZON]
            if set(row["alternatives"]) != {
                str(a) for a in ACTIONS if pressure(plan[i], a) != plan[i]
            }:
                raise ValueError("Missing pressure trial")
            effects = {}
            for a, out in row["alternatives"].items():
                if isinstance(out, dict) or not all(map(safe, out)):
                    effects[a] = "unsafe"
                else:
                    effects[a] = [
                        round(utility(x) - utility(y), 7)
                        for x, y in zip(out, control, strict=True)
                    ]
            if not all(map(safe, history[max(0, i - HORIZON) : i])):
                continue
            model.append(
                (
                    world["seed"],
                    dict(score=score, state=state(history[:i]), effects=effects),
                )
            )
    return model, files["debut"]["development"], hashes


def validation(model):
    """Hold out an entire development world, including overlapping windows."""
    sets = []
    for seed, e in model:
        neighbors = [
            (distances(e["state"], e["score"], other), other["effects"])
            for s, other in model
            if s != seed and shape(e["score"]) == shape(other["score"])
        ]
        sets.append((e, neighbors))

    def assess(width, threshold):
        changes = won = lost = unsafe = 0
        for e, neighbors in sets:
            if e["state"][-1][3] >= 1.85:
                continue
            choice, _ = evaluate(neighbors, width, threshold)
            effect = e["effects"].get(str(choice))
            if effect is None:
                continue
            changes += 1
            if effect == "unsafe":
                unsafe += 1
                continue
            won += sum(x > 0.5 for x in effect)
            lost += sum(x < -0.5 for x in effect)
        return dict(
            width=width,
            threshold=threshold,
            changed=changes,
            gained=won,
            lost=lost,
            unsafe=unsafe,
        )

    return [
        assess(w, t) for w in (1.0, 2.0, 4.0, 8.0) for t in (0.04, 0.12, 0.21, 0.33)
    ]


def fit(raw):
    model, development, hashes = examples(json.loads(raw))
    grid = validation(model)
    optimal = max(
        grid,
        key=lambda r: (
            r["gained"] - r["lost"] - 4 * r["unsafe"],
            -r["lost"],
            -r["changed"],
        ),
    )
    return dict(
        format=FORMAT,
        gate=GATES,
        horizon=HORIZON,
        **hashes,
        training_sha256=hashlib.sha256(raw).hexdigest(),
        development=sorted(set(development) | set(SEEDS) | set(range(57000, 57006))),
        validation=grid,
        params={k: optimal[k] for k in ("width", "threshold")},
        examples=[e for _, e in model],
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, help="Run the six development worlds")
    p.add_argument(
        "--from-runs", type=Path, help="Collect the saved development worlds and fit"
    )
    p.add_argument("--jobs", type=int, default=1)
    a = p.parse_args()
    if a.out:
        a.out.mkdir(parents=True, exist_ok=False)
        with ProcessPoolExecutor(a.jobs) as pool:
            list(pool.map(partial(experiment, folder=a.out), SEEDS))
        return
    if a.from_runs:
        write(TRAIN, training(a.from_runs))
    policy = fit(TRAIN.read_bytes())
    write(POLICY, policy)
    print(policy["params"], len(policy["examples"]), "paired windows")


if __name__ == "__main__":
    main()
