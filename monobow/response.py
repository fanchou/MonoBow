"""Evaluate alternative contacts for gestures that kept the former approach."""

from math import exp, fsum, isfinite, sqrt

from .continuation import (
    FAST_STOP,
    LOW_HELD,
    OPEN,
    SHIFTED,
    TREBLE,
    UPPER,
    Continuation,
)
from .launch import clear, launch, recipes, route
from .listener import GATES
from .phrase import context, safe, state


def alternatives(b):
    """Physical candidates only. Never change the string, stop or travel."""
    existing = recipes(b)
    if b.angle == -0.36:
        bank = (*LOW_HELD, (48, 127, 126, 95, 1), (46, 116, 126, 95, 1))
    elif b.angle == -0.12 and b.finger == 0:
        bank = (*OPEN, (63, 166, 146, 48, 1))
    elif b.angle == -0.12 and b.finger == 2:
        bank = (
            *FAST_STOP[1:8],
            (52, 106, 138, 64, 0),
            (47, 85, 141, 66, 1),
            (50, 100, 143, 55, 1),
        )
    elif b.angle == -0.12 and b.finger == 4 and b.shift > 0.02:
        bank = (*SHIFTED, (35, 108, 125, 88, 1), (41, 142, 136, 66, 1))
    elif b.angle == 0.12:
        if b.shift > 0.01:
            bank = (
                *UPPER[:6],
                (26, 165, 138, 65, 1),
                (28, 155, 141, 66, 0),
                (26, 180, 130, 75, 1),
                (30, 172, 120, 88, 0),
                (28, 190, 118, 95, 1),
            )
        else:
            bank = (*UPPER[:7], UPPER[10], UPPER[11], UPPER[13])
    elif b.angle == 0.36 and b.finger:
        bank = TREBLE
    else:
        bank = existing
    return tuple(dict.fromkeys(bank))


FORMAT = "monobow.response/1"
MIN_SCENES = 30
SCALES = (0.08, 0.030, 1.8, 0.085, 0.12, 0.04)


def distance(x, y, *, sound=True, touch=True):
    """Compare recent levels and changes. The latest observation is available first."""
    score = 0.0
    for j, (a, b) in enumerate(zip(reversed(x), reversed(y), strict=False)):
        for k, scale in enumerate(SCALES):
            if not (sound if k < 3 else touch):
                continue
            level = (a[k] - b[k]) / scale
            change = 0.0
            if j:
                change = (x[-j][k] - y[-j][k]) / scale - level
            score += 0.75**j * (min(9.0, level**2) + 0.45 * min(9.0, change**2))
    return score


def rank(history, examples, k, *, sound=True, touch=True):
    """Estimate cost and uncertainty only among globally screened alternatives."""
    if not history or len(examples) < k:
        return []
    near = sorted(
        (
            (distance(history, h, sound=sound, touch=touch), losses)
            for h, losses in examples
        ),
        key=lambda r: r[0],
    )
    cutoff = near[k - 1][0]
    local = [
        (exp(-0.12 * (d - near[0][0])), values)
        for d, values in near
        if d <= cutoff + 1e-12
    ]
    mass = fsum(w for w, _ in local)
    result = []
    for i in range(len(examples[0][1])):
        local_mean = fsum(w * v[i] for w, v in local) / mass
        spread = sqrt(fsum(w * (v[i] - local_mean) ** 2 for w, v in local) / mass)
        # Use the full cohort as a prior for uncommon faults. Resolve ties
        # between safe motions with the current acoustic and hand trajectory.
        prior = fsum(v[i] for _, v in near) / len(near)
        cost = 0.35 * prior + 0.65 * (local_mean + 0.25 * spread)
        result.append((i, round(cost, 9), len(local)))
    return sorted(result, key=lambda t: t[1])


class Response(Continuation):
    """Fall back to the unchanged controller on unsupported or unsafe histories."""

    def __init__(self, phrase, model, scan, swivel):
        super().__init__(phrase, model, scan, swivel)
        p = model["response"]
        if (
            p["format"] != FORMAT
            or p["gate"] != GATES
            or type(p["neighbors"]) is not int
            or not 4 <= p["neighbors"] <= MIN_SCENES
        ):
            raise ValueError("Incompatible response model")
        self.neighbors = p["neighbors"]
        self.responses = {}
        for g in p["groups"]:
            key = route(g["previous"], g["score"])
            options = g["options"]
            if (
                key in self.responses
                or not options
                or len({tuple(x) for x in options}) != len(options)
                or any(
                    len(s) != 5 or any(type(v) is not int for v in s) for s in options
                )
                or type(g["worlds"]) is not int
                or not MIN_SCENES <= g["worlds"] <= len(g["examples"])
                or any(
                    not 2 <= len(h) <= 3
                    or any(len(row) != 6 or not all(map(isfinite, row)) for row in h)
                    or len(costs) != len(options) + 1
                    or any(not isfinite(cost) or cost < 0 for cost in costs)
                    for h, costs in g["examples"]
                )
            ):
                raise ValueError("Invalid response examples")
            self.responses[key] = g

    def choose(self, notes, plan, *, sound=True, touch=True):
        inherited, info = super().choose(notes, plan, sound=sound, touch=touch)
        old = info.get("launch", {})
        prev = self.previous
        if (
            prev is None
            or len(plan) < 3
            or old.get("spec")
            or "previous" in old
            or not self.history
            or not all(map(safe, self.history))
            or self.history[-1][4] >= 1.86
        ):
            return inherited, info
        key = route(
            [None, prev.angle, prev.direction, prev.duration, prev.finger],
            context(notes[:3], plan[:3]),
        )
        g = self.responses.get(key)
        if g is None:
            return inherited, info
        ranked = rank(
            state(self.history), g["examples"], self.neighbors, sound=sound, touch=touch
        )
        base = next(avg for idx, avg, _ in ranked if not idx)
        blocked = 0
        for idx, cost, k in ranked:
            if not idx:
                break
            spec = g["options"][idx - 1]
            if tuple(spec) not in alternatives(inherited):
                continue
            new = launch(inherited, spec)
            if new == inherited:
                continue
            if not clear(self.scan, self.swivel, prev, new, plan[1], self.position):
                blocked += 1
                continue
            info["launch"] = dict(
                spec=spec,
                reason="response",
                previous=None,
                support=len(g["examples"]),
                neighbors=k,
                gain=round(base - cost, 9),
                blocked=blocked + old.get("blocked", 0),
            )
            return new, info
        if blocked:
            record = info.setdefault(
                "launch", dict(reason="clearance", spec=None, blocked=0)
            )
            record["blocked"] += blocked
        return inherited, info
