"""Stage II. Learn from the microphone, then perform the score without edits."""

import argparse
import json
from dataclasses import asdict, dataclass, replace
from math import log2
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from .build import b64, page, spectrum
from .feedback import FPS, response
from .foley import foley
from .hand import FIELDS, RANGES, SUBSTEPS
from .listener import GATES, listen
from .physics import HZ, Bow, Fingering, Rig, Stroke, perform
from .string import SR
from .train import write

SCORE = Path(__file__).with_name("etude.json")
TWINKLE = SCORE.with_name("twinkle.json")
STEPS = {"A4": 0, "B4": 2, "C5": 3, "C#5": 4, "D5": 5, "E5": 7, "F#5": 9}
DIGITS = {"A4": 0, "B4": 1, "C5": 2, "C#5": 2, "D5": 3, "E5": 4, "F#5": 4}
# Transfer the open-string controller from evidence/frozen.json, trial 32.
OPEN = Stroke(
    0.10704218931858972,
    0.208,
    0.05579259245799223,
    0.10407767793316311,
    0.8810635972912011,
)
ONSET, RELEASE = 0.17, 0.05
TOLERANCE = 0.05


@dataclass(frozen=True)
class Note:
    name: str
    beats: int
    bar: int
    beat: int
    duration: float

    @property
    def hz(self):
        return 440 * 2 ** (STEPS[self.name] / 12)


def read_score(score):
    """Restrict the study to measured durations, one string and 4/4."""
    if not isinstance(score.get("title"), str) or not score["title"].strip():
        raise ValueError("missing title")
    bpm = score.get("bpm")
    if bpm not in (48, 60) or not 1 <= len(score["bars"]) <= 16:
        raise ValueError("use 1–16 bars at 48 or 60 BPM")
    notes = []
    for bar, events in enumerate(score["bars"], 1):
        beat = 0
        for name, beats in events:
            if name not in STEPS or type(beats) is not int or beats not in (1, 2):
                raise ValueError(
                    "expected A4 B4 C5 C#5 D5 E5 F#5 and quarter or half notes"
                )
            notes.append(Note(name, beats, bar, beat, beats * 60 / bpm))
            beat += beats
        if beat != 4:
            raise ValueError(f"bar {bar} must contain four beats")
    return notes


def measure(wave, note):
    if len(wave) != round(note.duration * SR):
        raise ValueError("incomplete beat")
    report, ear = listen(wave, SR, note.hz, eighth=note.duration == 0.5)
    # Measure the attack and release from the central audible region. The
    # preceding string can still be ringing at the beginning of a beat.
    db = 10 * np.log10(1e-12 + (wave.reshape(-1, SR // 100) ** 2).mean(axis=1))
    quiet = np.where(db < max(-42, report["level"] - 8))[0]
    mid = len(db) // 2
    start = int(quiet[quiet < mid].max(initial=-1) + 1) / 100
    end = int(quiet[quiet >= mid].min(initial=len(db))) / 100
    delta = round(1000 * (start - ONSET))
    tail = round(1000 * (end - note.duration + RELEASE))
    cents = 1200 * log2(report["pitch"] / note.hz) if report["pitch"] else None
    timed = max(abs(delta), abs(tail)) <= TOLERANCE * 1000
    report.update(
        cents=cents,
        attack_ms=delta,
        release_ms=tail,
        timing=timed,
        passed=report["passed"] and timed,
    )
    return report, ear


def diagnosis(a):
    if a["passed"]:
        return "通过"
    if a["pitch"] is None:
        return "未检出基频"
    if abs(a["cents"]) > GATES["pitch_p95_max"]:
        return "偏高" if a["cents"] > 0 else "偏低"
    if a["level"] < -29:
        return "琴声偏弱"
    if a["level"] > GATES["level_max"]:
        return "琴声过强"
    if not a["timing"]:
        return "起收弓偏拍"
    if a["sigma"] > GATES["level_std_max"]:
        return "音量不稳"
    if a["fundamental"] < GATES["fundamental_min"]:
        return "基频不足"
    return "音色失稳"


class Tutor:
    """One memory per pitch plus corrections local to a score position."""

    def __init__(self, seed):
        self.rng = np.random.default_rng(seed)
        self.memory = {}
        self.history = {}

    def propose(self, i, note):
        # A coarse linear finger-spacing estimate. No string length, tension,
        # measured contact or ground truth pitch enters the learner.
        direction = (-1) ** i
        if note.name in self.memory:
            b = self.memory[note.name]
            return replace(
                b, duration=note.duration, direction=direction
            ), "迁移已学指位"
        stop = STEPS[note.name] * 0.015
        return Bow(
            OPEN, note.duration, stop, direction
        ), "沿用空弦运弓" if not stop else "按指距估计落点"

    def hear(self, i, note, bow, report):
        if report["passed"]:
            self.memory[note.name] = bow
            return None
        history = self.history.setdefault(i, [])
        history.append((bow, report))
        err = report["cents"]
        if note.name != "A4" and err is not None and 6 < abs(err) < 280:
            # Local inverse slope from the last two trustworthy hearings.
            slope = 0.00015
            for old, r in reversed(history[:-1]):
                e = r["cents"]
                if e is not None and abs(e - err) > 3:
                    step = (old.stop - bow.stop) / (e - err)
                    if 0.00008 < step < 0.00022:
                        slope = step
                        break
            bounds = (
                RANGES[bow.finger - 1] if isinstance(bow, Fingering) else (0.001, 0.12)
            )
            stop = float(np.clip(bow.stop - slope * err, *bounds))
            if abs(stop - bow.stop) > 1e-5:
                return replace(
                    bow, stop=stop
                ), "偏低，向琴桥移指" if err < 0 else "偏高，向弦枕移指"
        # Preserve the best local action. Shrink the neighbourhood as more
        # observations arrive. The metronome and listener gates never change.
        parent, best = max(history, key=lambda pair: pair[1]["score"])
        s = parent.stroke
        scale = 1 / np.sqrt(1 + len(history) / 6)
        if best["level"] < -29 and s.distance > 0.038:
            dist, pressure = -0.006, 0.005
            rule = "增强基频，靠近琴桥"
        elif not best["timing"] and best["attack_ms"] > 0:
            return replace(
                parent, stroke=replace(s, attack=max(0.04, s.attack * 0.75))
            ), "缩短起弓"
        else:
            dist, pressure = self.rng.normal(0, [0.006, 0.021])
            if best["fundamental"] < 0.38 or best["sigma"] > 1.2:
                pressure -= 0.014
            rule = "从最佳试弓微调"
        proposal = replace(
            s,
            distance=float(np.clip(s.distance + dist * scale, 0.033, 0.074)),
            load=float(np.clip(s.load + pressure * scale, 0.046, 0.195)),
        )
        return replace(parent, stroke=proposal), rule


class BimanualTutor(Tutor):
    """Only a note, the last actions and microphone features enter this policy."""

    def propose(self, i, note):
        b, rule = super().propose(i, note)
        if isinstance(b, Fingering):
            return b, "迁移双手动作"
        finger = DIGITS[note.name]
        for old in reversed(self.memory.values()):
            if finger and old.finger == finger:
                return replace(
                    old, stop=b.stop, duration=b.duration, direction=b.direction
                ), "同指换位，沿用指力"
        return Fingering(
            b.stroke, b.duration, b.stop, b.direction, finger, 0.45 if finger else 0.0
        ), rule

    def hear(self, i, note, bow, report):
        if not report["passed"] and bow.finger:
            # A faint open string or its harmonic under a stopped note
            # suggests that a pitch-based shift would be unreliable.
            heard = report["pitch"]
            unseated = (
                heard is None
                or abs(heard - 440) < 8
                or (report["level"] < -32 and abs(report["cents"]) > 160)
            )
            if unseated and bow.force < 3.65 and not self.history.get(i):
                return replace(
                    bow, force=min(4.2, bow.force + 0.85)
                ), "余音近空弦或偏弱，加指力"
            # When pitch is credible but the fundamental is weak, change
            # the bow's contact point before spending more finger force.
            if (
                heard
                and abs(report["cents"]) <= 6
                and (
                    report["fundamental"] < GATES["fundamental_min"]
                    or report["level"] < GATES["level_min"]
                )
                and bow.stroke.distance > 0.039
            ):
                self.history.setdefault(i, []).append((bow, report))
                stroke = replace(
                    bow.stroke,
                    distance=bow.stroke.distance - 0.006,
                    load=min(0.195, bow.stroke.load + 0.005),
                )
                return replace(bow, stroke=stroke), "保持指位，靠近琴桥"
        return super().hear(i, note, bow, report)


def contact_report(tr):
    body = tr[300:-200, 10:]
    return dict(
        **{
            k: float(np.median(v))
            for k, v in zip(FIELDS[:7], body[:, :7].T, strict=True)
        },
        max_overlap=float(tr[:, 17].max()),
        peak_force=float(tr[:, 11].max()),
        max_compression=float(tr[:, 26:30].max()),
    )


def pcm(wave):
    return np.rint(np.clip(wave, -1, 1) * 32767).astype("<i2")


def audit_audio(path, notes):
    """Independently regrade the complete exported PCM with exact score boundaries."""
    sr, samples = wavfile.read(path)
    if (
        sr != SR
        or samples.dtype != np.int16
        or samples.ndim != 1
        or len(samples) != sum(round(n.duration * SR) for n in notes)
    ):
        raise ValueError("unexpected recording format or duration")
    pos = 0
    reports = []
    for note in notes:
        end = pos + round(note.duration * SR)
        report, _ = measure(samples[pos:end].astype(float) / 32767, note)
        reports.append(report)
        pos = end
    return reports


def train(score, out, seed=17, limit=16, rig=None, *, physical=True):
    if rig is None:
        rig = Rig()
    notes = read_score(score)
    if not physical and any(n.name == "F#5" for n in notes):
        raise ValueError("use physical fingers for high positions")
    # Choose one origin for all takes. Never re-centre between notes.
    travel = np.cumsum(
        [0.0]
        + [
            (-1) ** i * OPEN.speed * (note.duration - 0.2375 - OPEN.attack / 2)
            for i, note in enumerate(notes)
        ]
    )
    lo, hi = -0.578 - travel.min(), -0.082 - travel.max()
    if lo > hi:
        raise ValueError("score exceeds usable hair with alternating bows")
    start = float(np.clip(-0.45, lo, hi))
    if limit < 1:
        raise ValueError("positive attempt budget required")
    out.mkdir(parents=True, exist_ok=False)
    tutor = BimanualTutor(seed) if physical else Tutor(seed)
    plan = []
    rows = []
    media = []
    head = 0
    mastered = False

    def record(i, bow, rule, run, wave, tr, finish=False):
        nonlocal head
        note = notes[i]
        audio, ear = measure(pcm(wave).astype(float) / 32767, note)
        event = response(audio, note.duration)
        frames = event["verdict"]
        if not audio["passed"] or finish:
            frames = event["ready"] + 3
        clip = np.zeros(frames * (SR // FPS))
        clip[: len(wave)] = wave
        if not audio["passed"]:
            foley(clip, event, SR, np.random.default_rng([seed, len(rows)]), FPS)
        rows.append(
            dict(
                index=i,
                run=run,
                rule=rule,
                **({"hand": contact_report(tr)} if physical else {}),
                bow=asdict(bow),
                audio=audio,
                reason=diagnosis(audio),
                start=head,
                frames=frames,
                event=event,
            )
        )
        media.append((pcm(clip), tr[::10].copy(), ear))
        head += frames
        print(
            f"{len(rows):02} {'练习' if not run else '连奏' + str(run)} {i + 1:02} {note.name} {rule} → {diagnosis(audio)} {audio['hits']}/{audio['frames']}",
            flush=True,
        )
        return tutor.hear(i, note, bow, audio)

    for i, note in enumerate(notes):
        bow, rule = tutor.propose(i, note)
        for _ in range(limit):
            x = (
                -0.329
                - bow.direction
                * bow.stroke.speed
                * (bow.duration - 0.27 - bow.stroke.attack * 0.5)
                / 2
            )
            wave, tr = perform([bow], rig, start=x)
            retry = record(i, bow, rule, 0, wave, tr)
            if not retry:
                plan.append(bow)
                break
            bow, rule = retry
        else:
            break

    # Replay every frozen plan from a fresh state. The first rejected note
    # stops that take. Only its feedback can change the next plan.
    if len(plan) == len(notes):
        corrections = {}
        for run in range(1, limit + 1):
            wave, tr = perform(plan, rig, start=start)
            pos = 0
            for i, bow in enumerate(plan):
                end = pos + round(bow.duration * HZ)
                retry = record(
                    i,
                    bow,
                    corrections.get(i, "全曲复验" if run > 1 else "整曲连奏"),
                    run,
                    wave[pos * (SR // HZ) : end * (SR // HZ)],
                    tr[pos:end],
                    i == len(plan) - 1,
                )
                pos = end
                if retry:
                    plan[i], corrections[i] = retry
                    break
            else:
                wavfile.write(out / "performance.wav", SR, pcm(wave))
                audit = audit_audio(out / "performance.wav", notes)
                if audit != [row["audio"] for row in rows[-len(notes) :]] or not all(
                    a["passed"] for a in audit
                ):
                    raise RuntimeError("exported score did not pass the audio audit")
                mastered = True
                np.savez_compressed(out / "performance.npz", trace=tr, waveform=wave)
                break

    result = dict(
        score=score,
        physical=physical,
        **({"hand_fields": FIELDS, "physics_hz": HZ * SUBSTEPS} if physical else {}),
        notes=[dict(**asdict(n), hz=n.hz) for n in notes],
        origin=start,
        seed=seed,
        limit=limit,
        gate=GATES,
        rig=asdict(rig),
        passed=mastered,
        frames=head,
        rows=rows,
    )
    write(out / "lesson.json", result)
    wavfile.write(out / "lesson.wav", SR, np.concatenate([m[0] for m in media]))
    return result, media


def pack_pose(samples):
    """Store the same eight decimal places as the JSON poses, one take at a time."""
    if samples.ndim != 2 or not np.isfinite(samples).all():
        raise ValueError("Invalid pose samples")
    values = np.rint(samples * 1e8)
    # Force and tension can exceed the fixed-point range. Preserve those
    # columns separately rather than clipping or reducing precision.
    wide = np.flatnonzero(np.max(abs(values), axis=0) > np.iinfo(np.int32).max)
    extra = {str(j): values[:, j].tolist() for j in wide}
    values[:, wide] = 0
    return dict(i32=b64(values.astype("<i4")), extra=extra)


def replay(result, media, *, packed=False):
    """Pack measured trajectories, blind listening tracks and one continuous audio clock."""
    takes = []
    for row, (clip, tr, ear) in zip(result["rows"], media, strict=True):
        n = round(row["bow"]["duration"] * SR)
        takes.append(
            dict(
                **row,
                ear=ear.round(6).tolist(),
                motion=tr[:, [3, 4, 5, 6, 8]].round(7).tolist(),
                **(
                    {"height": tr[:, 1].round(8).tolist()}
                    if result.get("hand_geometry", {}).get("arms")
                    else {}
                ),
                **(
                    {
                        "left": pack_pose(tr[:, 10:])
                        if packed
                        else tr[:, 10:].round(8).tolist()
                    }
                    if result["physical"]
                    else {}
                ),
                spec=spectrum(clip[:n]),
            )
        )
    return dict(
        **{k: v for k, v in result.items() if k != "rows"},
        rows=takes,
        sr=SR,
        fps=FPS,
        pcm=b64(np.concatenate([m[0] for m in media])),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--score", type=Path)
    p.add_argument(
        "--ideal",
        action="store_true",
        help="Reproduce the earlier rigid-stop control experiment",
    )
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--limit", type=int, default=16)
    args = p.parse_args()
    data, media = train(
        json.loads(
            (args.score or (SCORE if args.ideal else TWINKLE)).read_text(
                encoding="utf8"
            )
        ),
        args.out,
        args.seed,
        args.limit,
        physical=not args.ideal,
    )
    (args.out / "MonoBow-Melody.html").write_text(
        page(replay(data, media), melody=True), encoding="utf8"
    )
    if not data["passed"]:
        raise SystemExit("Budget exhausted. No performance certified.")
