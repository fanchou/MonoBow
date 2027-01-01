"""Compare held-out first takes, with a full audit of score, feedback and posture."""

import argparse
import hashlib
import json
from dataclasses import asdict
from math import degrees
from pathlib import Path
from tempfile import TemporaryDirectory

from monobow.acquire import random_rack
from monobow.adapt import retrieve
from monobow.conditions import World
from monobow.debut import propose
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.resonance import load_rules
from monobow.selective import select
from monobow.train import write
from tools.adaptation_report import combined, compare, render
from tools.debut_fit import BASE, fit
from tools.debut_revision import revision
from tools.field_audit import run
from tools.field_report import NOTES
from tools.resonance_report import interventions, verify_phase
from tools.selection_report import verify_take

MODES = ("control", "debut")
FORMAT = "monobow.debut-evaluation/1"


def policies(revised=False):
    previous = None
    hashed = {}
    files = {}
    for key, name in (
        ("debut", "debut-revised" if revised else "debut-policy"),
        ("tone", "resonance-policy"),
        ("policy", "selection-policy"),
        ("profile", "adaptation-profile"),
    ):
        raw = (BASE / f"{name}.json").read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        field = key + "_sha256"
        if previous is not None and previous[field] != sha:
            raise ValueError("Incompatible policy chain")
        hashed[field] = sha
        files[key] = previous = json.loads(raw)
    expected = (
        revision() if revised else fit((BASE / "debut-training.json").read_bytes())
    )
    if expected != files["debut"]:
        raise ValueError("Cannot reproduce first-take policy")
    return files, hashed


def check_interruption(data, revised):
    """An aborted score has no final WAV. Reproduce its entire ordered prefix
    and rejection from the recorded draw. The repetition never earns credit."""
    if not data.get("error") or data.get("pcm"):
        raise ValueError("Unexplained partial take")
    pilot = data["mode"] == "debut"
    name = "debut-revised" if revised else "debut-policy"
    with TemporaryDirectory() as folder:
        seed = data["world"]["seed"]
        run(
            seed,
            mode=data["mode"],
            lesson=BASE / "recital.json",
            out=Path(folder),
            profile=BASE / "adaptation-profile.json",
            policy=BASE / "selection-policy.json",
            tone=BASE / "resonance-policy.json",
            guard_tone=not pilot,
            debut=BASE / f"{name}.json" if pilot else None,
        )
        replay = json.loads((Path(folder) / f"{seed}.json").read_bytes())
        if replay != data:
            raise ValueError("Cannot reproduce rejection or partial scores")


def collect(root, first, count, *, revised=False):
    if count <= 0 or first < 0 or first + count > 2**32:
        raise ValueError("Expected a nonempty scene range")
    files, hashed = policies(revised)
    planner = files["debut"]
    source = json.loads((BASE / "recital.json").read_bytes())
    bank = SkillBank.learn(source)
    base = retrieve(files["profile"], NOTES, bank, 0.179)
    rules = load_rules(files["tone"])
    cases = []
    for seed in range(first, first + count):
        if seed in planner["development"] or seed == source["pickup"]["rack_seed"]:
            raise ValueError("Evaluation scene already seen in training")
        offset, yaw = random_rack(seed)
        world = json.loads(json.dumps(asdict(World.draw(seed))))
        c = dict(world=world, xyz_mm=(offset * 1000).tolist(), yaw_deg=degrees(yaw))
        for mode in MODES:
            path = root / mode / f"{seed}.json"
            data = json.loads(path.read_bytes())
            pilot = mode == "debut"
            if (
                data["mode"] != ("debut" if pilot else "resonant")
                or data["world"] != world
                or data.get("track_vibrato", False) is not pilot
                or data.get("guard_tone") is not True
                or data.get("prepare_release")
                or "postures" in data
                or "scan" in data
                or any(
                    data.get(k) != (None if k == "debut_sha256" and not pilot else v)
                    for k, v in hashed.items()
                )
            ):
                raise ValueError("Policy or scene mismatch")
            if not pilot:
                c.update(pickup=data.get("pickup"), probes=data.get("probes", []))
                if c["probes"]:
                    plan, _, c["decisions"] = select(
                        files["policy"], base, NOTES, c["probes"], bank.data["stations"]
                    )
                else:
                    plan, c["decisions"] = [], []
            if (
                data.get("pickup") != c["pickup"]
                or data.get("probes", []) != c["probes"]
                or data.get("decisions", []) != c["decisions"]
                or (data["rows"] and not plan)
            ):
                raise ValueError("Different starting state or trial measurements")
            expected = plan
            if pilot:
                expected, c["changes"] = propose(planner, NOTES, plan)
                if c["changes"] != data.get("changes", {}):
                    raise ValueError("Cannot reproduce attack decisions")
            c[mode] = verify_take(data, path, expected, [], bank)
            if not c[mode]["completed"]:
                check_interruption(data, revised)
                c[mode]["rejected_prefix_verified"] = True
                continue
            interventions(path, data, rules)
            if pilot:
                c[mode]["phase_notes"] = verify_phase(path, data, rules, bank)
        c["change"] = compare(c["control"], c["debut"])
        cases.append(c)
    return dict(
        format=FORMAT,
        gate=GATES,
        **hashed,
        first=first,
        scheduled=count,
        notes=[dict(name=n.name, bar=n.bar, duration=n.duration) for n in NOTES],
        totals={m: combined(cases, m) for m in MODES},
        cases=cases,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path)
    p.add_argument("--first", type=int)
    p.add_argument(
        "--revised",
        action="store_true",
        help="Validate the independent second comparison",
    )
    p.add_argument("--count", type=int, default=6)
    p.add_argument("--report", type=Path)
    p.add_argument("--html", type=Path)
    p.add_argument("--sound", action="store_true")
    args = p.parse_args()
    if args.report is None:
        args.report = BASE / ("debut-confirm.json" if args.revised else "debut.json")
    if args.first is None:
        args.first = 58000 if args.revised else 57000
    if args.sound and not (args.html and args.root):
        p.error("Use --sound with --root and --html")
    if args.root:
        data = collect(args.root, args.first, args.count, revised=args.revised)
        write(args.report, data)
    else:
        data = json.loads(args.report.read_bytes())
        if (
            data["format"] != FORMAT
            or data["gate"] != GATES
            or data["scheduled"] != len(data["cases"])
        ):
            raise ValueError("Unknown debut report")
    if args.html:
        if data["debut_sha256"] != policies(args.revised)[1]["debut_sha256"]:
            raise ValueError("Mislabeled first-take results")
        data = dict(data, revised=args.revised)
        render(
            data,
            args.html,
            args.root if args.sound else None,
            modes=MODES,
            page="debut.html",
        )


if __name__ == "__main__":
    main()
