"""Causal three-stroke feedback with learned continuation values."""

from dataclasses import replace
from math import exp, isfinite

from .listener import GATES


def pressure(b, action):
    """Keep the scanned path, bow travel and articulation unchanged."""
    if action == 0:
        return b
    if action not in (-1, 1):
        raise ValueError("Unknown pressure action")
    load = b.stroke.load
    target = max(0.05, load * 0.6) if action < 0 else min(0.235, load * 1.32)
    return replace(b, stroke=replace(b.stroke, load=target))


def signals(r):
    a = r["audio"]
    return [
        int(r["passed"]),
        a["stable"],
        a["fundamental"],
        a["p95"],
        r["slip_mm"],
        r["load_N"],
        r["peak_N"],
        r["unloaded"],
        int(r["grip"]),
    ]


FORMAT = "monobow.phrase/1"
HORIZON = 3
ACTIONS = (-1, 1)


def context(notes, plan):
    """Score and commands only. No bar, scene or note number."""
    return [
        [
            round(n.hz, 3),
            b.angle,
            b.direction,
            b.duration,
            b.finger,
            round(1000 * b.stroke.distance, 2),
            round(1000 * b.stroke.speed, 2),
            round(b.stroke.load, 5),
        ]
        for n, b in zip(notes, plan, strict=True)
    ]


def shape(score):
    return tuple(tuple(s[:5]) for s in score)


def state(history):
    # Use a finite window so one poor attack cannot contaminate the entire song.
    prev = history[-HORIZON:]
    if not prev:
        return []
    return [
        [r[1], r[2], min(30, r[3] if r[3] is not None else 30), *r[4:7]] for r in prev
    ]


def safe(s):
    return s[4] < 2 and s[5] > 0 and s[6] <= 1 and not s[7] and bool(s[8])


def utility(s):
    # Completion dominates. A small continuous term breaks ties in favour of
    # clearer sustain and contact reserve, never changes certification.
    if not safe(s):
        return -4.0
    return (
        s[0]
        + 0.08 * s[1]
        + 0.05 * min(s[2], 0.65)
        - 0.03 * max(0.0, s[4] - 1.4)
        - 0.02 * max(0.0, 0.25 - s[5])
    )


def distances(prev, score, example):
    # Only compare like gestures. Continuous features cover pre-song tuning.
    route = sum(
        (a - b) ** 2 / scale**2
        for left, right in zip(score, example["score"], strict=True)
        for a, b, scale in zip(left[5:], right[5:], (6, 20, 0.035), strict=True)
    )
    ear = hand = 0.0
    for j, (x, y) in enumerate(
        zip(reversed(prev), reversed(example["state"]), strict=False)
    ):
        k = 0.65**j
        ear += k * sum(
            min(4, ((x[i] - y[i]) / scale) ** 2)
            for i, scale in enumerate((0.3, 0.1, 6))
        )
        hand += k * sum(
            min(4, ((x[i] - y[i]) / scale) ** 2)
            for i, scale in enumerate((0.15, 0.25, 0.12), 3)
        )
    return route, ear, hand


def evaluate(samples, width, threshold, *, sound=True, touch=True, horizon=HORIZON):
    """Estimate the effect of the first command, including its downstream cost."""
    best, choice = threshold, 0
    scores = {}
    for action in ACTIONS:
        weighted = []
        for (route, ear, hand), results in samples:
            delta = results.get(str(action))
            if delta is None or route > 9:
                continue
            weight = exp(-0.5 * (route + (ear * sound + hand * touch) / width))
            weighted.append((weight, delta))
        if len(weighted) < 3 or any(d == "unsafe" for _, d in weighted):
            continue
        mass = sum(w for w, _ in weighted)
        if mass < 0.12 or mass**2 < 2 * sum(w * w for w, _ in weighted):
            continue
        gains = [sum(w * d[j] for w, d in weighted) / mass for j in range(horizon)]
        gain = sum(gains)
        scores[str(action)] = [round(x, 6) for x in gains]
        # No deliberate sacrifice of the current note to help later ones.
        if gain > best and gains[0] >= 0:
            best, choice = gain, action
    return choice, scores


class Phrase:
    """Receding horizon. The live instrument is never copied or rolled back."""

    def __init__(self, policy):
        if (
            policy["format"] != FORMAT
            or policy["gate"] != GATES
            or policy["horizon"] != HORIZON
        ):
            raise ValueError("Incompatible phrase policy")
        self.params = policy["params"]
        if (
            not 0.25 <= self.params["width"] <= 12
            or not 0 <= self.params["threshold"] <= 1
        ):
            raise ValueError("Invalid phrase calibration")
        self.examples = {}
        for e in policy["examples"]:
            if len(e["score"]) != HORIZON or not 2 <= len(e["state"]) <= HORIZON:
                raise ValueError("Incomplete training context")
            self.examples.setdefault(shape(e["score"]), []).append(e)
        self.history = []

    def observe(self, row):
        sample = signals(row)
        if not all(v is None or isfinite(v) for v in sample):
            raise ValueError("Non-finite feedback")
        self.history = (self.history + [sample])[-HORIZON:]

    def choose(self, notes, plan, *, sound=True, touch=True, horizon=HORIZON):
        score = context(notes, plan)
        b = plan[0]
        prev = state(self.history)
        if len(prev) < 2 or not self.examples.get(shape(score)):
            return b, dict(action=0, reason="unsupported")
        if not all(safe(s) for s in self.history) or prev[-1][3] >= 1.85:
            return b, dict(action=0, reason="grip")
        matches = [
            (distances(prev, score, e), e["effects"])
            for e in self.examples[shape(score)]
        ]
        action, scores = evaluate(
            matches, **self.params, sound=sound, touch=touch, horizon=horizon
        )
        updated = pressure(b, action)
        return updated, dict(
            action=action if updated != b else 0, reason="estimate", gains=scores
        )
