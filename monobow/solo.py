"""Learn a performance of an unannotated score in the four-string simulator."""

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from .build import page
from .explore import Player, calibrate
from .hand import FIELDS, SUBSTEPS
from .listener import GATES, listen
from .melody import measure, pcm, replay
from .ode import IncompleteCoverage, audit, recorder, score, verify_contacts, vibrato
from .physics import HZ
from .string import SR
from .train import write
from .violin import EXTRA, Violin


@dataclass(frozen=True)
class Event:
    name: str
    beats: float
    bar: int
    beat: float
    duration: float
    hz: float


def read_score(sheet):
    if (
        set(sheet) - {"title", "bpm", "key", "bars", "source"}
        or sheet.get("bpm") != 60
        or not sheet.get("bars")
        or sheet.get("key", "D") != "D"
    ):
        raise ValueError("Expected an unannotated score at 60 BPM")
    out = []
    for i, bar in enumerate(sheet["bars"], 1):
        beat = 0.0
        for name, value in bar:
            if (
                type(name) is not str
                or len(name) not in (2, 3)
                or name[0] not in "CDEFGAB"
                or name[1:-1] not in ("", "#")
                or name[-1] not in "3456"
                or type(value) not in (int, float)
                or value not in (0.5, 1, 1.5, 2)
            ):
                raise ValueError("Invalid pitch or note length")
            degree = (0, 2, 4, 5, 7, 9, 11)["CDEFGAB".index(name[0])]
            step = (int(name[-1]) - 4) * 12 + degree + int("#" in name) - 9
            out.append(
                Event(
                    name, float(value), i, beat, float(value), 440.0 * 2 ** (step / 12)
                )
            )
            beat += value
        if beat != 4:
            raise ValueError(f"Bar {i} is incomplete")
    return out


def listen_trial(samples, note):
    a, ear = measure(samples.astype(float) / 32767, note)
    rate, depth, fit = vibrato(ear, minimum=12)
    a.update(tone_passed=a["passed"], rate=rate, depth=depth, fit=fit)
    return a, ear


def learn(notes, seed, limit, expression=1.0, *, factory=Violin):
    probes = []
    initial = factory()

    def hear(b):
        w, _ = initial.fork().play(b)
        a, _ = listen(pcm(w).astype(float) / 32767, eighth=True)
        probes.append(dict(bow=asdict(b), pitch=a["pitch"]))
        return a["pitch"]

    stations = calibrate(hear)
    print("耳测标定", stations, flush=True)
    player = Player(
        stations,
        seed,
        expression,
        travel=getattr(initial, "travel_limit", 0.269),
        coupled_drives=getattr(initial, "coupled_drives", False),
        soft_landing=getattr(initial, "soft_landing", False),
    )
    rows, media, record = recorder(notes, seed, listen_trial)
    rig = initial
    plan = []
    for i, note in enumerate(notes):
        states = []
        offset = len(rows)

        def audition(g, label, rig=rig, i=i, states=states):
            candidate = rig.fork()
            w, tr = candidate.play(g)
            a = record(i, g, 0, label, w, tr)
            rows[-1].update(selected=False, utility=round(player.value(g, a), 5))
            states.append((candidate, g))
            return a

        def admissible(index, states=states, offset=offset):
            candidate, _ = states[index]
            rows[offset + index]["review_peak_N"] = candidate.stroke_peak
            return candidate.stroke_peak <= candidate.peak_limit

        pick = player.choose(
            note.hz,
            note.duration,
            audition,
            limit,
            admissible=admissible if hasattr(rig, "peak_limit") else None,
        )
        if pick is None:
            break
        rows[offset + pick]["selected"] = True
        rig, g = states[pick]
        plan.append(g)
        print(
            "选用",
            i + 1,
            pick + 1,
            "/",
            len(states),
            g.finger,
            round(g.shift * 1000, 2),
            round(g.rate, 2),
            flush=True,
        )
    return (
        plan,
        rows,
        media,
        record,
        dict(probes=probes, stations=[asdict(r) for r in stations]),
    )


def annotate(rows, notes, recording):
    """Describe short modulated strokes for playback, separately from certification."""
    pos = 0
    for row in rows:
        if not row["run"]:
            continue
        note = notes[row["index"]]
        end = pos + round(SR * note.duration)
        if row["bow"]["depth"] and "rate" not in row["audio"]:
            a, _ = listen_trial(recording[pos:end], note)
            row["modulation"] = {k: a[k] for k in ("rate", "depth", "fit")}
        pos = end


def train(
    out, seed=17, limit=32, sheet=None, expression=1.0, *, factory=Violin, learner=learn
):
    if limit < 1 or not 0 <= expression <= 2:
        raise ValueError("Invalid search budget or expression weight")
    reference = score()[0]
    if sheet is None:
        sheet = reference
    sheet = {"title": "四弦练习", "key": "D", "source": "", **sheet}
    notes = read_score(sheet)
    out.mkdir(parents=True, exist_ok=False)
    plan, rows, media, record, mapping = learner(
        notes, seed, limit, expression, factory=factory
    )
    passed = False
    if len(plan) == len(notes):
        # From this point on no feedback can reach the player.
        frozen = tuple(plan)
        fresh = factory()
        waves = []
        traces = []
        for i, g in enumerate(frozen):
            w, tr = fresh.play(g)
            if hasattr(fresh, "peak_limit") and fresh.stroke_peak > fresh.peak_limit:
                raise RuntimeError(f"Bow force limit exceeded on note {i + 1}")
            a = record(i, g, 1, "冻结动作复演", w, tr)
            waves.append(w)
            traces.append(tr)
            print(
                "复核",
                i + 1,
                a["passed"],
                round(a.get("depth", 0), 2),
                a.get("rate", 0),
                flush=True,
            )
        wave = np.concatenate(waves)
        trace = np.vstack(traces)
        if abs(fresh.d.time - len(wave) / SR) > 0.00001 or abs(wave).max() >= 1:
            raise RuntimeError("Invalid recording")
        wavfile.write(out / "take.wav", SR, pcm(wave))
        reports = audit(out / "take.wav", notes)
        if reports != [r["audio"] for r in rows[-len(frozen) :]]:
            raise RuntimeError("PCM audit failed")
        passed = all(a["passed"] for a in reports)
        try:
            verify_contacts(trace, plan, all_strings=sheet["bars"] == reference["bars"])
        except IncompleteCoverage as error:
            # Keep the failed control for inspection. Unexpected contacts
            # and truncated physics still raise, and no certificate is issued.
            mapping["coverage_error"] = str(error)
            passed = False
        annotate(rows, notes, pcm(wave))
        np.savez_compressed(out / "performance.npz", trace=trace, waveform=wave)
    result = dict(
        score=sheet,
        notes=[asdict(n) for n in notes],
        violin=True,
        autonomous=True,
        physical=True,
        hand_fields=FIELDS + EXTRA,
        physics_hz=HZ * SUBSTEPS,
        seed=seed,
        limit=limit,
        expression=expression,
        gate=GATES,
        rig=dict(height=0.0),
        passed=passed,
        frames=sum(r["frames"] for r in rows),
        rows=rows,
        **mapping,
    )
    if hasattr(factory, "audit_hand") and len(plan) == len(notes):
        result.update(fresh.audit_hand(trace, plan))
    if passed:
        (out / "take.wav").rename(out / "performance.wav")
    write(out / "lesson.json", result)
    wavfile.write(out / "lesson.wav", SR, np.concatenate([m[0] for m in media]))
    return result, media


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--score", type=Path)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--limit", type=int, default=32)
    p.add_argument("--expression", type=float, default=1.0)
    args = p.parse_args()
    result, media = train(
        args.out,
        args.seed,
        args.limit,
        json.loads(args.score.read_text(encoding="utf8")) if args.score else None,
        args.expression,
    )
    (args.out / "MonoBow-Solo.html").write_text(
        page(replay(result, media), melody=True), encoding="utf8"
    )
    if not result["passed"]:
        raise SystemExit("Uncertified take. See lesson.json for the failed notes.")
