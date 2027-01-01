"""Post-hoc replay of one decision and its two successors, outside evaluation."""

import argparse
import copy
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.adapt import calibrate, retrieve
from monobow.conditions import World, acquire
from monobow.debut import propose
from monobow.memory import SkillBank
from monobow.ode import verify_contacts
from monobow.phrase import HORIZON, Phrase
from monobow.rehearsal import measure
from monobow.resonance import load_rules
from monobow.seek import Skill
from monobow.selective import select
from monobow.stand import clearance
from monobow.string import SR
from monobow.traction import Policy, prepare_crossings
from monobow.train import write
from tools.debut_report import BASE, NOTES, policies
from tools.field_audit import CheckedBow, boundary
from tools.field_report import outcome
from tools.traction_fit import FROZEN, POLICY


def replay_scene(seed, *, root, targets):
    """Match all original samples and boundaries before interpreting alternatives."""
    files, _ = policies(True)
    source = json.loads((BASE / "recital.json").read_bytes())
    bank = SkillBank.learn(source)
    path = root / "traction" / f"{seed}.json"
    original = json.loads(path.read_bytes())
    rate, pcm = wavfile.read(path.with_suffix(".wav"))
    if not original.get("settle") or rate != SR or original["world"]["seed"] != seed:
        raise ValueError("Expected a revised first take")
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

    def play(instrument, agent, i, skip_phrase=False):
        bow, _ = agent.choose(NOTES[i : i + HORIZON], plan[i : i + HORIZON])
        if skip_phrase:
            bow = plan[i]
        row, audio, trace = measure(instrument, bow, NOTES[i], bank, balanced=True)
        verify_contacts(trace, [bow], all_strings=False)
        instrument.flush_poses()
        agent.observe(row)
        return dict(
            note=i + 1,
            load=bow.stroke.load,
            result=outcome(row),
            hits=row["audio"]["hits"],
            fundamental=row["audio"]["fundamental"],
            slip_mm=row["slip_mm"],
            min_N=row["load_N"],
            events=[e["kind"] for e in row["events"]],
        ), audio

    pos = 0
    forks, live = {}, []
    for i in range(max(targets) + HORIZON - 1):
        expected = original["rows"][i]
        if boundary(rig) != expected["entry"]:
            raise RuntimeError("Original entry state was not reproduced")
        if i + 1 in targets:
            forks[i + 1] = (rig.fork(), copy.deepcopy(player))
        row, wave = play(rig, player, i)
        if (
            not np.array_equal(pcm[pos : pos + len(wave)], wave)
            or boundary(rig) != expected["exit"]
            or row["result"] != outcome(expected)
        ):
            raise RuntimeError("Original performance was not reproduced")
        live.append(row)
        pos += len(wave)
    cases = []
    for start, (state, agent) in forks.items():
        variants = {"original": live[start - 1 : start - 1 + HORIZON]}
        for mode in ("no_phrase", "no_capture", "neither"):
            branch, alternate = state.fork(), copy.deepcopy(agent)
            rows = []
            if boundary(branch) != original["rows"][start - 1]["entry"]:
                raise RuntimeError("Branch drift before action")
            for j in range(HORIZON):
                branch.traction = (
                    None if j == 0 and mode != "no_phrase" else rig.traction
                )
                try:
                    row, _ = play(
                        branch,
                        alternate,
                        start - 1 + j,
                        j == 0 and mode != "no_capture",
                    )
                except (ValueError, RuntimeError) as exc:
                    rows.append(dict(note=start + j, result="unsafe", error=str(exc)))
                    break
                rows.append(row)
            variants[mode] = rows
        cases.append(dict(start=start, variants=variants))
    return dict(seed=seed, matched_samples=pos, matched_notes=len(live), cases=cases)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--notes", type=int, nargs="+", default=[10, 11])
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    if not 1 <= min(args.notes) <= max(args.notes) <= len(NOTES) - HORIZON + 1:
        p.error("Expected one or more notes with two successors")
    run = partial(replay_scene, root=args.root, targets=args.notes)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        scenes = list(pool.map(run, range(62000, 62006)))
    for scene in scenes:
        for case in scene["cases"]:
            print(
                scene["seed"],
                case["start"],
                {k: [r["result"] for r in v] for k, v in case["variants"].items()},
            )
    write(args.out, dict(format="monobow.traction-posthoc/1", scenes=scenes))


if __name__ == "__main__":
    main()
