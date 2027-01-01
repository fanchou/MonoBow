"""Select four short calibration gestures using recordings from development rigs."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

from monobow.adapt import calibrate
from monobow.conditions import World, acquire
from monobow.memory import SkillBank
from monobow.seek import Skill
from monobow.train import write

RECIPES = (
    (0.136, 0.057, 0.095),
    (0.095, 0.057, 0.126),
    (0.136, 0.057, 0.126),
    (0.155, 0.065, 0.126),
    (0.22, 0.065, 0.126),
    (0.09, 0.078, 0.126),
)


def record(seed):
    source = json.loads(Path("evidence/recital.json").read_text())
    bank = SkillBank.learn(source)
    rig, _ = acquire(World.draw(seed), Skill(**source["pickup"]["skill"]))
    readings = []
    for recipe in RECIPES:
        readings.append(calibrate(rig, bank, [recipe] * 4))
        print(seed, recipe, [x["stable"] for x in readings[-1]], flush=True)
    return readings


def select(candidates, readings):
    """Maximize worst-case stability, then mean stability and harmonic clarity."""
    selected = []
    for lane in range(4):

        def quality(k, lane=lane):
            heard = [rig[k][lane] for rig in readings]
            return (
                all(q["safe"] for q in heard),
                sum(q["used"] for q in heard),
                min(q["stable"] for q in heard),
                mean(q["stable"] for q in heard),
                min(q["fundamental"] for q in heard),
            )

        i = max(range(len(candidates)), key=quality)
        if not quality(i)[0]:
            raise ValueError("No safe calibration action")
        selected.append(candidates[i])
    return selected


def merge(profile, calibration):
    profile = dict(profile)
    if not set(calibration["seeds"]).issubset(profile["development"]):
        raise ValueError("Calibration and training partitions differ")
    profile["recipes"] = select(calibration["candidates"], calibration["readings"])
    return profile


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--seeds", type=int, nargs="+", default=[53002, 53011, 53019])
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--profile", type=Path)
    cli.add_argument("--calibration", type=Path)
    a = cli.parse_args()
    if a.profile and a.calibration:
        write(
            a.out,
            merge(
                json.loads(a.profile.read_text()), json.loads(a.calibration.read_text())
            ),
        )
    elif a.profile or a.calibration:
        cli.error("Supply both --profile and --calibration to merge")
    else:
        with ProcessPoolExecutor(max_workers=min(3, len(a.seeds))) as pool:
            trials = list(pool.map(record, a.seeds))
        write(a.out, dict(seeds=a.seeds, candidates=RECIPES, readings=trials))
        print(select(RECIPES, trials))
