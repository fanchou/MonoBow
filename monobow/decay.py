"""Local paired comparisons for weak attacks and decaying sustains.

A candidate must have restored multiple notes and cannot break a neighbouring
stable example. Nothing in a key identifies a scene, bar or score position.
"""

from math import exp, isfinite

from .listener import GATES
from .phrase import distances, safe, state
from .sustain import PULSES

FORMAT = "monobow.decay/1"


def family(cue):
    return cue["ms"], cue["angle"], cue["finger"]


def falling(cue):
    """Project a consistent 40 ms decline over the next 120 ms."""
    if cue["ms"] != 300:
        return False
    a, b, c = cue["frames"]
    return (
        a[4] > b[4] > c[4]
        and c[4] + 3 * (c[4] - a[4]) < GATES["fundamental_min"]
        and all(frame[3] >= GATES["coherence_min"] for frame in (a, b, c))
    )


def difference(cue, other):
    # The newest frame is most informative. Coherence/pitch can be missing
    # before the hair is fully loaded, so bound each contribution.
    total = 0.0
    for name, scale in (
        ("distance", 0.009),
        ("load", 0.065),
        ("speed", 0.04),
        ("duration", 1.0),
    ):
        total += min(4.0, ((cue[name] - other[name]) / scale) ** 2)
    for weight, a, b in zip(
        (1.0, 0.5, 0.22),
        reversed(cue["frames"]),
        reversed(other["frames"]),
        strict=False,
    ):
        freq = (
            min(1.0, ((a[1] - b[1]) / 20) ** 2)
            if a[1] is not None and b[1] is not None
            else float(a[1] != b[1])
        )
        total += weight * (
            min(16.0, ((a[4] - b[4]) / 0.075) ** 2)
            + min(2.0, ((a[2] - b[2]) / 6) ** 2)
            + min(1.0, ((a[3] - b[3]) / 0.14) ** 2)
            + freq
        )
    return total


def decide(cue, history, examples, *, sound=True, touch=True, threshold=0.42):
    if (
        not history
        or not 0 <= cue["drift"] < 1.7
        or any(
            not all(isfinite(x) for x in row)
            or not (0 <= row[3] < 1.88 and row[4] > 0 and row[5] <= 1)
            for row in history
        )
    ):
        return 0
    matches = []
    for e in examples:
        if family(cue) != family(e["cue"]):
            continue
        diff = difference(cue, e["cue"])
        if diff > 14:
            continue
        _, ear, hand = distances(history, [], dict(score=[], state=e["state"]))
        hand += min(4.0, ((cue["drift"] - e["cue"]["drift"]) / 0.20) ** 2)
        d = diff + 0.18 * (ear * sound + hand * touch)
        matches.append((d, e))
    matches.sort(key=lambda q: q[0])
    if len(matches) < 2:
        return 0
    closest = matches[0][0]
    if closest > 12:
        return 0
    local = [
        (exp(-0.5 * (d - closest)), e) for d, e in matches[:12] if d <= closest + 10.0
    ]
    mass = sum(w for w, _ in local)
    fade = falling(cue)
    if not fade and sum(w for w, e in local if not e["base"]) < threshold * mass:
        return 0
    best, choice = 0.0, 0
    for j in range(len(PULSES)):
        gain = 0.0
        wins = 0
        for w, e in local:
            y = e["effects"][j]
            if y is None or y[0] < e["base"]:
                break
            if y[0] > e["base"]:
                gain += w * (1 + 0.07 * y[1] + 0.08 * min(0.65, y[2]))
                wins += 1
        else:
            if wins >= 2 and gain > max(best, (0.08 if fade else 0.18) * mass):
                choice, best = j + 1, gain
    return choice


class Decay:
    def __init__(self, data):
        if (
            data["format"] != FORMAT
            or data["gate"] != GATES
            or tuple(map(tuple, data["pulses"])) != PULSES
            or not 0.25 <= data["threshold"] <= 0.9
        ):
            raise ValueError("Incompatible pressure library")
        self.catch = None
        if "catch" in data:
            from .catch import Catch

            self.catch = Catch(data["catch"])
        self.threshold = data["threshold"]
        self.library = {}
        for e in data["examples"]:
            if len(e["effects"]) != len(PULSES) or not 1 <= len(e["state"]) <= 3:
                raise ValueError("Invalid matched outcomes")
            self.library.setdefault(family(e["cue"]), []).append(e)

    def choose(self, cue, history, **kwargs):
        if not all(safe(r) for r in history):
            return 0
        code = decide(
            cue,
            state(history),
            self.library.get(family(cue), []),
            threshold=self.threshold,
            **kwargs,
        )
        if code or self.catch is None:
            return code
        return self.catch.choose(cue, history, **kwargs)
