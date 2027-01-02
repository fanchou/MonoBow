"""Early recovery of an established pitch with a weak fundamental."""

from math import exp, fsum, isfinite

from .decay import difference
from .listener import GATES
from .phrase import safe, state
from .response import distance
from .sustain import PULSES

SUPPORT = 5
WINS = 3
CEILINGS = (0.18, 0.24, 0.28, 0.30, 0.32, 0.34, 0.36, GATES["fundamental_min"])


def eligible(cue, history):
    """Restrict the rescue to on-pitch sound, secure contact and a full history."""
    if (
        not cue
        or cue["ms"] != 200
        or len(history) != 3
        or not all(map(safe, history))
        or any(not all(map(isfinite, row)) for row in state(history))
        or any(
            len(r) != 5
            or not all(map(isfinite, r[2:]))
            or (r[1] is not None and not isfinite(r[1]))
            for r in cue["frames"]
        )
        or [s[0] for s in cue["frames"]] != [180, 200]
    ):
        return False
    _, cents, db, rho, f = cue["frames"][-1]
    return (
        cue["duration"] >= 1
        and cue["angle"] != 0.36
        and all(
            isfinite(cue[k]) for k in ("angle", "load", "speed", "distance", "duration")
        )
        and 0 <= cue["drift"] < 1.50
        and cents is not None
        and abs(cents) <= GATES["pitch_p95_max"]
        and -36 <= db < 0
        and GATES["coherence_min"] <= rho <= 1.000001
        and 0 <= f < GATES["fundamental_min"]
    )


def recovering(cue):
    """Withhold a pulse if the last 20 ms trend reaches the gate by 300 ms."""
    previous, current = cue["frames"]
    change = current[-1] - previous[-1]
    remaining = (300 - current[0]) / (current[0] - previous[0])
    return current[-1] + change * remaining >= GATES["fundamental_min"]


def family(cue):
    return (
        cue["angle"],
        cue["finger"],
        cue["duration"],
        round(cue["distance"] / 0.008),
        round(cue["load"] / 0.035),
        round(cue["speed"] / 0.04),
    )


def predict(cue, recent, group, *, sound=True, touch=True):
    """Rank previously safe pulses against the unchanged controller."""
    near = []
    for other, history, costs in group["examples"]:
        ear = difference(cue, other) if sound else 0.0
        hand = ((cue["drift"] - other["drift"]) / 0.16) ** 2 if touch else 0.0
        prev = distance(recent, history, sound=sound, touch=touch)
        near.append((ear + hand + 0.18 * prev, costs))
    near.sort(key=lambda x: x[0])
    if near[0][0] > 16:
        return 0
    limit = near[min(5, len(near)) - 1][0]
    local = [
        (exp(-0.5 * (d - near[0][0])), costs) for d, costs in near if d <= limit + 1e-12
    ]
    mass = fsum(w for w, _ in local)

    def estimate(i):
        cohort = fsum(values[i] for _, values in near) / len(near)
        nearby = fsum(w * values[i] for w, values in local) / mass
        return round(0.25 * cohort + 0.75 * nearby, 9)

    codes = [0, *group["codes"]]
    return codes[min(range(len(codes)), key=estimate)]


class Catch:
    FORMAT = "monobow.catch/1"

    def __init__(self, policy):
        if (
            policy["format"] != self.FORMAT
            or policy["gate"] != GATES
            or tuple(map(tuple, policy["pulses"])) != PULSES
        ):
            raise ValueError("Incompatible recovery bank")
        self.groups = {}
        for g in policy["groups"]:
            key = tuple(g["family"])
            codes = g["codes"]
            if (
                key in self.groups
                or len(key) != 6
                or not codes
                or len(set(codes)) != len(codes)
                or any(type(k) is not int or not 1 <= k <= len(PULSES) for k in codes)
                or g["ceiling"] not in CEILINGS
                or type(g["wins"]) is not int
                or type(g["worlds"]) is not int
                or not SUPPORT <= g["worlds"] <= len(g["examples"])
                or 2 * g["wins"] < g["worlds"]
                or not WINS <= g["wins"] <= g["worlds"]
                or any(
                    family(obs) != key
                    or not 0 <= obs["frames"][-1][-1] < g["ceiling"]
                    or len(h) != 3
                    or any(len(x) != 6 or not all(map(isfinite, x)) for x in h)
                    or not eligible(obs, [[1, *row, 0, 1] for row in h])
                    or recovering(obs)
                    or len(costs) != 1 + len(codes)
                    or any(not isfinite(c) or c < 0 for c in costs)
                    for obs, h, costs in g["examples"]
                )
            ):
                raise ValueError("Unverified pressure response")
            self.groups[key] = g

    def choose(self, cue, history, *, sound=True, touch=True):
        if not eligible(cue, history) or recovering(cue):
            return 0
        group = self.groups.get(family(cue))
        if group is None or cue["frames"][-1][-1] >= group["ceiling"]:
            return 0
        return predict(cue, state(history), group, sound=sound, touch=touch)
