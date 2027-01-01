"""Retime the approach to a string without moving any subsequent bow endpoint."""

from dataclasses import replace
from math import exp, isfinite

import numpy as np

from .landing import integral
from .listener import GATES
from .phrase import context, distances, safe, shape, state
from .reserve import Secured, supported
from .stand import assess

# Candidate contact distance (mm), load (mN), onset (ms), attack (ms).
# Each bank describes a physical gesture, never a score index or a world.
LOW = (
    (40, 82, 120, 80),
    (36, 135, 118, 95),
    (38, 78, 126, 95),
    (38, 50, 126, 95),
    (46, 110, 118, 95),
    (48, 127, 120, 80),
    (44, 125, 120, 78),
    (39, 110, 126, 95),
)
LOW_SLOW = (
    (48, 127, 120, 80),
    (55, 192, 146, 48),
    (56, 130, 141, 66),
    (48, 85, 150, 40),
    (56, 160, 150, 38),
    (50, 150, 118, 95),
    (54, 90, 126, 95),
    (45, 145, 124, 80),
)
OPEN = (
    (62, 140, 146, 48),
    (57, 136, 126, 95),
    (65, 85, 141, 66),
    (68, 145, 118, 95),
    (62, 130, 130, 80),
    (60, 118, 146, 48),
    (66, 155, 146, 48),
    (60, 98, 126, 95),
)
FIRST = (
    (60, 160, 146, 48),
    (52, 149, 118, 95),
    (55, 96, 141, 66),
    (64, 120, 126, 95),
    (60, 120, 141, 66),
    (55, 130, 122, 95),
    (57, 155, 146, 48),
    (60, 160, 149, 80),
)
SECOND = (
    (46, 130, 150, 40),
    (47, 85, 141, 66),
    (56, 95, 146, 48),
    (44, 120, 118, 95),
    (53, 130, 150, 40),
    (50, 100, 143, 55),
    (58, 85, 141, 66),
    (48, 112, 146, 48),
)
FOURTH = (
    (48, 148, 118, 95),
    (50, 116, 120, 80),
    (57, 98, 126, 95),
    (44, 105, 150, 40),
    (54, 116, 120, 80),
    (48, 130, 118, 95),
    (50, 140, 122, 95),
    (48, 98, 126, 95),
)
SHIFTED = (
    (37, 140, 118, 95),
    (42, 120, 146, 48),
    (36, 82, 150, 40),
    (34, 100, 126, 95),
    (39, 87, 120, 80),
    (45, 120, 141, 66),
    (34, 122, 130, 75),
    (42, 136, 118, 95),
)
HIGH = (
    (32, 183, 118, 95),
    (34, 155, 120, 80),
    (32, 136, 126, 95),
    (28, 150, 150, 40),
    (47, 138, 126, 95),
    (44, 178, 140, 55),
    (45, 165, 115, 95),
    (49, 135, 150, 38),
)
TOP = (
    (30, 180, 141, 66),
    (28, 187, 150, 40),
    (28, 151, 126, 95),
    (26, 168, 126, 95),
    (28, 160, 136, 65),
    (28, 192, 144, 55),
    (28, 160, 142, 70),
    (30, 160, 145, 60),
)
TOP_OPEN = (
    (39, 130, 146, 48),
    (39, 183, 118, 95),
    (44, 112, 141, 66),
    (42, 136, 126, 95),
    (49, 128, 126, 95),
    (45, 122, 130, 85),
    (44, 155, 146, 48),
    (42, 108, 118, 85),
)


def recipes(b):
    if b.angle == -0.36:
        group = LOW if b.stroke.speed > 0.165 else LOW_SLOW
    elif b.angle == -0.12:
        group = {
            0: OPEN,
            1: FIRST,
            2: SECOND,
            4: SHIFTED if b.shift > 0.02 else FOURTH,
        }.get(b.finger, ())
    elif b.angle == 0.12:
        group = HIGH
    elif b.angle == 0.36:
        group = TOP if b.finger else TOP_OPEN
    else:
        return ()
    # Also try an earlier grip on a loaded crossing.
    return [(*option, 0) for option in group] + [(*option, 1) for option in group[:2]]


def launch(b, spec):
    if len(spec) != 5 or any(type(x) is not int for x in spec):
        raise ValueError("Invalid approach parameters")
    distance, pressure, start, rise, brace = spec
    if not (
        25 <= distance <= 85
        and 50 <= pressure <= 235
        and 55 <= start <= 150
        and 35 <= rise <= 170
        and brace in (0, 1)
    ):
        raise ValueError("Out of range approach")
    onset, attack = start / 1000, rise / 1000
    s = b.stroke
    span = 1000 * b.duration + 1 - integral(b.cutoff, 0.106)
    speed = (
        s.speed
        * (span - integral(b.onset, s.attack))
        / (span - integral(onset, attack))
    )
    if not 0.08 <= speed <= 0.27:
        return b
    change = replace(
        s,
        distance=distance / 1000,
        load=pressure / 1000,
        attack=attack,
        speed=speed,
        accent=1.0,
    )
    return replace(supported(b, 6) if brace else b, onset=onset, stroke=change)


def clear(scan, swivel, previous, b, following, x):
    """Check the actual approach line, the proposed sweep and the outgoing turn."""
    if (
        previous is None
        or not isfinite(x)
        or abs(x) > 0.1790001
        or not abs(swivel) <= 0.24
    ):
        return False
    target = np.asarray(scan["target"], dtype=float)
    if (
        target.shape != (3,)
        or not np.isfinite(target).all()
        or not isfinite(scan["yaw"])
    ):
        return False
    plan = [b] if following is None else [b, following]
    _, ok = assess(target, scan["yaw"], plan, [swivel], previous=previous, x=x)
    return ok


FORMAT = "monobow.launch/1"
SUPPORT = 16


def route(previous, score):
    """Separate fast, light and loaded crossings even on repeated pitches."""
    _, _, _, _, _, _, speed, load = score[0]
    return (tuple(previous[1:5]), speed < 160, load < 0.09, *shape(score[:3]))


def rank(history, examples, *, sound=True, touch=True, margin=0.0):
    """Interpolate *paired* improvements. Never compare unmatched subsets."""
    if not history or not examples:
        return []
    changes = [0.0] * len(examples[0][1])
    masses = [0.0] * len(changes)
    for recent, costs in examples:
        _, ear, hand = distances(history, [], dict(score=[], state=recent))
        weight = 0.22 + 0.78 * exp(-0.18 * (ear * sound + hand * touch))
        for i, cost in enumerate(costs[1:], 1):
            if cost is not None:
                changes[i] += weight * (costs[0] - cost)
                masses[i] += weight
    gains = [
        (i, round(changes[i] / m, 8))
        for i, m in enumerate(masses)
        if m and changes[i] > m * margin
    ]
    return sorted(gains, key=lambda pair: -pair[1])


class LaunchPlayer(Secured):
    """Choose a measured improvement, preserving the inherited attack on veto."""

    def __init__(self, phrase, model, scan, swivel):
        super().__init__(phrase, model)
        p = model["launch"]
        if (
            p["format"] != FORMAT
            or p["gate"] != GATES
            or not model.get("confirmation")
            or not 0 <= p["margin"] <= 0.15
        ):
            raise ValueError("Incompatible launch model")
        self.scan, self.swivel, self.margin = scan, swivel, p["margin"]
        self.table = {}
        self.previous, self.position = None, 0.0
        for group in p["groups"]:
            key = route(group["previous"], group["score"])
            options, examples = group["options"], group["examples"]
            if (
                key in self.table
                or not options
                or not examples
                or len({tuple(s) for s in options}) != len(options)
                or any(
                    len(v) != len(options) + 1
                    or not 2 <= len(h) <= 3
                    or v[0] is None
                    or any(x is not None and not isfinite(x) for x in v)
                    or any(len(row) != 6 or not all(map(isfinite, row)) for row in h)
                    for h, v in examples
                )
                or any(
                    sum(v[j] is not None for _, v in examples) < SUPPORT
                    for j in range(1, len(options) + 1)
                )
            ):
                raise ValueError("Incomplete or duplicate launch context")
            self.table[key] = group

    def path(self, previous, position):
        self.previous, self.position = previous, position

    def choose(self, notes, plan, *, sound=True, touch=True):
        b, info = super().choose(notes, plan, sound=sound, touch=touch)
        if self.previous is None or not self.history:
            return b, info
        prev = self.previous
        key = route(
            [None, prev.angle, prev.direction, prev.duration, prev.finger],
            context(notes[:3], plan[:3]),
        )
        group = self.table.get(key)
        if not group:
            return b, info
        record = dict(spec=None, blocked=0, reason="grip")
        info["launch"] = record
        if not all(safe(s) for s in self.history) or self.history[-1][4] >= 1.86:
            return b, info
        ranked = rank(
            state(self.history),
            group["examples"],
            sound=sound,
            touch=touch,
            margin=self.margin,
        )
        record["reason"] = "retain"
        for code, gain in ranked:
            spec = group["options"][code - 1]
            if tuple(spec) not in recipes(b):
                continue
            new = launch(b, spec)
            if new == b:
                continue
            following = plan[1] if len(plan) > 1 else None
            if not clear(self.scan, self.swivel, prev, new, following, self.position):
                record["blocked"] += 1
                record["reason"] = "clearance"
                continue
            record.update(spec=spec, reason="launch", gain=gain)
            return new, info
        return b, info
