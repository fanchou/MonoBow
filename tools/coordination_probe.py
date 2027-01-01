"""Post-hoc matched intervention analysis. Never import this in the player."""

import argparse
import copy
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import partial
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.adapt import calibrate, retrieve
from monobow.conditions import World, acquire
from monobow.coordination import SPAN, Coordinator, GuardedCoordinator
from monobow.debut import propose
from monobow.memory import SkillBank
from monobow.ode import verify_contacts
from monobow.phrase import HORIZON
from monobow.rehearsal import measure
from monobow.resonance import load_rules
from monobow.seek import Skill
from monobow.selective import select
from monobow.stand import clearance
from monobow.string import SR
from monobow.traction import Policy, prepare_crossings
from tools.coordination_fit import MODEL, sha, store
from tools.coordination_screen import SCREEN
from tools.debut_report import BASE, NOTES, policies
from tools.field_audit import CheckedBow, boundary
from tools.field_report import outcome
from tools.traction_fit import FROZEN, POLICY


def run(seed, root):
    files, _ = policies(True)
    source = json.loads((BASE / "recital.json").read_bytes())
    bank = SkillBank.learn(source)
    path = root / "coordination" / f"{seed}.json"
    data = json.loads(path.read_bytes())
    rate, pcm = wavfile.read(path.with_suffix(".wav"))
    policy = MODEL if data["coordination_sha256"] == sha(MODEL) else SCREEN
    if (
        rate != SR
        or data["coordination_sha256"] != sha(policy)
        or len(data["rows"]) != len(NOTES)
    ):
        raise ValueError("Missing or incompatible original take")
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
    player = (GuardedCoordinator if data.get("protect") else Coordinator)(
        json.loads(POLICY.read_bytes()), json.loads(policy.read_bytes())
    )

    def play(arm, agent, i, disable=False):
        if disable:
            bow, _ = agent.base.choose(NOTES[i : i + HORIZON], plan[i : i + HORIZON])
            decision = dict(reason="suppressed", code=0)
        else:
            bow, decision = agent.choose(NOTES[i : i + SPAN], plan[i : i + SPAN])
        row, wave, trace = measure(arm, bow, NOTES[i], bank, balanced=True)
        verify_contacts(trace, [bow], all_strings=False)
        arm.flush_poses()
        row.update(phrase=decision, bow=asdict(bow))
        agent.observe(row)
        return row, wave

    cases = []
    pos = 0
    for i, expected in enumerate(data["rows"]):
        if boundary(rig) != expected["entry"]:
            raise ValueError("Wrong replay prefix")
        d = expected["phrase"]
        if (
            (d["reason"] == "compare" and "load" in d)
            or d.get("restore")
            or "support_N" in d
        ):
            arm = rig.fork()
            agent = copy.deepcopy(player)
            if boundary(arm) != expected["entry"]:
                raise ValueError("Branch changed entry state")
            offsets = d.get("offsets", [0])
            length = min(offsets[-1] + 3, len(NOTES) - i)
            item = dict(
                first=i + 1,
                offsets=offsets,
                code=d["code"],
                applied=[outcome(r) for r in data["rows"][i : i + length]],
                without=[],
            )
            try:
                for j in range(length):
                    # Suppress this schedule only. Both paths still respond to
                    # each new attack and any later, independent decision.
                    row, _ = play(arm, agent, i + j, disable=(j == 0))
                    item["without"].append(outcome(row))
                    if abs(arm.x - data["rows"][i + j]["x_end"]) > 1e-9:
                        raise AssertionError("Different bow travel")
            except (ValueError, RuntimeError) as exc:
                item["error"] = str(exc)
            cases.append(item)
        row, wave = play(rig, player, i)
        if (
            not np.array_equal(pcm[pos : pos + len(wave)], wave)
            or boundary(rig) != expected["exit"]
            or any(v != expected[k] for k, v in row.items())
        ):
            raise RuntimeError(f"Failed to replay scene {seed}, attack {i + 1}")
        pos += len(wave)
    if pos != len(pcm):
        raise ValueError("Unexpected audio tail")
    print("matched", seed, pos, len(cases), flush=True)
    return dict(seed=seed, matched_samples=pos, matched_notes=len(NOTES), cases=cases)


def summarize(scenes):
    pairs = [x for scene in scenes for x in scene["cases"]]
    complete = [x for x in pairs if "error" not in x]
    comparisons = [
        (j, a == "ok", b == "ok")
        for x in complete
        for j, (a, b) in enumerate(zip(x["without"], x["applied"], strict=True))
    ]
    return dict(
        windows=len(pairs),
        incomplete=len(pairs) - len(complete),
        recovered=sum(b and not a for _, a, b in comparisons),
        lost=sum(a and not b for _, a, b in comparisons),
        later_recovered=sum(j > 0 and b and not a for j, a, b in comparisons),
        later_lost=sum(j > 0 and a and not b for j, a, b in comparisons),
        shifted=sum(
            x["applied"][0] == "ok"
            and x["without"][0] != "ok"
            and any(
                a == "ok" and b != "ok"
                for a, b in zip(x["without"][1:], x["applied"][1:], strict=True)
            )
            for x in complete
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, default=BASE / "coordination-probe.json")
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--first", type=int, default=64000)
    a = p.parse_args()
    with ProcessPoolExecutor(a.jobs) as pool:
        scenes = list(pool.map(partial(run, root=a.root), range(a.first, a.first + 6)))
    metrics = summarize(scenes)
    store(
        a.out,
        dict(
            format="monobow.coordination-posthoc/1",
            policy=json.loads(
                (a.root / "coordination" / f"{a.first}.json").read_bytes()
            )["coordination_sha256"],
            metrics=metrics,
            scenes=scenes,
        ),
    )
    print(metrics)
