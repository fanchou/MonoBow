"""Run the single-note experiment, learn connected phrases, and record an A/B replay."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from . import ensemble, solo
from .build import page
from .feedback import FPS, response
from .foley import foley
from .hand import FIELDS, SUBSTEPS
from .listener import GATES, listen
from .melody import diagnosis, pcm, replay
from .ode import contact, score
from .physics import HZ
from .string import SR
from .train import write
from .violin import EXTRA


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def package(out, comparison, seed, rounds):
    """Only add feedback after the last note in a phrase has sounded."""
    take = load(out / "take.json")
    old = load(comparison / "take.json")
    records = load(out / "search.json")
    sheet = take["score"]
    notes = solo.read_score(sheet)
    rows = []
    media = []
    head = 0

    def add(entry, run, wave, trace, number):
        nonlocal head
        start = entry.get("first", 0)
        errors = [a for a in entry["reports"] if not a["passed"]]
        actions = entry["actions"]
        pos = 0
        for j, (g, a) in enumerate(zip(actions, entry["reports"], strict=True)):
            n = notes[start + j]
            last = j == len(actions) - 1
            event = response(
                errors[0] if errors and last and not run else {**a, "passed": True},
                n.duration,
            )
            frames = (
                event["ready"] + 3
                if last and (errors or run == 2)
                else event["verdict"]
            )
            end = pos + round(n.duration * SR)
            samples = wave[pos:end]
            tr = trace[pos // 240 : end // 240]
            _, ear = listen(
                samples.astype(float) / 32767, target=n.hz, eighth=n.duration == 0.5
            )
            clip = np.zeros(frames * (SR // FPS))
            clip[: len(samples)] = samples / 32767
            if "impact" in event:
                foley(clip, event, SR, np.random.default_rng([seed, len(rows)]), FPS)
            reason = diagnosis(a)
            if not a["timing"] and ("join_in" in a or "join_out" in a):
                reason = "过拍未通过"
            if a.get("vibrato") is False or a.get("preserved") is False:
                reason = "揉弦未达标"
            hand = contact(np.repeat(tr, 10, axis=0))
            rows.append(
                dict(
                    index=start + j,
                    run=run,
                    rule=entry.get("method", "逐音基线" if run == 1 else "整句复演"),
                    hand=hand,
                    bow=g,
                    audio=a,
                    reason=reason,
                    start=head,
                    frames=frames,
                    event=event,
                    selected=entry.get("selected", False),
                    utility=None if run else entry["score"],
                    group=number,
                    groupEnd=len(rows) + len(actions) - j - 1,
                    groupStart=len(rows) - j,
                    errors=len(errors),
                )
            )
            media.append((pcm(clip), tr, ear))
            head += frames
            pos = end
        if pos != len(wave):
            raise ValueError("Replay does not fit the score")

    for i, entry in enumerate(records):
        with np.load(out / f"pass-{i}.npz") as body:
            add(entry, 0, body["wave"], body["trace"], i)
    for run, (folder, entry) in enumerate(((comparison, old), (out, take)), 1):
        path = folder / "performance.wav"
        sr, recording = wavfile.read(path if path.exists() else folder / "take.wav")
        if sr != SR or entry["score"] != sheet:
            raise ValueError("A/B recordings must share the same score and clock")
        with np.load(folder / "performance.npz") as body:
            add(entry, run, recording, body["trace"][::10], -run)
    accepted = (out / "performance.wav").exists()
    result = dict(
        score=sheet,
        notes=[asdict(n) for n in notes],
        violin=True,
        physical=True,
        autonomous=True,
        phrasing=True,
        seed=seed,
        rounds=rounds,
        frames=head,
        passed=accepted,
        rows=rows,
        gate=GATES,
        hand_fields=FIELDS + EXTRA,
        physics_hz=HZ * SUBSTEPS,
        rig=dict(height=0.0),
    )
    write(out / "lesson.json", result)
    wavfile.write(out / "lesson.wav", SR, np.concatenate([m[0] for m in media]))
    (out / "MonoBow-Concert.html").write_text(
        page(replay(result, media), melody=True), encoding="utf8"
    )
    return result


def train(out, seed=17, rounds=2, sheet=None):
    if rounds < 1:
        raise ValueError("One or more rounds required")
    out.mkdir(parents=True, exist_ok=False)
    data, _ = solo.train(out / "notes", seed=seed, sheet=sheet)
    del _
    if not data["passed"]:
        raise RuntimeError("The reference must pass its own detached audit")
    notes = solo.read_score(data["score"])
    saved, _ = ensemble.memory(notes, data)
    comparison = out / "reference"
    comparison.mkdir()
    ensemble.verify(comparison, data, saved)
    if (comparison / "performance.wav").read_bytes() != (
        out / "notes" / "performance.wav"
    ).read_bytes():
        raise RuntimeError("Detached control did not reproduce")
    plan, _ = ensemble.learn(out, data, seed, rounds)
    ensemble.verify(out, data, plan)
    return package(out, comparison, seed, rounds)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--rounds", type=int, default=2)
    p.add_argument("--score", type=Path)
    args = p.parse_args()
    result = train(
        args.out, args.seed, args.rounds, load(args.score) if args.score else score()[0]
    )
    if not result["passed"]:
        raise SystemExit("Uncertified take. See take.json.")
