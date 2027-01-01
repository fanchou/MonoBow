"""Development only: replay matched multi-stroke pressure schedules."""

import argparse
import copy
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from monobow.adapt import calibrate, retrieve
from monobow.conditions import World, acquire
from monobow.coordination import MEMORY, RECIPES, adjust
from monobow.debut import propose
from monobow.memory import SkillBank
from monobow.ode import verify_contacts
from monobow.phrase import HORIZON, Phrase, context, signals
from monobow.rehearsal import measure
from monobow.resonance import load_rules
from monobow.seek import Skill
from monobow.selective import select
from monobow.stand import clearance
from monobow.traction import Policy, prepare_crossings
from monobow.train import write
from tools.debut_report import BASE, NOTES, policies
from tools.field_audit import CheckedBow, boundary
from tools.traction_fit import FROZEN, POLICY

SEEDS = tuple(range(63000, 63014))


def segments():
    losses = Counter()
    for name in ("traction", "traction-confirm"):
        for c in json.loads((BASE / f"{name}.json").read_bytes())["cases"]:
            for mode in ("control", "traction"):
                losses.update(int(n) - 1 for n in c[mode]["failed"])
    # Cluster recurring trouble within three attacks. Observe at least two
    # subsequent strokes after the last modified attack in every comparison.
    risk = sorted(i for i, n in losses.items() if n >= 4 and 1 <= i < len(NOTES) - 2)
    result = {}
    while risk:
        first = risk[0]
        offsets = [i - first for i in risk if i - first < 3]
        result[first] = offsets
        risk = risk[len(offsets) :]
    return result


def stroke(rig, player, bank, plan, i, history, code):
    b, _ = player.choose(NOTES[i : i + HORIZON], plan[i : i + HORIZON])
    bow = adjust(b, plan[i], code, history)
    row, _, trace = measure(rig, bow, NOTES[i], bank, balanced=True)
    verify_contacts(trace, [bow], all_strings=False)
    rig.flush_poses()
    player.observe(row)
    reading = signals(row)
    history.append(reading)
    return dict(
        signals=reading,
        load=bow.stroke.load,
        accent=bow.stroke.accent,
        original=b.stroke.load,
        x=rig.x,
    )


def collect(seed, root):
    files, _ = policies(True)
    source = json.loads((BASE / "recital.json").read_bytes())
    bank = SkillBank.learn(source)
    rig, _ = acquire(
        World.draw(seed), Skill(**source["pickup"]["skill"]), factory=CheckedBow
    )
    probes = calibrate(rig, bank, files["profile"]["recipes"])
    ref = retrieve(files["profile"], NOTES, bank, rig.travel_limit)
    plan, _, _ = select(files["policy"], ref, NOTES, probes, bank.data["stations"])
    plan, _ = propose(files["debut"], NOTES, plan)
    plan, poses = clearance(rig.target, rig.yaw, plan, 0.24)
    rig.score_swivel = poses[-1]["swivel"]
    plan = prepare_crossings(plan)
    rig.tone_rules = load_rules(files["tone"])
    rig.track_vibrato = rig.guard_tone = True
    rig.traction = Policy(json.loads(FROZEN.read_bytes()), conservative=True)
    player = Phrase(json.loads(POLICY.read_bytes()))
    groups = segments()
    history, main, examples = [], [], []
    for i in range(len(NOTES)):
        if i in groups:
            offsets = groups[i]
            span = offsets[-1] + 3
            start = boundary(rig)
            sample = dict(
                first=i + 1,
                entry=start,
                offsets=offsets,
                score=context(NOTES[i : i + span], plan[i : i + span]),
                recent=history[-MEMORY:],
                trials=[],
            )
            for code in range(1, len(RECIPES) + 1):
                arm = rig.fork()
                if boundary(arm) != start:
                    raise RuntimeError("Branch state mismatch")
                other = copy.deepcopy(player)
                prev = history[-MEMORY:]
                attempt = dict(code=code, rows=[])
                try:
                    for j in range(span):
                        attempt["rows"].append(
                            stroke(
                                arm,
                                other,
                                bank,
                                plan,
                                i + j,
                                prev,
                                code if j in offsets else 0,
                            )
                        )
                except (RuntimeError, ValueError) as exc:
                    attempt["error"] = str(exc)
                sample["trials"].append(attempt)
            if boundary(rig) != start:
                raise RuntimeError("Development trial changed the parent")
            examples.append(sample)
            print(seed, i + 1, len(examples), flush=True)
        main.append(stroke(rig, player, bank, plan, i, history, 0))
    write(
        root / f"{seed}.json",
        dict(seed=seed, probes=probes, main=main, examples=examples),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=7)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    print(segments(), flush=True)
    with ProcessPoolExecutor(args.jobs) as pool:
        list(pool.map(partial(collect, root=args.out), SEEDS))
