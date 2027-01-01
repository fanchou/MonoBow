"""Pair seeded trials. Retain every scheduled scene, including rejected takes."""

import argparse
import base64
import hashlib
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.acquire import random_rack
from monobow.conditions import World
from monobow.hand import SUBSTEPS
from monobow.listener import GATES
from monobow.memory import diagnosis
from monobow.ode import score
from monobow.physics import HZ
from monobow.solo import read_score
from monobow.string import SR
from monobow.train import write

NOTES = read_score(score()[0])
STEPS = round(sum(n.duration for n in NOTES) * HZ * SUBSTEPS)


def outcome(r):
    a = r["audio"]
    safe = (
        r["grip"]
        and r["peak_N"] <= 1
        and r["unloaded"] == 0
        and r["load_N"] > 0
        and r["slip_mm"] < 2
    )
    if r["passed"] != bool(safe and a["passed"]):
        raise ValueError("Inconsistent per-note verdict")
    return diagnosis(a, safe)


def digest(data):
    rows = data["rows"]
    verdicts = [outcome(r) for r in rows]
    complete = (
        len(rows) == len(NOTES) and data.get("steps") == STEPS and bool(data.get("pcm"))
    )
    passed = complete and not data.get("error") and all(s == "ok" for s in verdicts)
    if data["passed"] != passed:
        raise ValueError("Inconsistent take certificate")
    if not complete and not data.get("error"):
        raise ValueError("Missing rejection reason")
    events = [(i + 1, e) for i, r in enumerate(rows) for e in r.get("events", [])]
    if any(
        e["ms"] % 20 or e["ms"] < 180 or e["ms"] >= 1000 * NOTES[i - 1].duration
        for i, e in events
    ):
        raise ValueError("Non-causal event time")
    return dict(
        completed=complete,
        passed=passed,
        pcm=data.get("pcm"),
        error=data.get("error"),
        played=len(rows),
        accepted=verdicts.count("ok"),
        audio=sum(r["audio"]["passed"] for r in rows),
        stable=sum(r["audio"]["hits"] for r in rows),
        windows=sum(r["audio"]["frames"] for r in rows),
        failed={str(i + 1): v for i, v in enumerate(verdicts) if v != "ok"},
        peak_bow_N=max((r["peak_N"] for r in rows), default=None),
        peak_slip_mm=max((r["slip_mm"] for r in rows), default=None),
        peak_overlap_mm=max(data.get("peak_overlap_m", {}).values(), default=0) * 1000
        if complete
        else None,
        unloaded=sum(r["unloaded"] for r in rows),
        events=dict(Counter(e["kind"] for _, e in events)),
        corrected_notes=sorted(set(i for i, _ in events)),
        commands=[dict(note=i, **e) for i, e in events],
        # Compact per-note microphone and contact traces for the paired viewer.
        signals=[
            [
                r["audio"]["hits"],
                r["audio"]["frames"],
                round(r["audio"]["p95"], 2) if r["audio"]["p95"] is not None else None,
                round(r["audio"]["fundamental"] * 100, 2),
                r["audio"]["attack_ms"],
                r["audio"]["release_ms"],
                round(r["peak_N"], 4),
                round(r["slip_mm"], 4),
                r["unloaded"],
            ]
            for r in rows
        ],
    )


def pair(seed, before, after):
    world = json.loads(json.dumps(asdict(World.draw(seed))))
    if (
        before["world"] != world
        or after["world"] != world
        or before.get("pickup") != after.get("pickup")
    ):
        raise ValueError("Scene or pickup changed between policies")
    if before["mode"] != "direct" or after["mode"] != "feedback":
        raise ValueError("Expected a direct/feedback pair")
    offset, yaw = random_rack(seed)
    a, b = digest(before), digest(after)
    # Compare paired outcomes at the same score position. Earlier corrections
    # can affect later notes through the continuous arm and string state.
    change = {}
    for i, (x, y) in enumerate(zip(before["rows"], after["rows"], strict=False), 1):
        if x["passed"] != y["passed"]:
            change[str(i)] = 1 if y["passed"] else -1
    return dict(
        world=world,
        xyz_mm=(offset * 1000).tolist(),
        yaw_deg=float(np.degrees(yaw)),
        pickup=before.get("pickup"),
        direct=a,
        feedback=b,
        recovered=[int(i) for i, v in change.items() if v > 0],
        regressed=[int(i) for i, v in change.items() if v < 0],
    )


def totals(cases, mode):
    trials = [case[mode] for case in cases]
    sums = {
        name: sum(t[name] for t in trials)
        for name in (
            "completed",
            "passed",
            "played",
            "accepted",
            "audio",
            "stable",
            "windows",
            "unloaded",
        )
    }
    return dict(
        **sums,
        failures=dict(Counter(v for t in trials for v in t["failed"].values())),
        events=dict(sum((Counter(t["events"]) for t in trials), Counter())),
    )


def aggregate(direct, feedback, first, count):
    if count <= 0:
        raise ValueError("Need at least one paired trial")
    cases = []
    for seed in range(first, first + count):
        name = f"{seed}.json"
        files = [f / name for f in feedback if (f / name).is_file()]
        if len(files) != 1:
            raise ValueError(f"Expected exactly one feedback trial for {seed}")
        cases.append(
            pair(
                seed,
                json.loads((direct / name).read_text()),
                json.loads(files[0].read_text()),
            )
        )
    return dict(
        gate=GATES,
        physics_hz=HZ * SUBSTEPS,
        steps_per_take=STEPS,
        notes=[dict(name=n.name, bar=n.bar, beats=n.duration) for n in NOTES],
        scheduled=len(cases),
        pickups=sum(c["pickup"] is not None for c in cases),
        direct=totals(cases, "direct"),
        feedback=totals(cases, "feedback"),
        recovered=sum(len(c["recovered"]) for c in cases),
        regressed=sum(len(c["regressed"]) for c in cases),
        cases=cases,
    )


def supplements(result, practice=None, retained=None, checks=()):
    """Keep development and follow-up trials out of the original comparison."""
    by_seed = {c["world"]["seed"]: c for c in result["cases"]}

    def scene(d, mode):
        case = by_seed[d["world"]["seed"]]
        if (
            d["mode"] != mode
            or d["world"] != case["world"]
            or d.get("pickup") != case["pickup"]
        ):
            raise ValueError("Different trial configuration")
        return case

    for path in checks:
        d = json.loads(path.read_text())
        case = scene(d, "guarded")
        if "guarded" in case:
            raise ValueError("Duplicate follow-up")
        case["guarded"] = dict(digest(d), joints=d.get("joints"))
    if not practice and not retained:
        return
    if not practice or not retained:
        raise ValueError("Expected both a certified take and an independent reload")
    d, replay = [json.loads(path.read_text()) for path in (practice, retained)]
    case = scene(d, "learn")
    if case is not scene(replay, "retained"):
        raise ValueError("Learning and recall use different scenes")
    a, b = digest(d), digest(replay)
    if not a["passed"] or not b["passed"] or a["pcm"] != b["pcm"]:
        raise ValueError("Recall did not reproduce the certified performance")
    trials = []
    controls = {}
    for i, (attempts, performed, recalled) in enumerate(
        zip(d["practice"], d["rows"], replay["rows"], strict=True), 1
    ):
        if (
            not 1 <= len(attempts) <= 32
            or outcome(attempts[-1]) != "ok"
            or attempts[-1]["audio"] != performed["audio"]
            or recalled["audio"] != performed["audio"]
            or attempts[-1]["bow"] != recalled["bow"]
            or performed["events"] != recalled["events"]
        ):
            raise ValueError("Practice, performance or control mismatch")
        trials.append([[r["rule"], outcome(r)] for r in attempts])
        if "without_feedback" in recalled:
            other = recalled["without_feedback"]
            if not recalled["events"]:
                raise ValueError("No control intervention")
            if "error" in other:
                controls[str(i)] = dict(error=other["error"])
            else:
                controls[str(i)] = dict(
                    verdict=outcome(other),
                    hits=other["audio"]["hits"],
                    p95=other["audio"]["p95"],
                )
    result["practice"] = dict(
        seed=d["world"]["seed"],
        trials=trials,
        checks=controls,
        joints=replay["joints"],
        attempts=sum(map(len, trials)),
        take=b,
    )


def render(result, path, recording=None):
    template = (
        Path(__file__).resolve().parents[1] / "monobow/web/field.html"
    ).read_text()
    src = ""
    if recording:
        rate, samples = wavfile.read(recording)
        if (
            rate != SR
            or samples.ndim != 1
            or samples.dtype != np.int16
            or (
                "practice" not in result
                or hashlib.sha256(samples.tobytes()).hexdigest()
                != result["practice"]["take"]["pcm"]
            )
        ):
            raise ValueError("Audio is not the verified retained take")
        src = "data:audio/wav;base64," + base64.b64encode(
            recording.read_bytes()
        ).decode("ascii")
    payload = json.dumps(
        result, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    path.write_text(
        template.replace("__AUDIO__", src).replace(
            "__PAIRED__", payload.replace("<", r"\u003c")
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "direct", type=Path, help="Raw baseline directory or paired result JSON"
    )
    p.add_argument("feedback", type=Path, nargs="*")
    p.add_argument("--first", type=int, default=53000)
    p.add_argument("--count", type=int, default=30)
    p.add_argument("--out", type=Path)
    p.add_argument("--html", type=Path)
    p.add_argument("--practice", type=Path)
    p.add_argument("--retained", type=Path)
    p.add_argument("--recording", type=Path)
    p.add_argument("--check", type=Path, action="append", default=[])
    a = p.parse_args()
    if a.direct.is_file():
        if a.feedback or a.practice or a.retained or a.check or a.out or not a.html:
            p.error("Render an existing report with --html and an optional --recording")
        result = json.loads(a.direct.read_text())
        if result["gate"] != GATES or result["scheduled"] != len(result["cases"]):
            p.error("Incompatible report")
    else:
        if not a.feedback or not a.out:
            p.error("Pairing requires feedback directories and --out")
        result = aggregate(a.direct, a.feedback, a.first, a.count)
        supplements(result, a.practice, a.retained, a.check)
        write(a.out, result)
    if a.html:
        render(result, a.html, a.recording)
    print({k: v for k, v in result.items() if k not in ("cases", "notes", "practice")})
