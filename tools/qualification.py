"""Audit the entire, predeclared candidate-only qualification block."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import partial
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.adapt import retrieve
from monobow.conditions import World
from monobow.debut import propose
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.resonance import load_rules
from monobow.selective import select
from monobow.stand import clearance
from monobow.string import SR
from monobow.traction import Policy, prepare_crossings
from tools.debut_report import BASE, NOTES, policies
from tools.fundamental_fit import FROZEN, POLICY, sha, store
from tools.fundamental_report import Check, runs
from tools.recovery_fit import REVISED
from tools.traction_report import command_check, verify_take

SEEDS = tuple(range(73000, 73016))
REPORT = BASE / "fundamental-qualification.json"


def examine(seed, root, *, review=None):
    path = root / f"{seed}.json"
    data = json.loads(path.read_bytes())
    check = Check(REVISED)
    files, hashes = policies(True)
    hashes.update(
        phrase_sha256=sha(POLICY),
        traction_sha256=sha(FROZEN),
        coordination_sha256=review.digest if review else check.digest,
    )
    if (
        data["world"] != json.loads(json.dumps(asdict(World.draw(seed))))
        or seed in check.model["development"]
        or (
            review is not None
            and hasattr(review, "model")
            and seed in review.model["development"]
        )
        or any(data[k] != v for k, v in hashes.items())
        or "practice" in data
        or data["mode"] != "debut"
        or not all(data[k] for k in ("guard_tone", "track_vibrato", "settle"))
        or data.get("protect")
        or data.get("supplemental")
        or data.get("prepare_release")
        or any("without_tone" in r or "without_feedback" in r for r in data["rows"])
    ):
        raise ValueError("Invalid qualification trial")
    source = json.loads((BASE / "recital.json").read_bytes())
    if not data["rows"]:
        from monobow.conditions import acquire
        from monobow.seek import Skill
        from tools.field_audit import CheckedBow

        if data["passed"] or data.get("pickup") or path.with_suffix(".wav").exists():
            raise ValueError("Unexpected empty performance")
        try:
            acquire(
                World.draw(seed), Skill(**source["pickup"]["skill"]), factory=CheckedBow
            )
        except (ValueError, RuntimeError) as exc:
            if str(exc) != data.get("error"):
                raise ValueError("Unmatched pickup rejection") from exc
            return dict(
                seed=seed,
                completed=False,
                passed=False,
                played=0,
                accepted=0,
                failed={},
                error=str(exc),
            )
        raise ValueError("Failed pickup could not be reproduced")
    if len(data["probes"]) != 4 or data["swivel_limit"] != 0.24:
        raise ValueError("Invalid preparation")
    bank = SkillBank.learn(source)
    shared = retrieve(files["profile"], NOTES, bank, 0.179)
    plan, _, decisions = select(
        files["policy"], shared, NOTES, data["probes"], bank.data["stations"]
    )
    plan, changes = propose(files["debut"], NOTES, plan)
    scan = data["scan"]
    plan, poses = clearance(np.array(scan["target"]), scan["yaw"], plan, 0.24)
    if (
        changes != data["changes"]
        or decisions != data["decisions"]
        or poses != data["postures"]
    ):
        raise ValueError("Preparation mismatch")
    phrase = json.loads(POLICY.read_bytes())
    launch = None
    if review and hasattr(review, "launch_player"):
        launch = review.launch_player(phrase, scan, poses[-1]["swivel"])
    expected, history = check.replay(
        data["rows"], prepare_crossings(plan), phrase, launch=launch
    )
    result = verify_take(data, path, expected, [], bank)
    if not result["completed"]:
        raise ValueError("Incomplete qualification")
    wave = wavfile.read(path.with_suffix(".wav"))[1]
    rules = load_rules(files["tone"])
    policy = Policy(json.loads(FROZEN.read_bytes()), conservative=True)
    pos = 0
    for i, (n, r) in enumerate(zip(NOTES, data["rows"], strict=True)):
        end = pos + round(n.duration * SR)
        checks = command_check(
            wave[pos:end],
            r,
            n,
            bank,
            rules,
            policy,
            recovery_rules=check.recovery_rules,
            decay=review.bind(i, data["rows"]) if review else None,
            confirm=review.confirm if review else False,
        )
        if review:
            review.record(i, r, checks, wave[pos:end])
        pos = end
    if pos != len(wave):
        raise ValueError("Extra samples")
    if review:
        review.finish(result, history)
    result.update(
        seed=seed,
        links=history["links"],
        minimum_N=min(history["minimum_N"]),
        diagnostics=history["diagnostics"],
        runs=runs([r["passed"] for r in data["rows"]]),
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, default=REPORT)
    p.add_argument("--jobs", type=int, default=6)
    a = p.parse_args()
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        results = list(pool.map(partial(examine, root=a.root), SEEDS))
    store(
        a.out,
        dict(
            format="monobow.qualification/1",
            policy=sha(REVISED),
            gate=GATES,
            results=results,
        ),
    )
    for r in results:
        print(r["seed"], r["accepted"], r["passed"], r["failed"])
