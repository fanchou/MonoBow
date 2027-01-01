"""Verify first takes, isolated microphone interventions and fresh certifications."""

import argparse
import base64
import copy
import hashlib
import io
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.adapt import retrieve
from monobow.conditions import World
from monobow.intonation import VibratoMonitor
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.ode import grade
from monobow.resonance import DECIDE_MS, ToneMonitor, load_rules
from monobow.selective import select
from monobow.string import SR
from monobow.train import write
from monobow.transfer import gesture
from tools.adaptation_report import compare, render, verified_wav
from tools.field_report import NOTES, outcome
from tools.resonance_fit import BASE, fit
from tools.selection_report import breakdown, differences, stats, verify_take

FORMAT = "monobow.resonance-evaluation/1"
MODES = ("selective", "resonant", "selective-refine", "resonant-refine")
CUT = DECIDE_MS * SR // 1000


def digest(samples):
    return hashlib.sha256(samples.tobytes()).hexdigest()


def decision(samples, action, note, rules, *, slip_mm=None):
    """Recompute the single decision using only the recorded microphone prefix."""
    if len(samples) != CUT or samples.dtype != np.int16:
        raise ValueError("Expected the original microphone prefix")
    listener = ToneMonitor(note.hz, 0, rules, guard=slip_mm is not None)
    listener.start(action)
    for chunk in np.split(samples.astype(float) / 32767, DECIDE_MS // 20):
        if slip_mm is not None:
            listener.sense_grip(slip_mm / 1000)
        listener.observe(chunk)
    return listener.events


def curve(wav, note, row):
    metrics, track = grade(wav, note)
    if metrics != row["audio"]:
        raise ValueError("The microphone and the saved verdict differ")
    return dict(
        outcome=outcome(row),
        stable=metrics["hits"],
        windows=metrics["frames"],
        fundamental=metrics["fundamental"],
        curve=np.round(track[:, 4] * 100, 2).tolist(),
    )


def effect(wav, note, row, path):
    control = row["without_tone"]
    if "error" in control:
        return dict(error=control["error"])
    sr, off = wavfile.read(path)
    if (
        sr != SR
        or off.dtype != np.int16
        or off.shape != wav.shape
        or digest(off) != control["pcm"]
        or not np.array_equal(off[:CUT], wav[:CUT])
        or digest(wav[:CUT]) != control["prefix_sha256"]
        or not 0 <= control["travel_difference_mm"] < 1e-6
        or any(e["kind"] == "tone" for e in control["row"]["events"])
    ):
        raise ValueError("Invalid isolated comparison")
    return dict(
        **{k: v for k, v in control.items() if k != "row"},
        before=curve(off, note, control["row"]),
        after=curve(wav, note, row),
    )


def interventions(path, data, rules):
    result = {}
    if not data.get("pcm"):
        if data["rows"]:
            raise ValueError("Unverifiable partial performance")
        return result
    _, wav = wavfile.read(path.with_suffix(".wav"))
    t = 0
    for i, (note, row) in enumerate(zip(NOTES, data["rows"], strict=True), 1):
        end = t + round(note.duration * SR)
        b = gesture(row["bow"])
        events = [e for e in row["events"] if e["kind"] in ("tone", "veto")]
        slip = row.get("prefix_slip_mm")
        if (slip is not None) != data.get("guard_tone", False) or (
            slip is not None and not 0 <= slip <= row["slip_mm"]
        ):
            raise ValueError("Invalid grip sensor prefix")
        expected = decision(wav[t : t + CUT], b, note, rules, slip_mm=slip)
        if events != expected:
            raise ValueError("Cannot reproduce microphone decision")
        test = data["mode"] == "resonant" and any(e["kind"] == "tone" for e in events)
        if test != ("without_tone" in row):
            raise ValueError("Missing or extra control recording")
        if test:
            off = path.with_name(f"{path.stem}-off-{i}.wav")
            result[str(i)] = effect(wav[t:end], note, row, off)
        t = end
    return result


def totals(cases):
    effects = Counter()
    for c in cases:
        for r in c["effects"].values():
            if "error" in r:
                effects["unverified"] += 1
            else:
                a = r["before"]["outcome"] == "ok"
                b = r["after"]["outcome"] == "ok"
                effects[
                    ("persistent", "recovered", "regressed", "preserved")[2 * a + b]
                ] += 1
    return dict(breakdown(cases, MODES), isolated=dict(effects))


def verify_phase(path, data, rules, bank):
    """Replay every 20 ms command from the recorded samples, including bias lag."""
    checks = {}
    if not data["rows"]:
        return checks
    _, wav = wavfile.read(path.with_suffix(".wav"))
    start = 0
    for i, (note, row) in enumerate(zip(NOTES, data["rows"], strict=True), 1):
        end = start + round(note.duration * SR)
        b = gesture(row["bow"])
        station = min(bank.data["stations"], key=lambda s: abs(s["angle"] - b.angle))
        monitor = VibratoMonitor(
            note.hz, station["slope"], rules, guard=data.get("guard_tone", False)
        )
        monitor.start(b)
        for j, chunk in enumerate(
            np.split(wav[start:end] / 32767.0, round(note.duration * 50))
        ):
            for k in range(j * 20, j * 20 + 20):
                monitor.control(k, b.stroke.load, b.stroke.speed)
            if monitor.guard and (j + 1) * 20 == DECIDE_MS:
                # Keep the original mm measurement, without another rounding step.
                monitor.slip_mm = row["prefix_slip_mm"]
            monitor.observe(chunk)
        if row["events"] != monitor.events:
            raise ValueError("Cannot reproduce phase feedback")
        if b.rate and b.depth:
            checks[str(i)] = {
                k: row["audio"][k] for k in ("p95", "rate", "depth", "fit", "vibrato")
            }
        start = end
    return checks


def followup_stats(cases):
    """Never pool experiments prompted by test errors into blind results."""
    result = {}
    for key in ("guard", "supplement", "release"):
        subset = [c for c in cases if key in c]
        if subset:
            mode = "resonant" if key == "guard" else "resonant-refine"
            summary = stats([{mode: c[key]} for c in subset], mode)
            result[key] = dict(scheduled=len(subset), **summary)
    return result


def collect(root, first, count, tone, supplement=None, followup=False):
    if count < 1:
        raise ValueError("Empty partition")
    frozen = tone.read_bytes()
    controller = json.loads(frozen)
    if controller != fit(json.loads((BASE / "resonance-training.json").read_bytes())):
        raise ValueError("Cannot reproduce tone policy")
    sha = hashlib.sha256(frozen).hexdigest()
    rules = load_rules(controller)
    policy = (BASE / "selection-policy.json").read_bytes()
    profile = (BASE / "adaptation-profile.json").read_bytes()
    if hashlib.sha256(policy).hexdigest() != controller["policy_sha256"]:
        raise ValueError("Different source policy")
    selector = json.loads(policy)
    if hashlib.sha256(profile).hexdigest() != selector["profile_sha256"]:
        raise ValueError("Different action library")
    source = json.loads((BASE / "recital.json").read_bytes())
    bank = SkillBank.learn(source)
    plan = retrieve(json.loads(profile), NOTES, bank, 0.179)
    cases = []
    extra = (
        {int(p.stem) for p in supplement.glob("?????.json")} if supplement else set()
    )
    if supplement and (not extra or not extra.issubset(range(first, first + count))):
        raise ValueError("Expected supplemental performances in the same partition")
    for seed in range(first, first + count):
        if seed in controller["development"] or seed == source["pickup"]["rack_seed"]:
            raise ValueError("Development environment in test partition")
        world = json.loads(json.dumps(asdict(World.draw(seed))))
        c = dict(world=world)
        groups = [*MODES]
        if seed in extra:
            groups.append("supplement")
        if followup:
            groups.extend(["guard", "release"])
        for key in groups:
            phase = key in ("supplement", "release")
            guard = key == "guard"
            mode = "resonant-refine" if phase else "resonant" if guard else key
            enabled = mode in ("resonant", "resonant-refine")
            path = (supplement if key == "supplement" else root / key) / f"{seed}.json"
            data = json.loads(path.read_bytes())
            if (
                data["world"] != world
                or data["mode"] != mode
                or data.get("track_vibrato", False) is not phase
                or data.get("guard_tone", False) is not guard
                or data.get("prepare_release", False) is not (key == "release")
                or data["policy_sha256"] != controller["policy_sha256"]
                or data["profile_sha256"] != selector["profile_sha256"]
                or data.get("tone_sha256") != (sha if enabled else None)
            ):
                raise ValueError("Trial identity mismatch")
            if mode == MODES[0]:
                c["pickup"] = data.get("pickup")
                c["probes"] = data.get("probes", [])
                if c["probes"]:
                    actions, _, c["decisions"] = select(
                        selector, plan, NOTES, c["probes"], bank.data["stations"]
                    )
                else:
                    actions, c["decisions"] = [], []
            if (
                data.get("pickup") != c["pickup"]
                or data.get("probes", []) != c["probes"]
                or data.get("decisions", []) != c["decisions"]
                or (data["rows"] and not c["probes"])
            ):
                raise ValueError("Different initial actions or measurements")
            c[key] = verify_take(data, path, actions, [], bank)
            effects = interventions(path, data, rules if enabled else {})
            if guard:
                c["guard_effects"] = effects
                c["guard_change"] = compare(c["resonant"], c[key])
            if key == "resonant":
                c["effects"] = effects
                c["modified"] = [int(n) for n in effects]
            if phase:
                c[key]["phase_notes"] = verify_phase(path, data, rules, bank)
                c[key]["release_actions"] = {
                    str(i): [r["bow"]["release_force"], r["bow"]["release_balance"]]
                    for i, r in enumerate(data["rows"], 1)
                    if "release_force" in r["bow"]
                }
            if c[key].get("memory"):
                memory = json.loads(path.with_name(f"{seed}-skills.json").read_bytes())
                if (
                    memory.get("tone") != (controller if enabled else None)
                    or memory.get("track_vibrato", False) is not phase
                ):
                    raise ValueError("Wrong controller in saved skill")
        c["change"] = compare(c[MODES[0]], c[MODES[1]])
        c["practice_change"] = differences(c[MODES[2]], c[MODES[3]])
        cases.append(c)
    return dict(
        format=FORMAT,
        gate=GATES,
        first=first,
        scheduled=count,
        controller=controller,
        tone_sha256=sha,
        notes=[dict(name=n.name, bar=n.bar, duration=n.duration) for n in NOTES],
        cases=cases,
        totals={m: stats(cases, m) for m in MODES},
        comparisons=totals(cases),
        followup=followup_stats(cases),
    )


def with_samples(report, root):
    """Embed lossless on/off snippets separately from the four full takes."""
    data = copy.deepcopy(report)
    starts = np.cumsum([0] + [round(n.duration * SR) for n in NOTES])
    for c in data["cases"]:
        if not c["effects"]:
            continue
        stem = root / "resonant" / str(c["world"]["seed"])
        src = stem.with_suffix(".wav")
        verified_wav(src, c["resonant"]["pcm"])
        _, wav = wavfile.read(src)
        for key, e in c["effects"].items():
            if "error" in e:
                continue
            i = int(key)
            audio = wav[starts[i - 1] : starts[i]]
            f = stem.with_name(f"{stem.name}-off-{key}.wav")
            rate, off = wavfile.read(f)
            if (
                rate != SR
                or off.dtype != np.int16
                or off.shape != audio.shape
                or digest(off) != e["pcm"]
                or not np.array_equal(off[:CUT], audio[:CUT])
            ):
                raise ValueError("Unexpected preview samples")
            buf = io.BytesIO()
            wavfile.write(buf, SR, audio)
            e["clips"] = [
                base64.b64encode(x).decode("ascii")
                for x in [f.read_bytes(), buf.getvalue()]
            ]
    return data


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("--first", type=int, default=56000)
    cli.add_argument("--count", type=int, default=6)
    cli.add_argument("--tone", type=Path, default=BASE / "resonance-policy.json")
    cli.add_argument("--out", type=Path)
    cli.add_argument(
        "--supplement",
        type=Path,
        help="Post-hoc phase tracking, excluded from paired totals",
    )
    cli.add_argument("--html", type=Path)
    cli.add_argument("--sound", type=Path)
    cli.add_argument(
        "--followup",
        action="store_true",
        help="Also verify guard/ and release/ under input, outside paired totals",
    )
    a = cli.parse_args()
    if a.input.is_file():
        if not a.html or a.out or a.supplement or a.followup:
            cli.error("Use --html to view an archived report")
        d = json.loads(a.input.read_bytes())
        if (
            d["format"] != FORMAT
            or d["gate"] != GATES
            or d["followup"] != followup_stats(d["cases"])
            or d["scheduled"] != len(d["cases"])
            or d["comparisons"] != totals(d["cases"])
            or any(stats(d["cases"], m) != d["totals"][m] for m in MODES)
            or any(
                c["change"] != compare(c[MODES[0]], c[MODES[1]])
                or c["practice_change"] != differences(c[MODES[2]], c[MODES[3]])
                for c in d["cases"]
            )
        ):
            cli.error("Incompatible report")
    else:
        if not a.out:
            cli.error("Expected --out")
        d = collect(a.input, a.first, a.count, a.tone, a.supplement, a.followup)
        write(a.out, d)
    for m, t in d["totals"].items():
        print(
            m, t["accepted"], t["passed"], t["events"], t["failures"], t.get("attempts")
        )
    print(d["comparisons"])
    for k, t in d["followup"].items():
        print(
            "follow-up",
            k,
            t["accepted"],
            t["passed"],
            t["events"],
            t["failures"],
            t.get("attempts"),
        )
    if a.html:
        modes = (*MODES, "release") if "release" in d["followup"] else MODES
        render(with_samples(d, a.sound) if a.sound else d, a.html, a.sound, modes=modes)


if __name__ == "__main__":
    main()
