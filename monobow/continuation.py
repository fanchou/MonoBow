"""Contact, pressure, timing and grip alternatives for short continuations."""

from math import exp, isfinite

from .launch import LaunchPlayer, clear, launch, route
from .listener import GATES
from .phrase import context, distances, safe, state
from .reserve import Secured

# Distance in mm, pressure in mN, onset and acceleration in ms, extra support.
# This inventory is keyed only by the physical gesture.
LOW_CROSSING = (
    (46, 116, 120, 40, 0),
    (46, 116, 126, 95, 1),
    (49, 95, 120, 40, 0),
    (49, 95, 112, 78, 0),
    (49, 95, 146, 48, 1),
    (49, 95, 126, 95, 1),
    (46, 115, 136, 68, 1),
    (48, 110, 120, 40, 1),
)
LOW_HELD = (
    (48, 127, 120, 80, 0),
    (55, 192, 146, 48, 0),
    (56, 130, 141, 66, 0),
    (54, 90, 126, 95, 0),
    (45, 145, 124, 80, 0),
    (48, 127, 120, 80, 1),
)
OPEN = (
    (61, 184, 146, 48, 1),
    (62, 136, 143, 57, 0),
    (61, 184, 143, 57, 0),
    (65, 130, 146, 48, 1),
    (62, 140, 146, 48, 1),
    (62, 130, 130, 80, 0),
    (60, 164, 145, 50, 1),
)
FAST_STOP = (
    (46, 130, 150, 40, 0),
    (47, 85, 141, 66, 0),
    (44, 120, 118, 95, 0),
    (53, 130, 150, 40, 0),
    (50, 100, 143, 55, 0),
    (58, 85, 141, 66, 0),
    (48, 112, 146, 48, 0),
    (47, 85, 141, 66, 1),
    (50, 100, 143, 55, 1),
    (44, 115, 120, 75, 1),
    (42, 135, 125, 80, 1),
    (52, 106, 138, 64, 0),
)
SHIFTED = (
    (37, 140, 118, 95, 0),
    (42, 120, 146, 48, 0),
    (36, 82, 150, 40, 0),
    (34, 100, 126, 95, 0),
    (39, 87, 120, 80, 0),
    (34, 122, 130, 75, 0),
    (37, 140, 118, 95, 1),
    (42, 120, 146, 48, 1),
)
UPPER = (
    (32, 183, 118, 95, 1),
    (32, 183, 110, 80, 1),
    (33, 210, 118, 95, 1),
    (32, 183, 125, 66, 1),
    (32, 195, 118, 95, 1),
    (32, 205, 118, 95, 1),
    (31, 193, 118, 95, 1),
    (33, 188, 118, 95, 1),
    (32, 188, 116, 93, 1),
    (32, 192, 120, 91, 1),
    (32, 207, 116, 94, 1),
    (31, 205, 120, 95, 1),
    (33, 200, 122, 90, 1),
    (34, 201, 118, 95, 1),
    (32, 215, 118, 95, 1),
)
TREBLE = (
    (30, 180, 130, 75, 0),
    (29, 155, 130, 75, 0),
    (30, 180, 130, 75, 1),
    (28, 187, 103, 92, 1),
    (28, 187, 150, 40, 1),
    (30, 180, 141, 66, 0),
    (28, 192, 144, 55, 0),
    (28, 160, 142, 70, 0),
    (29, 163, 139, 64, 0),
)


def library(b):
    if b.angle == -0.36:
        return LOW_CROSSING if b.shift > 0.02 else LOW_HELD
    if b.angle == -0.12:
        if b.finger == 0:
            return OPEN
        if b.finger == 2 and b.duration < 1:
            return FAST_STOP
        if b.finger == 4 and b.shift > 0.02:
            return SHIFTED
    if b.angle == 0.12 and b.finger == 4:
        return UPPER
    if b.angle == 0.36 and b.finger:
        return TREBLE
    return ()


FORMAT = "monobow.continuation/1"
SUPPORT = 16
SPAN = 3


def order(history, group, support, margin, *, sound=True, touch=True):
    """A harmful or unknown neighbour vetoes the action, including distance ties."""
    if not history or len(group["examples"]) < support:
        return []
    neighbours = []
    for sample, labels in group["examples"]:
        _, ear, hand = distances(history, [], dict(score=[], state=sample))
        neighbours.append((ear * sound + hand * touch, labels))
    neighbours.sort(key=lambda t: t[0])
    radius = neighbours[support - 1][0]
    active = [
        (0.25 + 0.75 * exp(-0.18 * d), v) for d, v in neighbours if d <= radius + 1e-12
    ]
    total = sum(w for w, _ in active)
    results = []
    for i, spec in enumerate(group["options"]):
        if not spec and any(values[i] is None for _, values in neighbours):
            continue
        rows = [(w, values[i]) for w, values in active]
        if any(e is None for _, e in rows):
            continue
        if any(sum(e[j] for _, e in rows) > 0 for j in (3, 4)):
            continue
        # A fix for the current gesture must actually recover it. Withdrawal may
        # be justified by either successor, with the global veto above.
        wins = sum(bool(e[0] if spec else sum(e[:3])) for _, e in rows)
        if wins < 2:
            continue
        gain = sum(w * e[5] for w, e in rows) / total
        if gain > margin:
            results.append((i, round(gain, 8), len(active)))
    return sorted(results, key=lambda e: -e[1])


class Continuation(LaunchPlayer):
    """Change only the current gesture. Hear the result before choosing again."""

    def __init__(self, phrase, model, scan, swivel):
        super().__init__(phrase, model, scan, swivel)
        p = model["continuation"]
        if (
            p["format"] != FORMAT
            or p["gate"] != GATES
            or p["span"] != SPAN
            or type(p["support"]) is not int
            or not SUPPORT <= p["support"] <= 64
            or not 0 <= p["margin"] <= 0.4
        ):
            raise ValueError("Incompatible continuation model")
        self.support = p["support"]
        self.minimum = p["margin"]
        self.groups = {}
        for g in p["groups"]:
            key = route(g["previous"], g["score"])
            options = g["options"]
            if (
                key in self.groups
                or not options
                or len({tuple(x) for x in options}) != len(options)
                or any(
                    len(s) not in (0, 5) or any(type(v) is not int for v in s)
                    for s in options
                )
                or any(
                    len(values) != len(options)
                    or not 2 <= len(h) <= SPAN
                    or any(len(row) != 6 or not all(map(isfinite, row)) for row in h)
                    or any(
                        e is not None
                        and (
                            len(e) != 6
                            or not all(map(isfinite, e))
                            or any(x not in (0, 1) for x in e[:3])
                        )
                        for e in values
                    )
                    for h, values in g["examples"]
                )
                or any(
                    sum(v[j] is not None for _, v in g["examples"]) < self.support
                    for j in range(len(options))
                )
            ):
                raise ValueError("Invalid or incomplete continuation data")
            self.groups[key] = g

    def choose(self, notes, plan, *, sound=True, touch=True):
        inherited, info = super().choose(notes, plan, sound=sound, touch=touch)
        prev = self.previous
        if (
            prev is None
            or len(plan) < SPAN
            or not self.history
            or not all(safe(s) for s in self.history)
            or self.history[-1][4] >= 1.86
        ):
            return inherited, info
        key = route(
            [None, prev.angle, prev.direction, prev.duration, prev.finger],
            context(notes[:SPAN], plan[:SPAN]),
        )
        group = self.groups.get(key)
        if group is None:
            return inherited, info
        ranked = order(
            state(self.history),
            group,
            self.support,
            self.minimum,
            sound=sound,
            touch=touch,
        )
        if not ranked:
            return inherited, info
        original, _ = Secured.choose(self, notes, plan, sound=sound, touch=touch)
        old = info.get("launch", {})
        blocked = 0
        for code, gain, count in ranked:
            spec = group["options"][code]
            if spec:
                if tuple(spec) not in library(original):
                    continue
                new = launch(original, spec)
                if new == original:
                    continue
            else:
                if not old.get("spec"):
                    continue
                new = original
            if new == inherited:
                continue
            if not clear(self.scan, self.swivel, prev, new, plan[1], self.position):
                blocked += 1
                continue
            info["launch"] = dict(
                spec=spec or None,
                previous=old.get("spec"),
                gain=gain,
                support=count,
                blocked=blocked + old.get("blocked", 0),
                reason="continuation" if spec else "withdraw",
            )
            return new, info
        if blocked:
            record = info.setdefault(
                "launch", dict(reason="clearance", spec=None, blocked=0)
            )
            record["blocked"] += blocked
        return inherited, info


def performer(phrase, model, scan, swivel):
    if "response" in model:
        from .response import Response

        return Response(phrase, model, scan, swivel)
    cls = Continuation if "continuation" in model else LaunchPlayer
    return cls(phrase, model, scan, swivel)
