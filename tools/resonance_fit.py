"""Branch only on development instruments to learn a within-note response."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from monobow.adapt import retrieve
from monobow.conditions import World, acquire
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.ode import verify_contacts
from monobow.rehearsal import measure
from monobow.resonance import DECIDE_MS, FORMAT, eligible, load_rules
from monobow.seek import Skill
from monobow.selective import select
from monobow.train import write
from tools.field_audit import CheckedBow
from tools.field_report import NOTES, outcome

BASE = Path("evidence")
PREFIX = 35


def proposals():
    # Vary lateral sweep, normal load after the sweep and acceleration
    # together. Include a pressure-only control.
    return [
        dict(offset_mm=d, pressure_N=p, swing=v, threshold=GATES["fundamental_min"])
        for d, p, v in [
            (0, 0.105, 0),
            (-8, 0.105, 0),
            (8, 0.105, 0),
            (-11, 0.095, -0.6),
            (11, 0.095, -0.6),
            (-6, 0.074, 0.65),
            (6, 0.074, 0.65),
            (-9, 0.14, 0.5),
            (9, 0.14, 0.5),
        ]
    ]


def result(row):
    a = row["audio"]
    return dict(
        outcome=outcome(row),
        stable=a["stable"],
        fundamental=a["fundamental"],
        score=a["score"],
        slip_mm=row["slip_mm"],
        peak_N=row["peak_N"],
    )


def collect(case, out):
    seed = case["world"]["seed"]
    source = json.loads((BASE / "recital.json").read_bytes())
    bank = SkillBank.learn(source)
    profile = json.loads((BASE / "adaptation-profile.json").read_bytes())
    policy = json.loads((BASE / "selection-policy.json").read_bytes())
    rig, _ = acquire(
        World.draw(seed), Skill(**source["pickup"]["skill"]), factory=CheckedBow
    )
    shared = retrieve(profile, NOTES, bank, rig.travel_limit)
    actions, _, decisions = select(
        policy, shared, NOTES, case["probes"], bank.data["stations"]
    )
    if decisions != case["decisions"]:
        raise ValueError("Cannot reproduce development actions")
    samples = []
    for i, (b, n) in enumerate(zip(actions[:PREFIX], NOTES[:PREFIX], strict=True), 1):
        start = rig.fork()
        original, wav, trace = measure(rig, b, n, bank, balanced=True)
        verify_contacts(trace, [b], all_strings=False)
        sample = rig.monitor.samples[1]
        if case["selective"]["failed"].get(str(i), "ok") != outcome(original):
            raise ValueError("Inconsistent development observation")
        if not eligible(b, sample):
            continue
        record = dict(
            note=i, angle=b.angle, heard=sample, baseline=result(original), trials=[]
        )
        for recipe in proposals():
            trial = start.fork()
            trial.tone_rules = {b.angle: recipe}
            try:
                row, a, tr = measure(trial, b, n, bank, balanced=True)
                verify_contacts(tr, [b], all_strings=False)
                trial.flush_poses()
            except (ValueError, RuntimeError) as exc:
                record["trials"].append(dict(outcome="unsafe", error=str(exc)))
                continue
            if (
                not np.array_equal(wav[:4800], a[:4800])
                or abs(trial.x - rig.x) > 1e-9
                or not any(e["kind"] == "tone" for e in row["events"])
            ):
                raise ValueError("Unpaired decision or altered bow travel")
            record["trials"].append(result(row))
        samples.append(record)
        print(
            seed,
            i,
            b.angle,
            round(sample[-1], 3),
            outcome(original),
            *[q["outcome"][:2] for q in record["trials"]],
            flush=True,
        )
    write(out / f"{seed}.json", dict(seed=seed, samples=samples))


def train(data, out, jobs):
    out.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(partial(collect, out=out), data["cases"]))


def rank(samples):
    """Prefer passing notes over a change in the average sound score.
    Keep the existing motion unless at least two independent worlds benefit.
    A previously good note or a mechanical failure vetoes a candidate."""
    best = None
    for j, proposal in enumerate(proposals()):
        for threshold in (0.25, 0.30, 0.33, 0.35, GATES["fundamental_min"]):
            gains = []
            progress = 0.0
            valid = True
            for seed, r in samples:
                if r["heard"][-1] >= threshold:
                    continue
                a, b = r["baseline"], r["trials"][j]
                if b["outcome"] in ("unsafe", "grip") or (
                    a["outcome"] == "ok" and b["outcome"] != "ok"
                ):
                    valid = False
                    break
                if b["outcome"] == "ok" and a["outcome"] != "ok":
                    gains.append(seed)
                progress += b["stable"] - a["stable"]
            if not valid or len(set(gains)) < 2:
                continue
            key = (
                len(gains),
                len(set(gains)),
                round(progress, 6),
                -abs(proposal["offset_mm"]),
                -threshold,
            )
            if best is None or key > best[0]:
                best = (
                    key,
                    dict(
                        proposal,
                        threshold=threshold,
                        recovered=len(gains),
                        worlds=len(set(gains)),
                    ),
                )
    return best[1] if best else None


def archive(directory):
    original = (BASE / "selection.json").read_bytes()
    inputs = json.loads(original)
    recordings = []
    for c in inputs["cases"]:
        seed = c["world"]["seed"]
        world = json.loads((directory / f"{seed}.json").read_bytes())
        if world["seed"] != seed:
            raise ValueError("Unexpected training world")
        recordings.append(world)
    return dict(
        format="monobow.resonance-trials/1",
        source_sha256=hashlib.sha256(original).hexdigest(),
        prefix=PREFIX,
        proposals=proposals(),
        worlds=recordings,
    )


def fit(history):
    original = (BASE / "selection.json").read_bytes()
    inputs = json.loads(original)
    if (
        history["format"] != "monobow.resonance-trials/1"
        or history["source_sha256"] != hashlib.sha256(original).hexdigest()
        or inputs["gate"] != GATES
        or history["proposals"] != proposals()
        or history["prefix"] != PREFIX
    ):
        raise ValueError("Inconsistent training evidence")
    seen = set(inputs["development"])
    by_angle = {}
    for c, record in zip(inputs["cases"], history["worlds"], strict=True):
        seed = record["seed"]
        if seed in seen or seed != c["world"]["seed"]:
            raise ValueError("Invalid development split")
        seen.add(seed)
        previous = 0
        for r in record["samples"]:
            i = r["note"]
            if not previous < i <= PREFIX or len(r["trials"]) != len(proposals()):
                raise ValueError("Repeated observation or missing proposal")
            previous = i
            lane = c["selective"]["motions"][i - 1][4]
            if (
                c["probes"][lane]["angle"] != r["angle"]
                or c["selective"]["failed"].get(str(i), "ok")
                != r["baseline"]["outcome"]
                or not eligible(NOTES[i - 1], r["heard"])
            ):
                raise ValueError("Inconsistent development sample")
            for trial in [r["baseline"], *r["trials"]]:
                if trial["outcome"] == "ok" and not (
                    trial["stable"] >= GATES["stable_min"]
                    and trial["slip_mm"] < 2
                    and trial["peak_N"] <= 1
                ):
                    raise ValueError("Unsafe or unstable winner")
            by_angle.setdefault(r["angle"], []).append((seed, r))
    rules = []
    for angle, rows in sorted(by_angle.items()):
        best = rank(rows)
        if best is not None:
            rules.append(dict(angle=angle, **best))
    result = dict(
        format=FORMAT,
        gate=GATES,
        decision_ms=DECIDE_MS,
        policy_sha256=inputs["policy_sha256"],
        development=sorted(seen),
        rules=rules,
    )
    load_rules(result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=4)
    choices = parser.add_mutually_exclusive_group(required=True)
    choices.add_argument("--training", type=Path, help="Use archived training evidence")
    choices.add_argument("--simulate", type=Path, help="Create a new development run")
    choices.add_argument(
        "--collect", type=Path, help="Collect a completed development run"
    )
    opts = parser.parse_args()
    if opts.training:
        training = json.loads(opts.training.read_bytes())
    else:
        if opts.simulate:
            train(
                json.loads((BASE / "selection.json").read_bytes()),
                opts.simulate,
                opts.jobs,
            )
        folder = opts.simulate or opts.collect
        training = archive(folder)
        write(folder / "training.json", training)
    write(opts.out, fit(training))
