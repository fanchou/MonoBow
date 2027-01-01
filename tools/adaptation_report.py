"""Pair the same unseen instrument across four policies and check actual recordings."""

import argparse
import base64
import hashlib
import json
import subprocess
import tempfile
from dataclasses import asdict
from pathlib import Path
from statistics import median

import numpy as np
from scipy.io import wavfile

from monobow.adapt import FORMAT, retrieve, tune
from monobow.conditions import World
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.ode import audit
from monobow.string import SR
from monobow.train import write
from monobow.transfer import gesture
from tools.field_report import NOTES, STEPS, digest, outcome, totals

MODES = ("direct", "uncalibrated", "adapt", "refine")


def verified_wav(path, identity):
    rate, pcm = wavfile.read(path)
    if (
        rate != SR
        or pcm.dtype != np.int16
        or pcm.shape != (round(SR * sum(n.duration for n in NOTES)),)
        or hashlib.sha256(pcm.tobytes()).hexdigest() != identity
    ):
        raise ValueError(f"Recording mismatch {path.name}")


def compare(before, after):
    changed = [[], []]
    for i in range(1, min(before["played"], after["played"]) + 1):
        a = str(i) not in before["failed"]
        b = str(i) not in after["failed"]
        if a != b:
            changed[int(a)].append(i)
    return dict(recovered=changed[0], regressed=changed[1])


def verify_plan(data, expected, tuning, bank):
    for i, r in enumerate(data["rows"]):
        b = gesture(r["bow"])
        if abs(r["x_end"]) > 0.1790001:
            raise ValueError("Over-travel")
        if data["mode"] in ("refine", "selective-refine", "resonant-refine"):
            attempts = data["practice"][i]
            if (
                not 1 <= len(attempts) <= 32
                or not attempts[-1]["passed"]
                or b != gesture(attempts[-1]["bow"])
                or r["audio"] != attempts[-1]["audio"]
            ):
                raise ValueError("Refinement and fresh performance disagree")
        elif b != tune(expected[i], NOTES[i], tuning, bank.data["stations"]):
            raise ValueError("Extra practice or unexpected motion in blind trial")


def combined(cases, mode):
    summary = totals(cases, mode)
    observed = [v[2] for c in cases for v in c[mode]["signals"] if v[2] is not None]
    return dict(
        summary,
        pitch_n=len(observed),
        median_p95=round(median(observed), 3) if observed else None,
    )


def motion(b):
    stroke = b["stroke"]
    return [
        round(1000 * b["stop"], 3),
        round(stroke["load"], 4),
        round(stroke["speed"] * 1000, 2),
        round(stroke["distance"] * 1000, 2),
        round(b["lateral"] * 100 + 1.5),
        b["finger"],
    ]


def collect(root, profile_path, first, count):
    if count < 1:
        raise ValueError("Expected at least one scene")
    frozen = profile_path.read_bytes()
    profile = json.loads(frozen)
    key = hashlib.sha256(frozen).hexdigest()
    if profile["format"] != FORMAT or profile["gate"] != GATES:
        raise ValueError("Wrong library or listener")
    original = json.loads(Path("evidence/recital.json").read_text())
    bank = SkillBank.learn(original)
    actions = retrieve(profile, NOTES, bank, 0.179)
    original_moves = [r["bow"] for r in original["rows"] if r["run"]]
    cases = []
    for seed in range(first, first + count):
        if seed in profile["development"] or seed == original["pickup"]["rack_seed"]:
            raise ValueError("Training instrument in test partition")
        world = json.loads(json.dumps(asdict(World.draw(seed))))
        case = dict(world=world)
        for mode in MODES:
            path = root / mode / f"{seed}.json"
            data = json.loads(path.read_text())
            if (
                mode != data["mode"]
                or data["world"] != world
                or (mode != "direct" and data["profile_sha256"] != key)
            ):
                raise ValueError("Mismatched profile, instrument or policy")
            if mode == "direct":
                case["pickup"] = data.get("pickup")
            if case["pickup"] != data.get("pickup"):
                raise ValueError("Rack or grip changed")
            t = digest(data)
            t["motions"] = [
                motion(original_moves[i] if mode == "direct" else row["bow"])
                for i, row in enumerate(data["rows"])
            ]
            if t["completed"]:
                audio = path.with_suffix(".wav")
                verified_wav(audio, t["pcm"])
                if audit(audio, NOTES) != [r["audio"] for r in data["rows"]]:
                    raise ValueError("Recorded and scored samples differ")
            if mode != "refine" and "practice" in data:
                raise ValueError("Practice outside refinement")
            if mode != "direct":
                probes = data.get("probes", [])
                if mode == "adapt":
                    case["probes"] = probes
                if mode == "refine":
                    if probes != case["probes"]:
                        raise ValueError("Changed probe measurements")
                    trials = data.get("practice", [])
                    t["tries"] = [len(q) for q in trials]
                    t["responses"] = [[outcome(r) for r in q] for q in trials]
                    t["strategies"] = [q[-1]["rule"] if q else None for q in trials]
                if data.get("pickup") and len(probes) != (
                    0 if mode == "uncalibrated" else 4
                ):
                    raise ValueError("Invalid probe count")
                verify_plan(data, actions, probes, bank)
                if t["completed"]:
                    joints = t["joints"] = data["joints"]
                    if (
                        joints["hinges"] != 44
                        or joints["steps"] != STEPS + case["pickup"]["steps"]
                        or joints["min_limit_margin_deg"] < 0
                    ):
                        raise ValueError("Incomplete joint audit")
            case[mode] = t
        case["change"] = compare(case["direct"], case["adapt"])
        case["probe_change"] = compare(case["uncalibrated"], case["adapt"])
        cases.append(case)
    return dict(
        gate=GATES,
        profile_sha256=key,
        development=profile["development"],
        first=first,
        scheduled=count,
        recipes=profile["recipes"],
        notes=[dict(name=n.name, bar=n.bar, duration=n.duration) for n in NOTES],
        totals={mode: combined(cases, mode) for mode in MODES},
        cases=cases,
    )


def render(report, html, recordings=None, *, modes=MODES):
    template = (
        Path(__file__).resolve().parents[1] / "monobow/web/adaptation.html"
    ).read_text()
    previews = {}
    if recordings:
        for c in report["cases"]:
            seed = c["world"]["seed"]
            for mode in modes:
                if c[mode]["completed"]:
                    path = recordings / mode / f"{seed}.wav"
                    verified_wav(path, c[mode]["pcm"])
                    # Encode only the preview. The listener always sees the original 24 kHz PCM.
                    with tempfile.TemporaryDirectory() as tmp:
                        clip = Path(tmp) / "clip.mp3"
                        subprocess.run(
                            [
                                "ffmpeg",
                                "-loglevel",
                                "error",
                                "-i",
                                str(path),
                                "-map_metadata",
                                "-1",
                                "-codec:a",
                                "libmp3lame",
                                "-b:a",
                                "64k",
                                "-write_xing",
                                "1",
                                str(clip),
                            ],
                            check=True,
                        )
                        mp3 = clip.read_bytes()
                    previews[f"{seed}/{mode}"] = base64.b64encode(mp3).decode("ascii")
    body = json.dumps(
        report, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    html.write_text(
        template.replace("__MUSIC__", json.dumps(previews)).replace(
            "__TRIALS__", body.replace("<", r"\u003c")
        ),
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Paired JSON or trial directory")
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--html", type=Path)
    parser.add_argument(
        "--sound", type=Path, help="Embed audio previews from verified WAV directories"
    )
    parser.add_argument("--first", type=int, default=54000)
    parser.add_argument("--count", type=int, default=6)
    args = parser.parse_args()
    if args.input.is_file():
        if not args.html or args.out or args.profile:
            parser.error("Use --html to render a saved report")
        data = json.loads(args.input.read_text())
        if data["gate"] != GATES or len(data["cases"]) != data["scheduled"]:
            parser.error("Incompatible report")
    else:
        if not args.out or not args.profile:
            parser.error("Expected --profile and --out")
        data = collect(args.input, args.profile, args.first, args.count)
        write(args.out, data)
    if args.html:
        render(data, args.html, args.sound)
    for mode, t in data["totals"].items():
        print(mode, t["accepted"], "notes", t["passed"], "takes", t["failures"])


if __name__ == "__main__":
    main()
