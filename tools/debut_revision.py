"""Conservative second fit. Treat the first held-out comparison as development now."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from monobow.adapt import retrieve
from monobow.debut import signature
from monobow.memory import SkillBank
from monobow.selective import select
from monobow.train import write
from tools.debut_fit import BASE, development, fit
from tools.field_report import NOTES


def revision():
    first = (BASE / "debut-policy.json").read_bytes()
    policy = fit((BASE / "debut-training.json").read_bytes())
    raw = (BASE / "debut.json").read_bytes()
    test = json.loads(raw)
    if (
        policy != json.loads(first)
        or test["debut_sha256"] != hashlib.sha256(first).hexdigest()
        or test["scheduled"] != len(test["cases"])
        or test["gate"] != policy["gate"]
    ):
        raise ValueError("Cannot reproduce earlier comparison")
    _, history, plans, _ = development()
    # Only retain destinations demonstrated in uninterrupted certified playing.
    alternatives = defaultdict(lambda: defaultdict(set))
    for case in history["cases"]:
        seed = case["world"]["seed"]
        take = case["release"]
        if not take["passed"]:
            continue
        for n, b, m in zip(NOTES, plans[seed], take["motions"], strict=True):
            k = signature(n, b)
            if m[2:] == [k[5], k[4], round(b.angle / 0.24 + 1.5), b.finger]:
                alternatives[k[:6] + k[7:]][m[1]].add(seed)
    bank = SkillBank.learn(json.loads((BASE / "recital.json").read_bytes()))
    recalled = retrieve(
        json.loads((BASE / "adaptation-profile.json").read_bytes()), NOTES, bank, 0.179
    )
    selector = json.loads((BASE / "selection-policy.json").read_bytes())
    observations = defaultdict(list)
    losses = defaultdict(set)
    seen = set(policy["development"])
    for case in test["cases"]:
        seed = case["world"]["seed"]
        if seed in seen:
            raise ValueError("Overlapping partitions")
        seen.add(seed)
        if not case["control"]["completed"]:
            continue
        plan, _, decisions = select(
            selector, recalled, NOTES, case["probes"], bank.data["stations"]
        )
        if decisions != case["decisions"]:
            raise ValueError("Different planner")
        for i, (n, b) in enumerate(zip(NOTES, plan, strict=True)):
            k = signature(n, b)
            failure = case["control"]["failed"].get(str(i + 1))
            observations[k].append((seed, failure))
            if (
                failure == "grip"
                and i
                and getattr(b, "brace", 0)
                and b.angle != plan[i - 1].angle
            ):
                losses[plan[i - 1].angle, k, b.roll_scale].add(seed)
    policy.update(
        development=sorted(seen),
        comparison_sha256=hashlib.sha256(raw).hexdigest(),
        attacks=[],
        rolls=[],
    )
    for k, s in sorted(observations.items()):
        bad = [seed for seed, f in s if f in ("tone", "fundamental", "timing")]
        if len(set(bad)) < 3 or len(bad) < 0.4 * len(s):
            continue
        options = alternatives[k[:6] + k[7:]]
        valid = [
            p
            for p, seeds in options.items()
            if len(seeds) >= 2 and 0.001 < abs(p - k[6]) <= 0.035
        ]
        if valid:
            force = min(valid, key=lambda p: (-len(options[p]), abs(p - k[6]), p))
            policy["attacks"].append(
                dict(
                    gesture=list(k),
                    pressure_N=force,
                    offset_mm=0,
                    support=len(options[force]),
                    misses=len(bad),
                    observations=len(s),
                )
            )
    for (previous, k, scale), seeds in sorted(losses.items()):
        if len(seeds) >= 2 and scale < 1.2:
            policy["rolls"].append(
                {
                    "from": previous,
                    "gesture": list(k),
                    "scale": min(1.2, round(scale + 0.04, 4)),
                    "losses": len(seeds),
                }
            )
    return policy


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=BASE / "debut-revised.json")
    write(parser.parse_args().out, revision())
