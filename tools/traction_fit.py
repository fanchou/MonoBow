"""Matched development-only simulations for the within-stroke controller."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from monobow.adapt import calibrate, retrieve
from monobow.conditions import World, acquire
from monobow.debut import propose
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.ode import verify_contacts
from monobow.phrase import HORIZON, Phrase
from monobow.rehearsal import measure
from monobow.resonance import load_rules
from monobow.seek import Skill
from monobow.selective import select
from monobow.stand import clearance
from monobow.traction import FORMAT, PROFILES, cue, region
from monobow.train import write
from tools.debut_report import BASE, NOTES, policies
from tools.field_audit import CheckedBow
from tools.phrase_fit import POLICY
from tools.resonance_fit import result

SEEDS = tuple(range(60000, 60008))
TRAIN = BASE / "traction-training.json"
FROZEN = BASE / "traction-policy.json"


def collect(seed, directory):
    files, _ = policies(True)
    source = json.loads((BASE / "recital.json").read_bytes())
    bank = SkillBank.learn(source)
    rig, _ = acquire(
        World.draw(seed), Skill(**source["pickup"]["skill"]), factory=CheckedBow
    )
    profile = files["profile"]
    probes = calibrate(rig, bank, profile["recipes"])
    ref = retrieve(profile, NOTES, bank, rig.travel_limit)
    plan, _, _ = select(files["policy"], ref, NOTES, probes, bank.data["stations"])
    plan, _ = propose(files["debut"], NOTES, plan)
    plan, poses = clearance(rig.target, rig.yaw, plan, 0.24)
    rig.score_swivel = poses[-1]["swivel"]
    rig.tone_rules = load_rules(files["tone"])
    rig.track_vibrato = rig.guard_tone = True
    player = Phrase(json.loads(POLICY.read_bytes()))
    samples = []
    error = None
    completed = 0
    for i, note in enumerate(NOTES):
        b, _ = player.choose(NOTES[i : i + HORIZON], plan[i : i + HORIZON])
        start = rig.fork()
        try:
            row, audio, tr = measure(rig, b, note, bank, balanced=True)
            verify_contacts(tr, [b], all_strings=False)
            rig.flush_poses()
        except (ValueError, RuntimeError) as exc:
            error = str(exc)
            break
        player.observe(row)
        completed += 1
        heard = cue(b, rig.monitor.samples[:2], rig.monitor.slip_mm)
        if heard is None:
            continue
        item = dict(note=i + 1, features=heard, baseline=result(row), trials=[])
        for code in range(len(PROFILES)):
            trial = start.fork()
            trial.traction = lambda features, code=code: code
            try:
                test, wav, tr = measure(trial, b, note, bank, balanced=True)
                verify_contacts(tr, [b], all_strings=False)
                trial.flush_poses()
            except (ValueError, RuntimeError) as exc:
                item["trials"].append(dict(outcome="unsafe", error=str(exc)))
                continue
            if (
                not np.array_equal(audio[:4800], wav[:4800])
                or abs(trial.x - rig.x) > 1e-9
                or not any(e["kind"] == "capture" for e in test["events"])
            ):
                raise ValueError("Mismatched prefix or bow travel")
            item["trials"].append(result(test))
        print(
            seed,
            i + 1,
            round(heard[1], 3),
            item["baseline"]["outcome"],
            *[t["outcome"][:2] for t in item["trials"]],
            flush=True,
        )
        samples.append(item)
    write(
        directory / f"{seed}.json",
        dict(seed=seed, played=completed, error=error, samples=samples),
    )


def choose(samples):
    """Reject unsafe feedback and require improvement on independent instruments."""
    best = None
    for code in range(len(PROFILES)):
        gains = set()
        recovered = lost = 0
        stability = 0.0
        for seed, item in samples:
            a, b = item["baseline"], item["trials"][code]
            if b["outcome"] in ("unsafe", "grip") or b["slip_mm"] >= 1.95:
                break
            if a["outcome"] == "ok" and b["outcome"] != "ok":
                lost += 1
            if a["outcome"] != "ok" and b["outcome"] == "ok":
                recovered += 1
                gains.add(seed)
            stability += b["stable"] - a["stable"]
        else:
            if len(gains) < 2 or recovered <= 1.5 * lost or stability <= 0:
                continue
            key = (recovered - 1.5 * lost, len(gains), round(stability, 6))
            if best is None or key > best[0]:
                best = (
                    key,
                    dict(
                        code=code,
                        worlds=len(gains),
                        gain=recovered - lost,
                        recovered=recovered,
                        lost=lost,
                        n=len(samples),
                        stable_gain=round(stability, 6),
                    ),
                )
    return best[1] if best else None


def fit(raw):
    data = json.loads(raw)
    phrase = POLICY.read_bytes()
    digest = hashlib.sha256(phrase).hexdigest()
    if (
        data["gate"] != GATES
        or data["phrase_sha256"] != digest
        or tuple(w["seed"] for w in data["worlds"]) != SEEDS
        or tuple(map(tuple, data["profiles"])) != PROFILES
    ):
        raise ValueError("Unmatched development run")
    groups = {}
    for w in data["worlds"]:
        seen = set()
        for r in w["samples"]:
            if (
                r["note"] in seen
                or not 1 <= r["note"] <= w["played"]
                or len(r["trials"]) != len(PROFILES)
            ):
                raise ValueError("Invalid paired simulation")
            seen.add(r["note"])
            groups.setdefault(region(r["features"]), []).append((w["seed"], r))
    rules = {key: rule for key, items in groups.items() if (rule := choose(items))}
    validation = []
    for held in SEEDS:
        changed = gained = lost = unsafe = 0
        for items in groups.values():
            rule = choose([(s, r) for s, r in items if s != held])
            if not rule:
                continue
            for s, r in items:
                if s != held:
                    continue
                a, b = r["baseline"]["outcome"], r["trials"][rule["code"]]["outcome"]
                changed += 1
                gained += int(a != "ok" and b == "ok")
                lost += int(a == "ok" and b != "ok")
                unsafe += int(b in ("unsafe", "grip"))
        validation.append(
            dict(seed=held, changed=changed, gained=gained, lost=lost, unsafe=unsafe)
        )
    return dict(
        format=FORMAT,
        phrase_sha256=digest,
        training_sha256=hashlib.sha256(raw).hexdigest(),
        profiles=data["profiles"],
        gate=GATES,
        rules=rules,
        validation=validation,
        development=sorted(
            set(json.loads(phrase)["development"])
            | set(SEEDS)
            | set(range(59000, 59006))
        ),
    )


def freeze(directory):
    data = dict(
        gate=GATES,
        phrase_sha256=hashlib.sha256(POLICY.read_bytes()).hexdigest(),
        profiles=PROFILES,
        worlds=[json.loads((directory / f"{s}.json").read_bytes()) for s in SEEDS],
    )
    for path, contents in ((TRAIN, data), (FROZEN, None)):
        if contents is None:
            contents = fit(TRAIN.read_bytes())
        path.write_text(
            json.dumps(contents, ensure_ascii=False, indent=1, allow_nan=False) + "\n",
            encoding="utf8",
            newline="\n",
        )
    print(contents["rules"], contents["validation"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--from-runs", type=Path)
    p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args()
    if a.from_runs:
        return freeze(a.from_runs)
    a.out.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        list(pool.map(partial(collect, directory=a.out), SEEDS))


if __name__ == "__main__":
    main()
