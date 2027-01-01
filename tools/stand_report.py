"""Audit a separate post-collision experiment without replacing the rejected take."""

import argparse
import json
from pathlib import Path

import numpy as np

from monobow.adapt import retrieve
from monobow.debut import propose
from monobow.memory import SkillBank
from monobow.resonance import load_rules
from monobow.selective import select
from monobow.stand import clearance
from monobow.train import write
from tools.adaptation_report import preview, render
from tools.debut_fit import BASE
from tools.debut_report import policies
from tools.field_report import NOTES
from tools.resonance_report import interventions, verify_phase
from tools.selection_report import verify_take


def collect(path):
    data = json.loads(path.read_bytes())
    original = json.loads((BASE / "debut-confirm.json").read_bytes())
    source = next(c for c in original["cases"] if c["world"] == data["world"])
    if (
        source["debut"]["completed"]
        or not source["debut"]["error"].startswith("Collision ")
        or any(data[k] != source[k] for k in ("pickup", "probes", "decisions"))
        or data["mode"] != "debut"
        or not data["track_vibrato"]
        or not data["guard_tone"]
    ):
        raise ValueError("Not a matched clearance retest")
    files, keys = policies(revised=True)
    if any(data[k] != v for k, v in keys.items()):
        raise ValueError("Different frozen model")
    bank = SkillBank.learn(json.loads((BASE / "recital.json").read_bytes()))
    shared = retrieve(files["profile"], NOTES, bank, 0.179)
    actions, _, decisions = select(
        files["policy"], shared, NOTES, data["probes"], bank.data["stations"]
    )
    plan, changes = propose(files["debut"], NOTES, actions)
    scan = data["scan"]
    limit = data.get("swivel_limit", 0.24)
    adjusted, attempts = clearance(np.array(scan["target"]), scan["yaw"], plan, limit)
    if (
        attempts != data["postures"]
        or decisions != data["decisions"]
        or changes != data["changes"]
    ):
        raise ValueError("Different scan or controller")
    take = verify_take(data, path, adjusted, [], bank)
    if not take["completed"]:
        raise ValueError("Incomplete retest")
    rules = load_rules(files["tone"])
    interventions(path, data, rules)
    verify_phase(path, data, rules, bank)
    return dict(
        format="monobow.stand/1",
        seed=source["world"]["seed"],
        scan=scan,
        swivel_limit=limit,
        original_error=source["debut"]["error"],
        postures=attempts,
        adjusted=[
            i for i, (a, b) in enumerate(zip(plan, adjusted, strict=True), 1) if a != b
        ],
        take=take,
        **keys,
    )


def compare_trials(paths):
    """Keep every supplemental take. Prefer intact five-finger support,
    then notes passed. No credit is transferred to the initial test."""
    results = [collect(p) for p in paths]
    if len({r["swivel_limit"] for r in results}) != len(results) or any(
        r["scan"] != results[0]["scan"] or r["seed"] != results[0]["seed"]
        for r in results
    ):
        raise ValueError("Expected distinct budgets with a common observation")
    winner = max(
        range(len(paths)),
        key=lambda i: (
            results[i]["take"]["error"] is None,
            -results[i]["take"]["unloaded"],
            results[i]["take"]["accepted"],
        ),
    )
    return dict(
        results[winner], alternatives=[r for i, r in enumerate(results) if i != winner]
    ), paths[winner]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, default=BASE / "debut-clearance.json")
    parser.add_argument(
        "--recordings", type=Path, help="Original confirmation pair for audio previews"
    )
    parser.add_argument("--html", type=Path)
    args = parser.parse_args()
    result, chosen = compare_trials(args.trial)
    write(args.out, result)
    if args.html:
        data = json.loads((BASE / "debut-confirm.json").read_bytes())
        clips = (
            {"clearance": preview(chosen.with_suffix(".wav"), result["take"]["pcm"])}
            if args.recordings
            else {}
        )
        render(
            dict(data, revised=True, retest=result),
            args.html,
            args.recordings,
            modes=("control", "debut"),
            page="debut.html",
            extra=clips,
        )
