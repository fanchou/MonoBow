"""Verify a paired evaluation of the selective transfer policy, including failures."""

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from monobow.adapt import retrieve
from monobow.conditions import World
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.ode import audit
from monobow.selective import select
from monobow.train import write
from monobow.transfer import gesture
from tools.adaptation_report import (
    combined,
    compare,
    motion,
    render,
    verified_wav,
    verify_plan,
)
from tools.field_report import NOTES, STEPS, digest, outcome
from tools.selection_fit import fit

MODES = ("adapt", "selective", "refine", "selective-refine")
FORMAT = "monobow.selection-trials/1"


def differences(old, new):
    result = compare(old, new)
    # An unfinished take must not look more efficient than a complete one.
    comparable = old["passed"] and new["passed"]
    result["attempt_delta"] = (
        sum(new["tries"]) - sum(old["tries"]) if comparable else None
    )
    return result


def breakdown(cases, modes=MODES):
    """Describe outcomes by changed command. This is not a causal isolation:
    even unchanged commands can inherit a different arm or string state."""
    delta = [
        c["practice_change"]["attempt_delta"]
        for c in cases
        if c["practice_change"]["attempt_delta"] is not None
    ]
    result = dict(comparable=len(delta), attempt_delta=sum(delta) if delta else None)
    for changed in (True, False):
        n = positive = negative = 0
        for c in cases:
            common = set(
                range(1, 1 + min(c[modes[0]]["played"], c[modes[1]]["played"]))
            )
            group = (
                common.intersection(c["modified"])
                if changed
                else common.difference(c["modified"])
            )
            n += len(group)
            positive += len(group.intersection(c["change"]["recovered"]))
            negative += len(group.intersection(c["change"]["regressed"]))
        result["modified" if changed else "unchanged"] = dict(
            paired=n, recovered=positive, regressed=negative
        )
    return result


def stats(cases, mode):
    summary = combined(cases, mode)
    if mode in (*MODES[2:], "resonant-refine"):
        trials = [n for c in cases for n in c[mode]["tries"]]
        summary.update(
            attempts=sum(trials),
            retried=sum(n > 1 for n in trials),
            extras=sum(max(0, n - 1) for n in trials),
            max_trials=max(trials, default=0),
        )
    return summary


def recall_check(data, path):
    """Rank the saved skills from measured positions. This is an offline check,
    independent of the applied action choice, not another simulated performance."""
    memory = path.with_name(path.stem + "-skills.json")
    if not data["passed"]:
        if memory.exists():
            raise ValueError("Rejected performance saved as a skill")
        return None
    frozen = memory.read_bytes()
    bank = SkillBank(json.loads(frozen))
    if not bank.balanced:
        raise ValueError("Wrong feedback controller")
    x = 0.0
    previous = None
    mismatch = []
    for i, (note, row) in enumerate(zip(NOTES, data["rows"], strict=True), 1):
        expected = gesture(row["bow"])
        ranked = bank.rank(note, x, previous, 0.179)
        if not ranked or ranked[0] != expected:
            mismatch.append(i)
        previous = expected
        x = row["x_end"]
    return dict(sha256=hashlib.sha256(frozen).hexdigest(), mismatch=mismatch)


def feedback(row):
    # Keep the compact per-candidate control and sensor readings alongside
    # the verdict. A passing microphone reading can still hide a missed grip.
    b = row["bow"]
    a = row["audio"]
    return dict(
        grasp=b.get("squeeze", 4.8),
        balance=b.get("balance", 0),
        roll=b.get("roll_scale", 1),
        pressure=round(b["stroke"]["load"], 5),
        bridge_mm=round(b["stroke"]["distance"] * 1000, 2),
        slip_mm=round(row["slip_mm"], 4),
        heard=a["passed"],
        stable=a["hits"],
        windows=a["frames"],
        fundamental=round(100 * a["fundamental"], 2),
    )


def verify_take(data, path, expected, probes, bank):
    t = digest(data)
    rows = data["rows"]
    t["motions"] = [motion(r["bow"]) for r in rows]
    if data["mode"] in (*MODES[2:], "resonant-refine"):
        trials = data.get("practice", [])
        if len(trials) > len(NOTES) or any(len(group) > 32 for group in trials):
            raise ValueError("Practice budget exceeded")
        t["memory"] = recall_check(data, path)
        t["tries"] = [len(group) for group in trials]
        t["first_unload"] = [
            [r["first_unload_step"] for r in group] for group in trials
        ]
        t["feedback"] = [[feedback(r) for r in group] for group in trials]
        t["rules"] = [[r["rule"] for r in group] for group in trials]
        t["responses"] = [[outcome(r) for r in group] for group in trials]
        t["strategies"] = [group[-1]["rule"] if group else None for group in trials]
        if t["completed"] and len(trials) != len(NOTES):
            raise ValueError("Missing practice")
    elif "practice" in data:
        raise ValueError("A first take cannot use rehearsal")
    verify_plan(data, expected, probes, bank)
    if t["completed"]:
        wav = path.with_suffix(".wav")
        verified_wav(wav, t["pcm"])
        if audit(wav, NOTES) != [r["audio"] for r in rows]:
            raise ValueError("Wrong note verdict for recorded samples")
        joints = t["joints"] = data["joints"]
        if (
            joints["hinges"] != 44
            or joints["steps"] != STEPS + data["pickup"]["steps"]
            or not joints["min_limit_margin_deg"] > 0
        ):
            raise ValueError("Incomplete mechanical audit")
    return t


def collect(root, policy_path, first, count):
    if count < 1:
        raise ValueError("Empty test partition")
    base = Path("evidence")
    contents = (base / "adaptation-profile.json").read_bytes()
    source = json.loads((base / "recital.json").read_text())
    frozen = policy_path.read_bytes()
    policy = json.loads(frozen)
    if policy != json.loads(
        json.dumps(fit(contents, (base / "adaptation.json").read_bytes(), source))
    ):
        raise ValueError("Cannot reproduce policy from prior trials")
    bank = SkillBank.learn(source)
    shared = retrieve(json.loads(contents), NOTES, bank, 0.179)
    sha = hashlib.sha256(frozen).hexdigest()
    cases = []
    for seed in range(first, first + count):
        if seed in policy["development"] or seed == source["pickup"]["rack_seed"]:
            raise ValueError("Training scene in evaluation")
        world = json.loads(json.dumps(asdict(World.draw(seed))))
        case = dict(world=world)
        first_actions = []
        for mode in MODES:
            path = root / mode / f"{seed}.json"
            data = json.loads(path.read_text())
            using = mode in ("selective", "selective-refine")
            if (
                data["world"] != world
                or data["mode"] != mode
                or data["profile_sha256"] != policy["profile_sha256"]
                or data.get("policy_sha256") != (sha if using else None)
            ):
                raise ValueError("Trial or policy mismatch")
            probes = data.get("probes", [])
            if mode == "adapt":
                case["pickup"] = data.get("pickup")
                case["probes"] = probes
                if probes:
                    actions, _, case["decisions"] = select(
                        policy, shared, NOTES, probes, bank.data["stations"]
                    )
                else:
                    actions = []
                    case["decisions"] = []
            if (
                case["pickup"] != data.get("pickup")
                or case["probes"] != probes
                or (data["rows"] and not probes)
            ):
                raise ValueError("Different pickup or microphone input")
            if using and data.get("decisions", []) != case["decisions"]:
                raise ValueError("Cannot reproduce selection")
            if mode == "adapt":
                first_actions = [r["bow"] for r in data["rows"]]
            if mode == "selective":
                case["modified"] = [
                    i
                    for i, (before, after) in enumerate(
                        zip(first_actions, data["rows"], strict=False), 1
                    )
                    if before != after["bow"]
                ]
            case[mode] = verify_take(
                data, path, actions if using else shared, [] if using else probes, bank
            )
        case["change"] = compare(case["adapt"], case["selective"])
        case["practice_change"] = differences(case["refine"], case["selective-refine"])
        cases.append(case)
    return dict(
        format=FORMAT,
        comparisons=breakdown(cases),
        gate=GATES,
        profile_sha256=policy["profile_sha256"],
        policy_sha256=sha,
        development=policy["development"],
        first=first,
        scheduled=count,
        notes=[dict(name=n.name, bar=n.bar, duration=n.duration) for n in NOTES],
        totals={mode: stats(cases, mode) for mode in MODES},
        cases=cases,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--first", type=int, default=55000)
    parser.add_argument("--count", type=int, default=6)
    parser.add_argument(
        "--policy", type=Path, default=Path("evidence/selection-policy.json")
    )
    parser.add_argument("--out", type=Path)
    parser.add_argument("--html", type=Path)
    parser.add_argument("--sound", type=Path)
    args = parser.parse_args()
    if args.input.is_file():
        if not args.html or args.out:
            parser.error("Use --html to view a saved report")
        report = json.loads(args.input.read_text())
        if (
            report["format"] != FORMAT
            or report["gate"] != GATES
            or report["scheduled"] != len(report["cases"])
            or any(
                c["change"] != compare(c["adapt"], c["selective"])
                or c["practice_change"]
                != differences(c["refine"], c["selective-refine"])
                for c in report["cases"]
            )
            or report["comparisons"] != breakdown(report["cases"])
            or any(stats(report["cases"], m) != report["totals"][m] for m in MODES)
        ):
            parser.error("Incompatible report")
    else:
        if not args.out:
            parser.error("Expected a destination with --out")
        report = collect(args.input, args.policy, args.first, args.count)
        write(args.out, report)
    if args.html:
        render(report, args.html, args.sound, modes=MODES)
    for k, v in report["totals"].items():
        print(k, v["accepted"], v["passed"], v.get("attempts"), v["failures"])


if __name__ == "__main__":
    main()
