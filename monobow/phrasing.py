"""Search a phrase using only the score, the player's action history and PCM reports."""

from dataclasses import replace
from math import exp

import numpy as np

from .explore import clip, length
from .hand import HOMES, RANGES
from .listener import listen
from .melody import measure
from .ode import grade, vibrato
from .physics import Stroke
from .string import SR
from .violin import ArcGesture


def gesture(data):
    return ArcGesture(**(data | {"stroke": Stroke(**data["stroke"])}))


def boundary(before, after, low, high):
    """Find both pitches across one beat, using a centred 60 ms listener."""
    samples = (
        np.concatenate((before[-SR // 4 :], after[: SR // 4])).astype(float) / 32767
    )
    _, ear = listen(samples, eighth=True)
    t = np.rint(1000 * (ear[:, 0] - 0.25)).astype(int)
    f = np.maximum(1, ear[:, 1])

    def close(hz):
        return (abs(1200 * np.log2(f / hz)) <= 40) & (ear[:, 3] >= 0.85)

    left = t[(t <= 40) & close(low)]
    right = t[(t >= -40) & close(high)]
    out = int(left[-1]) if left.size else -250
    start = int(right[0]) if right.size else 250
    db = 10 * np.log10(1e-12 + np.mean(samples.reshape(50, -1) ** 2, axis=1))
    floor = float(db[15:35].min())
    good = low != high and -50 <= out <= start <= 50 and floor >= -40
    return dict(old_ms=out, new_ms=start, floor=floor, ok=bool(good))


def evaluate(notes, plan, clips, *, certify=False):
    """All detached edges retain the original timing check, including mixed notes."""
    joins = {}
    for i, g in enumerate(plan):
        if g.join:
            if not i:
                raise ValueError("missing first half of slur")
            joins[i] = boundary(clips[i - 1], clips[i], notes[i - 1].hz, notes[i].hz)
    reports = []
    for i, (n, w) in enumerate(zip(notes, clips, strict=True)):
        a, ear = measure(w.astype(float) / 32767, n)

        a["detached_timing"] = a["timing"]
        if i in joins or i + 1 in joins:
            # Use exactly the same sustain gate. Only the boundary detector
            # differs because a slur has no second amplitude onset.
            tone = listen(
                w.astype(float) / 32767, target=n.hz, eighth=n.duration == 0.5
            )[0]["passed"]
            if i in joins:
                a["join_in"] = joins[i]
                a["attack_ms"] = joins[i]["new_ms"]
            if i + 1 in joins:
                a["join_out"] = joins[i + 1]
                a["release_ms"] = joins[i + 1]["old_ms"]
            a["timing"] = max(abs(a["attack_ms"]), abs(a["release_ms"])) <= 50 and all(
                joins[j]["ok"] for j in (i, i + 1) if j in joins
            )
            a["passed"] = tone and a["timing"]
        a["tone_passed"] = a["passed"]
        rate, depth, fit = vibrato(ear, minimum=12)
        a.update(rate=rate, depth=depth, fit=fit)
        if certify:
            old, _ = grade(w, n)
            a["legacy_passed"] = old["passed"]
            if "vibrato" in old:
                a["vibrato"] = old["vibrato"]
                a["passed"] = a["passed"] and a["vibrato"]
        reports.append(a)
    return reports


def compatible(a, b):
    if a.angle != b.angle or not a.finger or not b.finger or a.shift != b.shift:
        return False
    # The two pitches must be distinguishable. Limit same-finger slides.
    d = abs(a.stop - b.stop)
    return 0.005 < d and (a.finger != b.finger or d <= 0.023)


def stroke_length(part):
    # Integrated displacement including the two ramps and speed crossfades.
    span = sum(g.stroke.speed * length(g) for g in part)
    for a, b in zip(part[:-1], part[1:], strict=True):
        span += a.stroke.speed * (a.cutoff + 0.053) + b.stroke.speed * (
            b.onset + b.stroke.attack / 2
        )
        span += (a.stroke.speed - b.stroke.speed) * 0.03
    return span


def bowing(plan, x, blocked=(), connect=True, priority=()):
    """Beam over stroke breaks and directions, constrained by real remaining hair."""
    paths = [[] for _ in range(len(plan) + 1)]
    paths[0] = [(0.0, x, [])]
    for i in range(len(plan)):
        paths[i].sort(key=lambda v: v[0])
        used = set()
        beam = []
        for item in paths[i]:
            bucket = round(item[1] * 160)
            if bucket not in used:
                beam.append(item)
                used.add(bucket)
        for j in range(i + 1, len(plan) + 1):
            if j > i + 1 and (
                not connect
                or j - 1 in blocked
                or not compatible(plan[j - 2], plan[j - 1])
            ):
                break
            span = stroke_length(plan[i:j])
            if span > 0.528:
                break
            for sign in (-1, 1):
                part = [
                    replace(
                        g,
                        direction=sign,
                        join=k > 0,
                        lead=0 if k else g.lead,
                        transfer=g.transfer if k else 0,
                    )
                    for k, g in enumerate(plan[i:j])
                ]
                reward = sum(
                    1 if a.finger != b.finger else 0.62
                    for a, b in zip(part[:-1], part[1:], strict=True)
                )
                # Reversing a successful bow can destabilise the stick-slip motion.
                changes = sum(
                    (10 if m in priority else 0.24) * (sign != plan[m].direction)
                    for m in range(i, j)
                )
                for cost, pos, path in beam[:48]:
                    z = pos + sign * span
                    if abs(z) < 0.265:
                        paths[j].append(
                            (cost - reward + changes + 0.08 * abs(z), z, path + part)
                        )
    if not paths[-1]:
        return None
    return min(paths[-1], key=lambda v: v[0] + abs(v[1]) * 0.14)[2]


def postures(b, palms):
    """Equivalent reaches. Reposition the palm early without changing the pitch."""
    if not b.finger:
        yield b
        return
    goal = b.stop + b.shift
    for shift in palms:
        for j, (lo, hi) in enumerate(RANGES):
            stop = goal - shift
            if lo + 0.002 <= stop <= hi - 0.002 and abs(stop - HOMES[j]) <= 0.017:
                yield replace(b, stop=stop, shift=shift, finger=j + 1)


def arrange(notes, base, pool, last):
    """Dynamic programming over measured alternatives, including future reaches."""
    palms = sorted({0.0, *(b.shift for b in base), *(0.005 * k for k in range(1, 12))})
    path = [(0.0, [last])]
    for n, g in zip(notes, base, strict=True):
        nxt = []
        options = pool[n.hz, n.duration]
        for b, a in options:
            for candidate in postures(b, palms):
                best = None
                sound = 0.25 * abs(a["level"] + 24.5) + 0.12 * (91 - a["score"])
                sound += 0.8 * (bool(g.depth) != bool(b.depth))
                for cost, seq in path:
                    p = seq[-1]
                    move = (
                        0
                        if p is None
                        else 70 * abs(candidate.shift - p.shift)
                        + 1.2 * (candidate.angle != p.angle)
                    )
                    if p and compatible(p, candidate):
                        move -= 1.2 if p.finger != candidate.finger else 0.45
                    v = cost + sound + move
                    if best is None or v < best[0]:
                        best = (v, seq + [candidate])
                nxt.append(best)
        path = sorted(nxt, key=lambda a: a[0])[:64]
    return path[0][1][1:]


def advance(plan, previous):
    out = []
    for g in plan:
        lead = (
            0
            if not out or previous is None or g.join
            else min(0.022, abs(g.shift - previous.shift) * 0.75)
        )
        out.append(replace(g, lead=lead))
        previous = g
    return out


def style(plan, reports, last):
    """Reward audible arcs of varying shape, even tone and economical gestures."""
    levels = np.array([a["level"] for a in reports])
    jumps = np.diff(levels)
    variation = np.ptp(levels)
    v = -1.3 * np.abs(jumps).mean() - 0.55 * np.abs(np.diff(jumps)).mean()
    v -= 0.65 * abs(variation - 4.0) + 0.30 * abs(levels.mean() + 24.5)
    # Prefer an audible crescendo or decrescendo to alternating loud/quiet notes.
    v += 0.7 * max(
        abs(levels[k] - levels[j])
        for j in range(len(levels))
        for k in range(j + 1, len(levels))
        if np.all(jumps[j:k] >= -0.15) or np.all(jumps[j:k] <= 0.15)
    )
    for b, a in zip(plan, reports, strict=True):
        v += (
            0.045 * (a["score"] - 85)
            - 0.3 * a["sigma"]
            - 0.008 * (abs(a["attack_ms"]) + abs(a["release_ms"]))
        )
        v -= 125 * (1 - a["stable"])
        v += (
            a["fit"]
            * exp(-(((a["depth"] - 9.5) / 4) ** 2) - ((a["rate"] - 5.35) / 1.1) ** 2)
            * max(0, a["hits"] * 0.02 * a["rate"] - 2)
        )
        if last:
            v -= 0.58 * (b.angle != last.angle) + 23 * abs(b.shift - last.shift)
            if b.join:
                v += 1.9 if b.finger != last.finger else 1.05
        last = b
    return float(v)


def reshape(plan, heard, rng):
    """Estimate the direction of the loudness gradient from the current recording.
    Sample an arch or a ramp. The listener decides whether to retain it.
    """
    mid = np.cumsum([g.duration for g in plan]) - 0.5 * np.array(
        [g.duration for g in plan]
    )
    t = (mid - mid[0]) / (mid[-1] - mid[0])
    crest = rng.uniform(-0.25, 1.25)
    shape = np.cos(np.pi * (t - crest))
    target = np.clip(np.mean([a["level"] for a in heard]), -25.5, -23.5)
    target = target + (shape - shape.mean()) * rng.uniform(2.0, 3.3)
    out = []
    for b, a, goal in zip(plan, heard, target, strict=True):
        change = clip(goal - a["level"], -2.0, 2.0)
        speed = clip(b.stroke.speed * 10 ** (change / 20), 0.125, 0.25)
        out.append(replace(b, stroke=replace(b.stroke, speed=speed)))
    return out
