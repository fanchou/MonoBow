"""Re-score raw takes and reconstruct both controllers from recorded prefixes."""

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.adapt import retrieve
from monobow.conditions import World
from monobow.debut import propose
from monobow.intonation import VibratoMonitor
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.resonance import load_rules
from monobow.selective import select
from monobow.stand import clearance
from monobow.string import SR
from monobow.traction import Policy, TractionMonitor
from monobow.train import write
from monobow.transfer import gesture
from tools.adaptation_report import combined, compare, render
from tools.debut_report import BASE, NOTES, policies
from tools.phrase_fit import POLICY
from tools.phrase_report import replay
from tools.selection_report import verify_take
from tools.traction_fit import FROZEN, TRAIN, fit

MODES = ("control", "traction")
FORMAT = "monobow.traction-evaluation/1"


def command_check(wave, row, note, bank, rules, policy):
    """Rebuild events from microphone blocks and the measured peak drift trace."""
    b = gesture(row["bow"])
    station = min(bank.data["stations"], key=lambda s: abs(s["angle"] - b.angle))
    args = (note.hz, station["slope"], rules)
    ear = (
        TractionMonitor(*args, guard=True, policy=policy)
        if policy
        else VibratoMonitor(*args, guard=True)
    )
    ear.start(b)
    prefix = row["prefix_slip_mm"]
    drift = row.get("capture_slip_mm", [])
    if not 0 <= prefix <= row["slip_mm"] or (
        drift
        and (
            len(drift) != 9
            or any(
                not x <= y
                for x, y in zip([prefix, *drift], [*drift, row["slip_mm"]], strict=True)
            )
        )
    ):
        raise ValueError("Missing or inconsistent grip measurements")
    for j, chunk in enumerate(np.split(wave / 32767.0, round(note.duration * 50)), 1):
        for k in range((j - 1) * 20, j * 20):
            ear.control(k, b.stroke.load, b.stroke.speed)
        if j == 10:
            ear.slip_mm = prefix
        if 14 <= j <= 22 and policy and ear.profile is not None:
            if len(drift) != 9:
                raise ValueError("Missing recapture grip trace")
            ear.drift = drift[j - 14]
        ear.observe(chunk)
    if row["events"] != ear.events or drift != getattr(ear, "grip_trace", []):
        raise ValueError("Recorded events do not follow the observed history")


def check_pair(paths, takes):
    x, y = takes
    n = next(
        (
            i
            for i, r in enumerate(y["rows"])
            if any(e["kind"] == "capture" for e in r["events"])
        ),
        len(NOTES),
    )
    if x["rows"][:n] != y["rows"][:n]:
        raise ValueError("Changed history before first intervention")
    if n < len(NOTES) and x["rows"][n]["entry"] != y["rows"][n]["entry"]:
        raise ValueError("Different pre-action states")
    count = round(
        (sum(a.duration for a in NOTES[:n]) + (0.2 if n < len(NOTES) else 0)) * SR
    )
    a, b = [wavfile.read(p.with_suffix(".wav"))[1] for p in paths]
    if not np.array_equal(a[:count], b[:count]):
        raise ValueError("Mismatched microphone prefix")
    delta = max(
        abs(a["x_end"] - b["x_end"]) for a, b in zip(x["rows"], y["rows"], strict=True)
    )
    if delta > 1e-9:
        raise ValueError("Net travel changed")
    return dict(prefix_samples=count, max_travel_delta_m=delta)


def collect(root, first=61000, count=6):
    files, hashes = policies(True)
    source = json.loads((BASE / "recital.json").read_bytes())
    bank = SkillBank.learn(source)
    shared = retrieve(files["profile"], NOTES, bank, 0.179)
    rules = load_rules(files["tone"])
    model = json.loads(POLICY.read_bytes())
    hashes["phrase_sha256"] = hashlib.sha256(POLICY.read_bytes()).hexdigest()
    frozen = json.loads(FROZEN.read_bytes())
    if fit(TRAIN.read_bytes()) != frozen or count < 1:
        raise ValueError("Unreproducible policy or empty partition")
    learned = Policy(frozen)
    sha = hashlib.sha256(FROZEN.read_bytes()).hexdigest()
    cases = []
    for seed in range(first, first + count):
        if seed in frozen["development"] or seed == source["pickup"].get("rack_seed"):
            raise ValueError("Development seed in evaluation")
        paths = [root / m / f"{seed}.json" for m in MODES]
        takes = [json.loads(p.read_bytes()) for p in paths]
        base = takes[0]
        world = json.loads(json.dumps(asdict(World.draw(seed))))
        case = dict(
            world=world,
            pickup=base.get("pickup"),
            probes=base.get("probes", []),
            scan=base.get("scan"),
            postures=base.get("postures"),
        )
        if len(case["probes"]) != 4 or not case["scan"]:
            raise ValueError("Expected identical preparation and four probes")
        plan, _, decisions = select(
            files["policy"], shared, NOTES, case["probes"], bank.data["stations"]
        )
        plan, changes = propose(files["debut"], NOTES, plan)
        scan = case["scan"]
        plan, poses = clearance(np.array(scan["target"]), scan["yaw"], plan, 0.24)
        if poses != case["postures"]:
            raise ValueError("Rack planning mismatch")
        for mode, path, data in zip(MODES, paths, takes, strict=True):
            active = mode == "traction"
            if (
                any(
                    data.get(k) != case[k]
                    for k in ("world", "pickup", "probes", "scan", "postures")
                )
                or any(data.get(k) != v for k, v in hashes.items())
                or data.get("traction_sha256") != (sha if active else None)
                or data["decisions"] != decisions
                or data["changes"] != changes
                or data["mode"] != "debut"
                or data.get("swivel_limit") != 0.24
                or not data["track_vibrato"]
                or not data["guard_tone"]
                or "practice" in data
                or data.get("prepare_release")
                or any(
                    "without_tone" in r or "without_feedback" in r for r in data["rows"]
                )
            ):
                raise ValueError("Paired protocol violation")
            rows = data["rows"]
            expected, history = replay(rows, plan, model)
            t = case[mode] = verify_take(data, path, expected, [], bank)
            t.update(
                links=history["links"],
                minimum_N=history["minimum_N"],
                phrase_actions=history["changes"],
            )
            if t["completed"]:
                pcm = wavfile.read(path.with_suffix(".wav"))[1]
                pos = 0
                for note, row in zip(NOTES, rows, strict=True):
                    end = pos + round(note.duration * SR)
                    command_check(
                        pcm[pos:end],
                        row,
                        note,
                        bank,
                        rules,
                        learned if active else None,
                    )
                    pos = end
        if all(case[m]["completed"] for m in MODES):
            case["pair"] = check_pair(paths, takes)
        case["change"] = compare(case["control"], case["traction"])
        cases.append(case)
    return dict(
        format=FORMAT,
        gate=GATES,
        **hashes,
        traction_sha256=sha,
        first=first,
        scheduled=count,
        notes=[dict(name=n.name, bar=n.bar, duration=n.duration) for n in NOTES],
        totals={m: combined(cases, m) for m in MODES},
        cases=cases,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path)
    p.add_argument("--first", type=int, default=61000)
    p.add_argument("--count", type=int, default=6)
    p.add_argument("--report", type=Path, default=BASE / "traction.json")
    p.add_argument("--html", type=Path)
    a = p.parse_args()
    if a.root:
        data = collect(a.root, a.first, a.count)
        write(a.report, data)
    else:
        data = json.loads(a.report.read_bytes())
        if data["format"] != FORMAT or data["gate"] != GATES:
            raise ValueError("Wrong report")
    if a.html:
        render(data, a.html, a.root, modes=MODES, page="traction.html")
    print(json.dumps(data["totals"], indent=2))
    for c in data["cases"]:
        print(c["world"]["seed"], *[c[m]["accepted"] for m in MODES], c["change"])


if __name__ == "__main__":
    main()
