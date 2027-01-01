"""Stage III. Learn a fingering and bow programme from the microphone."""

import argparse
from dataclasses import asdict, dataclass, replace
from math import log2
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from .build import page
from .feedback import FPS, response
from .foley import foley
from .hand import FIELDS, RANGES, SUBSTEPS
from .listener import GATES
from .melody import OPEN, diagnosis, measure, pcm, replay
from .physics import HZ
from .string import SR
from .train import write
from .violin import EXTRA, STRINGS, Gesture, Violin

# Beethoven, Symphony 9, IV, Freude theme. Breitkopf & Härtel, 1864, plate B.9.
# Solo study: unfold the repeat, take the last eight bars an octave higher.
A = ["F#4 F#4 G4 A4", "A4 G4 F#4 E4", "D4 D4 E4 F#4"]
RETURN = [*A, "E4:1.5 D4:0.5 D4:2"]
B = [
    "E4 E4 F#4 D4",
    "E4 F#4:0.5 G4:0.5 F#4 D4",
    "E4 F#4:0.5 G4:0.5 F#4 E4",
    "D4 E4 A3:2",
    *RETURN,
]
STEPS = {"D": -7, "E": -5, "F#": -3, "G": -2, "A": 0}
OPEN_STEPS = (-14, -7, 0, 7)


@dataclass(frozen=True)
class Tone:
    name: str
    beats: float
    bar: int
    beat: float

    @property
    def duration(self):
        return self.beats

    @property
    def steps(self):
        return STEPS[self.name[:-1]] + 12 * (int(self.name[-1]) - 4)

    @property
    def hz(self):
        return 440.0 * 2 ** (self.steps / 12)


def score():
    notes = []
    bars = []
    for i, line in enumerate([*A, "F#4:1.5 E4:0.5 E4:2", *RETURN, *B, *B], 1):
        bar = []
        beat = 0.0
        for token in line.split():
            name, _, beats = token.partition(":")
            if i > 16:
                name = name[:-1] + str(int(name[-1]) + 1)
            duration = float(beats or 1)
            notes.append(Tone(name, duration, i, beat))
            bar.append([name, duration])
            beat += duration
        if beat != 4:
            raise ValueError("incomplete bar")
        bars.append(bar)
    return dict(
        title="欢乐颂",
        key="D",
        bpm=60,
        source="Beethoven, Symphony No. 9, IV. Breitkopf & Härtel, Leipzig, 1864, B.9",
        bars=bars,
    ), notes


def vibrato(ear, *, minimum=40):
    """Estimate speed, excursion and regularity from heard pitch only."""
    t, hz = ear[:, :2].T
    ok = (t >= 0.3) & (t <= t[-1] - 0.17) & (hz > 0)
    if ok.sum() < minimum:
        return 0.0, 0.0, 0.0
    cents = 1200 * np.log2(hz[ok] / np.median(hz[ok]))
    rates = np.arange(2.0, 8.01, 0.05)
    phase = 2 * np.pi * rates[:, None] * t[ok]
    basis = np.stack([np.ones_like(phase), np.cos(phase), np.sin(phase)], axis=2)
    coeff = np.linalg.pinv(basis) @ cents
    loss = np.mean((np.einsum("ijk,ik->ij", basis, coeff) - cents) ** 2, axis=1)
    i = int(loss.argmin())
    return (
        round(float(rates[i]), 2),
        float(np.linalg.norm(coeff[i, 1:])),
        float(max(0, 1 - loss[i] / (cents.var() + 1e-10))),
    )


def vibrato_passed(speed, depth, fit):
    return 4.5 <= speed <= 6 and 7 <= depth <= 13 and fit >= 0.8


def grade(samples, note):
    a, ear = measure(samples.astype(float) / 32767, note)
    a["tone_passed"] = a["passed"]
    if note.beats == 2:
        speed, depth, fit = vibrato(ear)
        a.update(
            rate=speed,
            depth=depth,
            fit=fit,
            vibrato=vibrato_passed(speed, depth, fit),
        )
        a["passed"] = a["passed"] and a["vibrato"]
    return a, ear


def audit(path, notes):
    sr, w = wavfile.read(path)
    if (
        sr != SR
        or w.dtype != np.int16
        or w.shape != (sum(round(n.duration * SR) for n in notes),)
    ):
        raise ValueError("invalid performance")
    pos = 0
    reports = []
    for n in notes:
        end = pos + round(n.duration * SR)
        reports.append(grade(w[pos:end], n)[0])
        pos = end
    return reports


def fingering(n):
    # Favour the lowest hand position. Leave open strings available for
    # short notes. A sustained note needs a moving fingertip.
    for lane in reversed(range(4)):
        step = n.steps - OPEN_STEPS[lane]
        if step == 0 and n.beats < 2:
            return lane, 0, 0
        if step in (2, 3, 4, 5, 7):
            return lane, step, {2: 1, 3: 2, 4: 2, 5: 3, 7: 2}[step]
    raise ValueError("unreachable note")


class Coach:
    """Only score, actions and reports from the exported microphone channel."""

    def __init__(self, seed=17):
        self.rng = np.random.default_rng(seed)
        self.actions = {}
        self.angles = {}
        self.osc = None
        self.trials = []
        # Integrate commanded stroke lengths for the next direction choice.
        self.travel = 0.0

    def propose(self, n):
        """A coarse reach prior. Inner strings start close to the crossover.
        No learner input identifies the string that the hair actually hits.
        """
        self.trials = []
        lane, step, finger = fingering(n)
        key = (lane, step, n.beats == 2)
        direction = 1 if self.travel <= 0 else -1
        if key in self.actions:
            return replace(
                self.actions[key], duration=n.duration, direction=direction
            ), "迁移已学动作"
        angle = self.angles.get(lane, (-0.18, 0.035, -0.035, 0.18)[lane])
        shift = 0.044 if step == 7 else 0.0
        stop = 0.059 if shift else 0.016 * step
        vel = 0.155 if n.beats == 2 else OPEN.speed
        s = replace(OPEN, speed=vel)
        depth, rate = (self.osc or (0.00042, 3.35)) if n.beats == 2 else (0.0, 0.0)
        return Gesture(
            s,
            n.duration,
            stop,
            direction,
            finger,
            2.6 if finger else 0.0,
            angle,
            (lane - 1.5) * 0.01,
            shift,
            depth,
            rate,
        ), "估计换把距离" if shift else "试探弓角与指距"

    def hear(self, n, b, a):
        lane, step, _ = fingering(n)
        if a["passed"]:
            self.actions[lane, step, n.beats == 2] = b
            self.angles[lane] = b.angle
            if b.depth:
                self.osc = b.depth, b.rate
            self.travel += (
                b.direction
                * b.stroke.speed
                * (n.duration - 0.204 - b.stroke.attack / 2)
            )
            return None
        self.trials.append((b, a))
        heard = a["pitch"]
        err = a["cents"]
        # Detect an open neighbour by sound, including the unison case
        # (flat pitch trace even with a moving finger).
        if lane not in self.angles and heard:
            nearest = min(
                range(4),
                key=lambda i: abs(1200 * log2(heard / 440) - 100 * OPEN_STEPS[i]),
            )
            if (
                nearest != lane
                and abs(1200 * log2(heard / 440) - 100 * OPEN_STEPS[nearest]) < 30
                and (abs(err) > 40 or a.get("depth", 10) < 1)
            ):
                delta = 0.16 * np.sign(lane - nearest)
                if abs(b.angle + delta) < 0.46:
                    return replace(
                        b, angle=float(b.angle + delta)
                    ), "听到邻弦，修正倾角"
        if b.finger and err is not None and 4 < abs(err) < 185:
            scale = 0.00015
            for old, r in reversed(self.trials[:-1]):
                e = r["cents"]
                if e is not None and abs(e - err) > 3:
                    slope = (old.stop + old.shift - b.stop - b.shift) / (e - err)
                    if 0.00008 < slope < 0.00022:
                        scale = slope
                        break
            if b.shift:
                value = float(np.clip(b.shift - err * scale, 0.025, 0.058))
                if abs(value - b.shift) > 0.00001:
                    return replace(b, shift=value), "根据音偏整体移把"
            else:
                lo, hi = RANGES[b.finger - 1]
                value = float(np.clip(b.stop - err * scale, lo + b.depth, hi - b.depth))
                if abs(value - b.stop) > 0.00001:
                    return replace(b, stop=value), "根据音偏移动指尖"
        if (
            b.depth
            and err is not None
            and abs(err) < 8
            and not a["vibrato"]
            and a["fit"] > 0.4
        ):
            k = np.clip(9.5 / max(a["depth"], 0.1), 0.55, 4.0)
            depth = float(
                np.clip(
                    b.depth * k,
                    0.0003,
                    min(
                        0.0026,
                        b.stop - RANGES[b.finger - 1][0],
                        RANGES[b.finger - 1][1] - b.stop,
                    ),
                )
            )
            rate = float(np.clip(b.rate + 5.25 - a["rate"], 2.0, 7.0))
            if abs(depth - b.depth) > 1e-5 or abs(rate - b.rate) > 0.04:
                return replace(b, depth=depth, rate=rate), "按听到的波动调揉弦"
        # Keep the corrected position. Explore bow contact/velocity/load,
        # exploiting the best audible stroke every other trial.
        nearby = [
            (g, r)
            for g, r in self.trials
            if g.angle == b.angle
            and abs(g.stop - b.stop) + abs(g.shift - b.shift) < 0.0001
            and g.depth == b.depth
        ]
        best, r = max(nearby, key=lambda entry: entry[1]["score"])
        s = best.stroke
        if len(nearby) == 1:
            distance = s.distance + (0.014 if n.steps < 0 else -0.018)
            pressure = s.load + 0.036
            speed = 0.16 if n.steps < 0 else 0.202
        elif len(nearby) % 2 == 0:
            distance = self.rng.uniform(
                *((0.046, 0.084) if n.steps < 0 else (0.025, 0.06))
            )
            pressure = self.rng.uniform(0.08, 0.245)
            speed = self.rng.uniform(0.14, 0.225)
        else:
            distance, pressure, speed = self.rng.normal(
                [s.distance, s.load, s.speed], [0.007, 0.036, 0.022]
            )
            if r["level"] < -30:
                pressure += 0.024
        vmax = min(
            0.235, (0.268 + abs(self.travel)) / (n.duration - 0.204 - s.attack / 2)
        )
        s = replace(
            s,
            distance=float(np.clip(distance, 0.025, 0.084)),
            load=float(np.clip(pressure, 0.068, 0.27)),
            speed=float(np.clip(speed, 0.125, vmax)),
        )
        return replace(b, stroke=s), "按音量和基频调整运弓"


def contact(tr):
    body = tr[220:-120] if len(tr) == 500 else tr[300:-200]
    avg = np.median(body, axis=0)
    return dict(
        **dict(zip(FIELDS[:7], avg[10:17].tolist(), strict=True)),
        max_overlap=float(tr[:, 17].max()),
        bow_overlap=float(tr[:, 41].max()),
        max_compression=float(tr[:, 26:30].max()),
        peak_force=float(tr[:, 11].max()),
        loads=avg[36:40].tolist(),
        shift=float(avg[35]),
        tilt=float(avg[34]),
        wire=STRINGS[int(np.argmax(avg[36:40]))] if avg[4] > 0.001 else None,
    )


class IncompleteCoverage(ValueError):
    """A mechanically sound take did not exercise all required strings."""


def verify_contacts(trace, plan, *, all_strings=True):
    """Independent physical audit after learning, never a policy observation."""
    offset = 0
    used = set()
    for b in plan:
        n = round(b.duration * HZ)
        tr = trace[offset : offset + n]
        offset += n
        loaded = tr[tr[:, 4] > 0.001]
        lane = round(b.lateral * 100 + 1.5)
        if (
            len(tr) != n
            or not len(loaded)
            or np.any(loaded[:, 36 + lane] <= 0.001)
            or np.any(np.count_nonzero(loaded[:, 36:40] > 0.001, axis=1) != 1)
            or np.any(loaded[:, 42] != (lane if b.finger else -1))
        ):
            raise ValueError(f"Unexpected bow or finger contact at step {offset}")
        used.add(lane)
    if len(trace) != offset:
        raise ValueError("Unexpected length of contact trace")
    if all_strings and len(used) != 4:
        raise IncompleteCoverage("Incomplete four-string performance")


def recorder(notes, seed, evaluate):
    rows = []
    media = []
    head = 0

    def record(i, b, run, rule, w, tr):
        nonlocal head
        n = notes[i]
        a, ear = evaluate(pcm(w), n) if run == 0 else grade(pcm(w), n)
        event = response(a, n.duration)
        frames = (
            event["verdict"]
            if a["passed"] and not (run and i == len(notes) - 1)
            else event["ready"] + 3
        )
        clip = np.zeros(frames * (SR // FPS))
        clip[: len(w)] = w
        if not a["passed"]:
            foley(clip, event, SR, np.random.default_rng([seed, len(rows)]), FPS)
        reason = "揉弦未达标" if a["tone_passed"] and not a["passed"] else diagnosis(a)
        hand = contact(tr)
        rows.append(
            dict(
                index=i,
                run=run,
                rule=rule,
                hand=hand,
                bow=asdict(b),
                audio=a,
                reason=reason,
                start=head,
                frames=frames,
                event=event,
            )
        )
        head += frames
        media.append((pcm(clip), tr[::10].copy(), ear))
        print(
            len(rows),
            run,
            i + 1,
            n.name,
            hand["wire"],
            rule,
            reason,
            f"{a['hits']}/{a['frames']} 窗",
            f"{a['pitch']:.2f} Hz" if a["pitch"] else "无基频",
            f"揉弦 {a['rate']:.2f} Hz / {a['depth']:.1f} ¢"
            if a.get("fit", 0) >= 0.8
            else "",
            flush=True,
        )
        return a

    return rows, media, record


def train(out, seed=17, limit=32):
    if limit < 1:
        raise ValueError("invalid trial budget")
    out.mkdir(parents=True, exist_ok=False)
    sheet, notes = score()
    coach = Coach(seed)
    rig = Violin()
    plan = []
    rows, media, record = recorder(notes, seed, grade)

    for i, n in enumerate(notes):
        b, rule = coach.propose(n)
        for _ in range(limit):
            candidate = rig.fork()
            w, tr = candidate.play(b)
            a = record(i, b, 0, rule, w, tr)
            retry = coach.hear(n, b, a)
            if retry is None:
                plan.append(b)
                rig = candidate
                break
            b, rule = retry
        else:
            break
    passed = False
    if len(plan) == len(notes):
        # No restores or policy changes allowed in the final take.
        fresh = Violin()
        waves = []
        traces = []
        for i, b in enumerate(plan):
            w, tr = fresh.play(b)
            waves.append(w)
            traces.append(tr)
            a = record(i, b, 1, "整曲连奏", w, tr)
            if not a["passed"]:
                raise RuntimeError("frozen take diverged")
        wave = np.concatenate(waves)
        trace = np.vstack(traces)
        verify_contacts(trace, plan)
        if abs(fresh.d.time - len(wave) / SR) > 0.00001 or abs(wave).max() >= 1:
            raise RuntimeError("invalid recording")
        wavfile.write(out / "performance.wav", SR, pcm(wave))
        if audit(out / "performance.wav", notes) != [
            r["audio"] for r in rows[-len(plan) :]
        ]:
            raise RuntimeError("PCM audit failed")
        np.savez_compressed(out / "performance.npz", trace=trace, waveform=wave)
        passed = True
    data = dict(
        score=sheet,
        notes=[dict(**asdict(n), duration=n.duration, hz=n.hz) for n in notes],
        violin=True,
        physical=True,
        hand_fields=FIELDS + EXTRA,
        physics_hz=HZ * SUBSTEPS,
        seed=seed,
        limit=limit,
        gate=GATES,
        rig=dict(height=0.0),
        passed=passed,
        frames=sum(row["frames"] for row in rows),
        rows=rows,
    )
    write(out / "lesson.json", data)
    wavfile.write(out / "lesson.wav", SR, np.concatenate([m[0] for m in media]))
    return data, media


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--limit", type=int, default=32)
    args = p.parse_args()
    data, media = train(args.out, args.seed, args.limit)
    (args.out / "MonoBow-Ode.html").write_text(
        page(replay(data, media), melody=True), encoding="utf8"
    )
    if not data["passed"]:
        raise SystemExit("Budget exhausted. No performance certified.")
