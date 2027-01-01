"""Rotation of approach techniques across development scenes."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from monobow.adapt import calibrate, retrieve
from monobow.conditions import World, acquire
from monobow.debut import propose
from monobow.fundamental import approach
from monobow.landing import ACTIONS, contact, land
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
from tools.field_audit import CheckedBow
from tools.traction_fit import FROZEN, POLICY


def setup(seed):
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
    return rig, bank, plan, player


def collect(seed, root, line, shortlist):
    rig, bank, plan, player = setup(seed)
    rows = []
    for i, n in enumerate(NOTES):
        window = NOTES[i : i + HORIZON], plan[i : i + HORIZON]
        b, _ = player.choose(*window)
        if shortlist:
            code = 1 + 4 * (shortlist - 1) + (seed + i // 3) % 4
            bow = approach(b, code)
        elif line:
            code = (seed + 5 * (i // 3)) % 16
            bow = contact(b, code)
        else:
            code = (seed + 7 * i + i * i * 2) % len(ACTIONS)
            bow = land(b, code, pilot=True)
        row, _, trace = measure(rig, bow, n, bank, balanced=True)
        verify_contacts(trace, [bow], all_strings=False)
        rig.flush_poses()
        player.observe(row)
        rows.append(
            dict(
                score=context(*window)[0],
                code=code if bow != b else 0,
                signals=signals(row),
                timing=row["audio"]["timing"],
                onset=row["audio"]["attack_ms"],
                events=[e["kind"] for e in row["events"]],
            )
        )
        if len(rows) % 32 == 0:
            print(seed, len(rows), sum(x["signals"][0] for x in rows), flush=True)
    rig.joint_report()
    write(
        root / f"{seed}.json",
        dict(seed=seed, rows=rows, line=line, shortlist=shortlist),
    )
    return seed, sum(x["signals"][0] for x in rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=16)
    p.add_argument("--line", action="store_true")
    p.add_argument("--shortlist", type=int, choices=(1, 2), default=0)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        for res in pool.map(
            partial(collect, root=a.out, line=a.line, shortlist=a.shortlist),
            range(68000, 68016),
        ):
            print(res, flush=True)
