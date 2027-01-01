"""Audit paired uninterrupted performances and replay all causal decisions."""

import argparse
import hashlib
import json
from dataclasses import asdict
from math import degrees
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile

from monobow.acquire import random_rack
from monobow.adapt import retrieve
from monobow.conditions import World
from monobow.debut import propose
from monobow.hand import SUBSTEPS
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.phrase import HORIZON, Phrase
from monobow.physics import HZ
from monobow.resonance import load_rules
from monobow.selective import select
from monobow.stand import clearance
from monobow.string import SR
from monobow.train import write
from tools.adaptation_report import combined, compare, render
from tools.debut_report import BASE, MODES, policies
from tools.field_audit import run
from tools.field_report import NOTES
from tools.phrase_fit import POLICY, TRAIN, fit
from tools.resonance_report import interventions, verify_phase
from tools.selection_report import verify_take

FORMAT = "monobow.phrase-evaluation/1"


def continuity(rows):
    steps = 0
    previous = None
    for note, row in zip(NOTES, rows, strict=False):
        start, end = row["entry"], row["exit"]
        if previous is not None and previous != start:
            raise ValueError("Motion or wave state reset between notes")
        if start["steps"] != steps:
            raise ValueError("Incorrect start step")
        steps += round(note.duration * HZ * SUBSTEPS)
        if end["steps"] != steps:
            raise ValueError("Incorrect end step")
        for k in ("motion", "waves"):
            if start[k] == end[k] or any(
                len(bytes.fromhex(p[k])) != 32 for p in (start, end)
            ):
                raise ValueError("Missing state change")
        previous = end
    return max(0, len(rows) - 1)


def replay(rows, plan, policy):
    player = Phrase(policy)
    expected = list(plan)
    changes = {}
    decisions = []
    tests = {
        "no_audio": dict(sound=False),
        "no_touch": dict(touch=False),
        "immediate": dict(horizon=1),
    }
    differences = {k: [] for k in tests}
    for i, r in enumerate(rows):
        window = NOTES[i : i + HORIZON], plan[i : i + HORIZON]
        action, log = player.choose(*window)
        if log != r["phrase"]:
            raise ValueError("Decision inconsistent with measured prefix")
        for key, kwargs in tests.items():
            if player.choose(*window, **kwargs)[0] != action:
                differences[key].append(i + 1)
        decisions.append(log)
        expected[i] = action
        if action != plan[i]:
            changes[str(i + 1)] = dict(pressure_N=action.stroke.load)
        player.observe(r)
    return expected, dict(
        changes=changes,
        decisions_x=decisions,
        differences=differences,
        links=continuity(rows),
        minimum_N=[r["load_N"] for r in rows],
    )


def reproduce(data, active):
    seed = data["world"]["seed"]
    if not data.get("error") or data.get("pcm"):
        raise ValueError("Unexplained interruption")
    with TemporaryDirectory() as tmp:
        run(
            seed,
            mode="debut",
            lesson=BASE / "recital.json",
            out=Path(tmp),
            profile=BASE / "adaptation-profile.json",
            policy=BASE / "selection-policy.json",
            tone=BASE / "resonance-policy.json",
            debut=BASE / "debut-revised.json",
            clear_rack=True,
            phrase=POLICY if active else None,
        )
        if json.loads((Path(tmp) / f"{seed}.json").read_bytes()) != data:
            raise ValueError("Unable to reproduce rejection")


def check_pair(root, seed, changes, control, live):
    """A/B must start identically and preserve the entire bow travel budget."""
    first = min((int(i) - 1 for i in changes), default=len(NOTES))
    if control[:first] != [
        {k: v for k, v in row.items() if k not in ("entry", "exit", "phrase")}
        for row in live[:first]
    ]:
        raise ValueError("Different feedback before the first pressure change")
    samples = round(sum(n.duration for n in NOTES[:first]) * SR)
    a, b = (wavfile.read(root / m / f"{seed}.wav")[1] for m in MODES)
    if not np.array_equal(a[:samples], b[:samples]):
        raise ValueError("Microphone already differs before intervention")
    drift = max(
        abs(r["x_end"] - s["x_end"]) for r, s in zip(control, live, strict=True)
    )
    if drift > 1e-9:
        raise ValueError("Unexpected net travel change")
    return dict(prefix_samples=samples, max_travel_delta_m=drift)


def exposure(case):
    """Group matched outcomes by the latest change, without causal attribution."""
    bands = {
        k: dict(notes=0, recovered=0, regressed=0)
        for k in ("before", "changed", "next_two", "later")
    }
    last = None
    for i in range(1, min(case[k]["played"] for k in MODES) + 1):
        if str(i) in case["changes"]:
            last = i
        if last is None:
            key = "before"
        elif i == last:
            key = "changed"
        else:
            key = "next_two" if i - last <= 2 else "later"
        band = bands[key]
        band["notes"] += 1
        for verdict in ("recovered", "regressed"):
            band[verdict] += int(i in case["change"][verdict])
    return bands


def collect(root, first=59000, count=6):
    files, hashed = policies(True)
    source = json.loads((BASE / "recital.json").read_bytes())
    bank = SkillBank.learn(source)
    base = retrieve(files["profile"], NOTES, bank, 0.179)
    rules = load_rules(files["tone"])
    raw = POLICY.read_bytes()
    model = json.loads(raw)
    digest = hashlib.sha256(raw).hexdigest()
    if count <= 0 or fit(TRAIN.read_bytes()) != model:
        raise ValueError("Missing scenes or unreproducible phrase model")
    cases = []
    for seed in range(first, first + count):
        if seed in model["development"] or seed == source["pickup"]["rack_seed"]:
            raise ValueError("Training scene")
        offset, yaw = random_rack(seed)
        world = json.loads(json.dumps(asdict(World.draw(seed))))
        c = dict(world=world, xyz_mm=(offset * 1000).tolist(), yaw_deg=degrees(yaw))
        for mode in MODES:
            path = root / mode / f"{seed}.json"
            data = json.loads(path.read_bytes())
            active = mode == "debut"
            if (
                data["world"] != world
                or data["mode"] != "debut"
                or data.get("track_vibrato") is not True
                or data.get("guard_tone") is not True
                or data.get("prepare_release")
                or any(data.get(k) != v for k, v in hashed.items())
                or data.get("phrase_sha256") != (digest if active else None)
                or "practice" in data
                or any(
                    "without_feedback" in row or "without_tone" in row
                    for row in data["rows"]
                )
            ):
                raise ValueError("Policy, first-take protocol or scene changed")
            if not active:
                reference_rows = data["rows"]
                c.update(
                    pickup=data.get("pickup"),
                    probes=data.get("probes", []),
                    scan=data.get("scan"),
                    postures=data.get("postures"),
                )
                plan, decisions, actions = [], [], {}
                if c["probes"]:
                    if len(c["probes"]) != 4 or data["swivel_limit"] != 0.24:
                        raise ValueError("Changed probe count or elbow budget")
                    plan, _, decisions = select(
                        files["policy"], base, NOTES, c["probes"], bank.data["stations"]
                    )
                    plan, actions = propose(files["debut"], NOTES, plan)
                    scan = c["scan"]
                    plan, postures = clearance(
                        np.array(scan["target"]), scan["yaw"], plan, 0.24
                    )
                    if postures != c["postures"]:
                        raise ValueError("Unexplained posture")
            if (
                any(data.get(k) != c[k] for k in ("pickup", "scan", "postures"))
                or data.get("probes", []) != c["probes"]
                or data.get("decisions", []) != decisions
                or data.get("changes", {}) != actions
                or (c["scan"] and data.get("swivel_limit") != 0.24)
                or (data["rows"] and not plan)
            ):
                raise ValueError("Different preparation or starting conditions")
            expected = plan
            if active:
                expected, summary = replay(data["rows"], plan, model)
                c.update(summary)
            elif any("phrase" in r for r in data["rows"]):
                raise ValueError("Reference contains phrase actions")
            c[mode] = verify_take(data, path, expected, [], bank)
            if not c[mode]["completed"]:
                reproduce(data, active)
                c[mode]["rejected_prefix_verified"] = True
            else:
                interventions(path, data, rules)
                c[mode]["phase_notes"] = verify_phase(path, data, rules, bank)
        if all(c[m]["completed"] for m in MODES):
            c["pair"] = check_pair(
                root, seed, c["changes"], reference_rows, data["rows"]
            )
        c["change"] = compare(c["control"], c["debut"])
        c["exposure"] = exposure(c)
        cases.append(c)
    return dict(
        format=FORMAT,
        phrase=True,
        gate=GATES,
        **hashed,
        phrase_sha256=digest,
        first=first,
        scheduled=count,
        notes=[dict(name=n.name, bar=n.bar, duration=n.duration) for n in NOTES],
        totals={m: combined(cases, m) for m in MODES},
        cases=cases,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path)
    p.add_argument("--first", type=int, default=59000)
    p.add_argument("--count", type=int, default=6)
    p.add_argument("--report", type=Path, default=BASE / "phrase.json")
    p.add_argument("--html", type=Path)
    p.add_argument("--sound", action="store_true")
    a = p.parse_args()
    if a.sound and not (a.root and a.html):
        p.error("Provide --root and --html with --sound")
    if a.root:
        data = collect(a.root, a.first, a.count)
        write(a.report, data)
    else:
        data = json.loads(a.report.read_bytes())
        if (
            data["format"] != FORMAT
            or data["gate"] != GATES
            or data["scheduled"] != len(data["cases"])
        ):
            raise ValueError("Incompatible report")
    if a.html:
        render(
            data, a.html, a.root if a.sound else None, modes=MODES, page="debut.html"
        )
    for k, t in data["totals"].items():
        print(k, t["accepted"], t["passed"], t["failures"])
    print("verified", sum(c["links"] for c in data["cases"]), "transitions")


if __name__ == "__main__":
    main()
