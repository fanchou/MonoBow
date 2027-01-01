"""Fit and evaluate a sensor-driven pick policy on disjoint rack placements."""

import argparse
from dataclasses import asdict
from itertools import product
from pathlib import Path

import numpy as np

from .depth import NotFound
from .pickup import RATE
from .seek import Miss, SeekBow, Skill
from .train import write

SPAN = np.array([0.030, 0.040, 0.020])
MAX_HEADING_DEG = 35


def random_rack(seed):
    """Reproducible fixture layout, independent of the musical learner's RNG."""
    rng = np.random.default_rng(seed)
    yaw = float(np.deg2rad(rng.uniform(-MAX_HEADING_DEG, MAX_HEADING_DEG)))
    return rng.uniform(-SPAN, SPAN), yaw


def trial(offset, skill):
    try:
        rig = SeekBow(offset, skill)
    except (Miss, NotFound) as e:
        return dict(success=False, error=str(e))
    duration = rig.prepare_steps / RATE
    drift = 1000 * rig.air_drift
    entry = 1000 * rig.entry_error
    # Reward quicker acquisition, early centering and low slip. Saturate
    # the benefit of finger load to avoid chasing ever higher grasp forces.
    cost = (
        duration
        + drift
        + min(entry, 10) * 0.12
        + 0.08 * rig.load_peak
        - 0.4 * min(1.0, rig.air_min)
    )
    return dict(
        success=True,
        seconds=duration,
        cost=cost,
        drift_mm=drift,
        alignment_mm=entry,
        min_load_N=rig.air_min,
        peak_N=rig.load_peak,
        vision=asdict(rig.found),
        events=rig.events,
        **({"lift_m": rig.lift} if rig.lift != skill.clearance else {}),
    )


def propose(parent, failures, rng):
    """Perturb the incumbent according to where an attempt failed."""
    lead, arc, force, speed = (
        parent.lead,
        parent.clearance,
        parent.squeeze,
        parent.speed,
    )
    if any(error.startswith("carry") for error in failures):
        arc += rng.uniform(0.028, 0.058)
    else:
        arc += rng.uniform(-0.012, 0.018)
    if any(error.startswith("grasp") for error in failures):
        force += rng.uniform(0.2, 0.6)
    else:
        force += rng.uniform(-0.28, 0.28)
    lead += rng.uniform(-0.24, 0.04) if failures else rng.uniform(-0.15, 0.12)
    speed += rng.uniform(-0.04, 0.10)
    return Skill(
        *map(
            float,
            np.clip(
                [lead, arc, force, speed], [0.50, 0, 3.6, 0.45], [1.0, 0.16, 6.0, 1.0]
            ),
        )
    )


def practice(offsets, budget, seed):
    rng = np.random.default_rng(seed)
    history = []
    current = Skill()
    best = None
    for i in range(budget):
        results = []
        for offset in offsets:
            results.append(trial(offset, current))
            if not results[-1]["success"]:
                break
        failures = [r["error"] for r in results if not r["success"]]
        score = None if failures else max(r["cost"] for r in results)
        row = dict(skill=asdict(current), trials=results, cost=score)
        history.append(row)
        print(i + 1, row["skill"], failures or score, flush=True)
        if score is not None and (best is None or score < history[best]["cost"]):
            best = i
        base = current if best is None else Skill(**history[best]["skill"])
        current = propose(base, failures, rng)
    if best is None:
        raise RuntimeError("No policy passed all training scenes")
    return dict(history=history, selected=best, skill=history[best]["skill"])


def fit(seed=17, budget=8):
    train = np.random.default_rng(seed).uniform(-SPAN, SPAN, size=(3, 3))
    data = practice(train, budget, seed)
    data.update(seed=seed, train_offsets=train.tolist())
    return data


def boundary_trials(skill):
    """Eight deterministic stress cases separate from the random holdout."""
    results = []
    for signs in product((-1, 1), repeat=3):
        offset = SPAN * signs
        row = trial(offset, skill)
        results.append(dict(offset=offset.tolist(), **row))
        print("corner", signs, row.get("error", "ok"), flush=True)
    return results


def learn(out, seed=17, budget=8, holdout=12):
    if budget < 1 or holdout < 1:
        raise ValueError("Expected positive search and evaluation budgets")
    out.mkdir(parents=True, exist_ok=False)
    data = fit(seed, budget)
    write(out / "skill.json", data)
    skill = Skill(**data["skill"])
    tests = np.random.default_rng(seed + 1).uniform(-SPAN, SPAN, size=(holdout, 3))
    results = []
    for v in tests:
        r = trial(v, skill)
        results.append(dict(offset=v.tolist(), **r))
        print("held out", len(results), r.get("error", "ok"), flush=True)
    write(out / "validation.json", dict(skill=asdict(skill), tests=results))
    corners = boundary_trials(skill)
    write(out / "corners.json", dict(skill=asdict(skill), tests=corners))
    if not all(r["success"] for r in results + corners):
        raise SystemExit("Validation failed")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--seed", type=int, default=17)
    cli.add_argument("--budget", type=int, default=8)
    cli.add_argument("--holdout", type=int, default=12)
    learn(**vars(cli.parse_args()))
