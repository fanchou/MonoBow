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
from monobow.ode import grade
from monobow.resonance import load_rules
from monobow.selective import select
from monobow.stand import clearance
from monobow.string import SR
from monobow.traction import Policy, TractionMonitor, prepare_crossings
from monobow.train import write
from monobow.transfer import gesture
from tools.adaptation_report import combined, compare, preview, render
from tools.debut_report import BASE, NOTES, policies
from tools.phrase_fit import POLICY
from tools.phrase_report import replay
from tools.selection_report import verify_take
from tools.traction_fit import FROZEN, TRAIN, fit

MODES = ("control", "traction")
FORMAT = "monobow.traction-evaluation/1"


def decay_slip(row, duration, *, confirm=False):
    readings = row.get("decay_drift_mm")
    if not isinstance(readings, list) or len(readings) > (2 if confirm else 1):
        raise ValueError("Missing or duplicate pressure observation")
    if not readings:
        return None
    value = readings[0]
    if len(readings) == 2 and not value <= readings[1] <= row["slip_mm"]:
        raise ValueError("Impossible confirmation displacement")
    prefix = row["prefix_slip_mm"]
    lo, hi = (0, prefix) if duration < 1 else (prefix, row["slip_mm"])
    if not lo <= value <= hi:
        raise ValueError("Impossible peak grip displacement")
    return value


def command_check(
    wave,
    row,
    note,
    bank,
    rules,
    policy,
    *,
    recovery_rules=None,
    decay=None,
    confirm=False,
):
    """Rebuild events from microphone blocks and the measured peak drift trace."""
    b = gesture(row["bow"])
    station = min(bank.data["stations"], key=lambda s: abs(s["angle"] - b.angle))
    args = (note.hz, station["slope"], rules)
    ear = (
        TractionMonitor(*args, guard=True, policy=policy)
        if policy
        else VibratoMonitor(*args, guard=True)
    )
    if recovery_rules is not None:
        from copy import copy
        from functools import partial

        from monobow.reserve import recovery
        from monobow.sustain import SustainMonitor

        policy = copy(policy)
        policy.recovery = partial(recovery, recovery_rules)
        ear = SustainMonitor(*args, guard=True, policy=policy)
    if decay is not None:
        from monobow.sustain import DecayMonitor

        if recovery_rules is None:
            raise ValueError("Missing parent pressure policy")
        policy.decay = decay
        policy.confirm = confirm
        reading = decay_slip(row, b.duration, confirm=confirm)
        ear = DecayMonitor(*args, guard=True, policy=policy)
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
        if decay is not None and j in (9, 10, 15):
            ear.drift = prefix if j == 10 else reading
        if confirm and j == 20 and ear.pending:
            if len(row["decay_drift_mm"]) != 2:
                raise ValueError("Missing second grip reading")
            ear.drift = row["decay_drift_mm"][1]
        if 14 <= j <= 22 and policy and ear.profile is not None:
            if len(drift) != 9:
                raise ValueError("Missing recapture grip trace")
            ear.drift = drift[j - 14]
        ear.observe(chunk)
    if decay is not None and [q["drift"] for q in ear.checks] != row["decay_drift_mm"]:
        raise ValueError("Unmatched decay measurement")
    if row["events"] != ear.events or drift != getattr(ear, "grip_trace", []):
        raise ValueError("Recorded events do not follow the observed history")
    if decay is not None:
        return ear.checks


def check_pair(paths, takes):
    x, y = takes
    capture = next(
        (
            i
            for i, r in enumerate(y["rows"])
            if any(e["kind"] == "capture" for e in r["events"])
        ),
        len(NOTES),
    )
    release = next(
        (
            i
            for i, (a, b) in enumerate(zip(x["rows"], y["rows"], strict=True))
            if a["bow"].get("release_force") != b["bow"].get("release_force")
        ),
        len(NOTES),
    )
    n = min(capture, release)
    if x["rows"][:n] != y["rows"][:n]:
        raise ValueError("Changed history before first intervention")
    if n < len(NOTES) and x["rows"][n]["entry"] != y["rows"][n]["entry"]:
        raise ValueError("Different pre-action states")
    extra = 0 if n == len(NOTES) else 0.2 if n == capture else NOTES[n].duration - 0.074
    count = round((sum(a.duration for a in NOTES[:n]) + extra) * SR)
    a, b = [wavfile.read(p.with_suffix(".wav"))[1] for p in paths]
    if not np.array_equal(a[:count], b[:count]):
        raise ValueError("Mismatched microphone prefix")
    delta = max(
        abs(a["x_end"] - b["x_end"]) for a, b in zip(x["rows"], y["rows"], strict=True)
    )
    if delta > 1e-9:
        raise ValueError("Net travel changed")
    return dict(prefix_samples=count, max_travel_delta_m=delta)


def collect(root, first=61000, count=6, *, settle=False, coordination=None):
    modes = MODES
    if coordination is not None:
        if not settle:
            raise ValueError("Coordination requires the revised baseline")
        modes = ("control", "coordination")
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
    learned = Policy(frozen, conservative=settle)
    sha = hashlib.sha256(FROZEN.read_bytes()).hexdigest()
    cases = []
    for seed in range(first, first + count):
        if (
            seed in frozen["development"]
            or (coordination is not None and seed in coordination.model["development"])
            or seed == source["pickup"].get("rack_seed")
            or (settle and seed in range(61000, 61006))
        ):
            raise ValueError("Development seed in evaluation")
        paths = [root / m / f"{seed}.json" for m in modes]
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
        for mode, path, data in zip(modes, paths, takes, strict=True):
            active = mode == "traction" or coordination is not None
            joint = mode == "coordination"
            if (
                any(
                    data.get(k) != case[k]
                    for k in ("world", "pickup", "probes", "scan", "postures")
                )
                or any(data.get(k) != v for k, v in hashes.items())
                or data.get("traction_sha256") != (sha if active else None)
                or data.get("coordination_sha256")
                != (coordination.digest if joint else None)
                or data.get("settle", False) != (active and settle)
                or data.get("protect", False) != (joint and coordination.protect)
                or data.get("supplemental", False)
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
            original = prepare_crossings(plan) if active and settle else plan
            if joint:
                expected, history = coordination.replay(rows, original, model)
            else:
                expected, history = replay(rows, original, model)
            t = case[mode] = verify_take(data, path, expected, [], bank)
            if coordination is not None:
                t["pressure"] = [
                    [r["bow"]["stroke"][k] for k in ("load", "accent")] for r in rows
                ]
                if joint:
                    t.update(
                        diagnostics=history["diagnostics"],
                        decisions=history["decisions"],
                    )
            t.update(
                links=history["links"],
                minimum_N=history["minimum_N"],
                phrase_actions=history["changes"],
                releases=[
                    i + 1
                    for i, (a, b) in enumerate(zip(plan, original, strict=True))
                    if a != b
                ],
            )
            if t["completed"]:
                pcm = wavfile.read(path.with_suffix(".wav"))[1]
                t["fundamentals"] = []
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
                        recovery_rules=getattr(coordination, "recovery_rules", None)
                        if joint
                        else None,
                    )
                    _, track = grade(pcm[pos:end], note)
                    t["fundamentals"].append(np.round(track[:, 4] * 100, 1).tolist())
                    pos = end
        if all(case[m]["completed"] for m in modes):
            case["pair"] = (coordination.check_pair if coordination else check_pair)(
                paths, takes
            )
        case["change"] = compare(case["control"], case[modes[1]])
        cases.append(case)
    return dict(
        format=FORMAT,
        settle=settle,
        gate=GATES,
        **hashes,
        traction_sha256=sha,
        first=first,
        scheduled=count,
        notes=[dict(name=n.name, bar=n.bar, duration=n.duration) for n in NOTES],
        totals={m: combined(cases, m) for m in modes},
        cases=cases,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path)
    p.add_argument("--first", type=int, default=61000)
    p.add_argument("--count", type=int, default=6)
    p.add_argument("--report", type=Path)
    p.add_argument(
        "--prior-root",
        type=Path,
        help="Include the first experiment separately in the confirmation viewer",
    )
    p.add_argument("--html", type=Path)
    p.add_argument("--settle", action="store_true")
    a = p.parse_args()
    if not a.report:
        a.report = BASE / ("traction-confirm.json" if a.settle else "traction.json")
    if a.root:
        data = collect(a.root, a.first, a.count, settle=a.settle)
        write(a.report, data)
    else:
        data = json.loads(a.report.read_bytes())
        if data["format"] != FORMAT or data["gate"] != GATES:
            raise ValueError("Wrong report")
    if a.html:
        extra = {}
        if a.prior_root:
            if not data["settle"] or not a.root:
                p.error("Use --prior-root with --settle and --root")
            prior = json.loads((BASE / "traction.json").read_bytes())
            if prior["settle"] or prior["traction_sha256"] != data["traction_sha256"]:
                raise ValueError("Wrong reference experiment")
            for c in prior["cases"]:
                seed = c["world"]["seed"]
                for m in MODES:
                    if c[m]["completed"]:
                        extra[f"{seed}/{m}"] = preview(
                            a.prior_root / m / f"{seed}.wav", c[m]["pcm"]
                        )
            data = dict(data, prior=prior)
        render(data, a.html, a.root, modes=MODES, page="traction.html", extra=extra)
    print(json.dumps(data["totals"], indent=2))
    for c in data["cases"]:
        print(c["world"]["seed"], *[c[m]["accepted"] for m in MODES], c["change"])


if __name__ == "__main__":
    main()
