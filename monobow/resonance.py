"""Use an early microphone window to correct a weak fundamental during bowing."""

from math import ceil, pi, sin

from .listener import GATES
from .online import Monitor
from .physics import smooth

FORMAT = "monobow.resonance/1"
DECIDE_MS = 200
GRIP_RESERVE_MM = 0.5


def eligible(b, sample):
    ms, cents, db, coherence, fraction = sample
    return (
        b.duration >= 1
        and ms == DECIDE_MS
        and cents is not None
        and abs(cents) < 42
        and coherence >= 0.85
        and db > -37
        and fraction < GATES["fundamental_min"]
    )


def ramp(x):
    u = max(0.0, min(1.0, x))
    return u**3 * (10 - 15 * u + 6 * u * u)


def command(b, recipe):
    """Bound the transverse excursion and reserve room for both speed lobes."""
    shift = max(
        0.025 - b.stroke.distance,
        min(0.085 - b.stroke.distance, recipe["offset_mm"] / 1000),
    )
    headroom = min(0.27 - b.stroke.speed, b.stroke.speed - 0.08)
    start = max(DECIDE_MS, ceil(1000 * (b.onset + b.stroke.attack)))
    if start > 250:
        headroom = 0.0
    return dict(
        offset_mm=1000 * shift,
        pressure_N=recipe["pressure_N"],
        swing_mm_s=recipe["swing"] * 1000 * max(0.0, headroom),
        start_ms=start,
    )


class ToneMonitor(Monitor):
    """One decision per note, with the original pitch and level controllers."""

    def __init__(self, hz, slope, rules, *, guard=False):
        super().__init__(hz, slope, balanced=True)
        self.rules = rules
        self.guard = guard

    def start(self, action):
        super().start(action)
        self.action = None
        self.slip_mm = None

    def sense_grip(self, slip_m):
        """Peak relative displacement measured through the current block."""
        if self.end + 20 == DECIDE_MS:
            self.slip_mm = slip_m * 1000

    def observe(self, chunk):
        super().observe(chunk)
        if self.end != DECIDE_MS or not eligible(self.b, self.samples[-1]):
            return
        recipe = self.rules.get(self.b.angle)
        if recipe is None or self.samples[-1][-1] >= recipe["threshold"]:
            return
        if self.guard:
            if self.slip_mm is None or not 0 <= self.slip_mm < float("inf"):
                raise ValueError("Missing grip observation")
            if self.slip_mm >= 2 - GRIP_RESERVE_MM:
                self.events.append(dict(kind="veto", ms=self.end, slip_mm=self.slip_mm))
                return
        self.action = command(self.b, recipe)
        self.events.append(
            dict(
                kind="tone",
                ms=self.end,
                fundamental=self.samples[-1][-1],
                **self.action,
            )
        )

    def bridge(self, k, reference):
        if self.action is None:
            return reference
        tail = self.b.duration * 1000 - k
        m = ramp((k - DECIDE_MS) / 66) * ramp((tail - 35) / 112)
        return max(0.025, min(0.085, reference + m * self.action["offset_mm"] * 0.001))

    def control(self, k, load, speed):
        load, speed, bias = super().control(k, load, speed)
        if self.action is not None:
            u = k - DECIDE_MS
            tail = self.b.duration * 1000 - k
            dip = smooth(u / 14) * smooth((41 - u) / 14)
            settle = smooth((u - 41) / 24) * smooth((tail - 90) / 70)
            load += (0.02 - load) * dip + (self.action["pressure_N"] - load) * settle
            # Equal and opposite velocity lobes on the full-speed plateau.
            # End before level correction starts at 300 ms.
            start = self.action["start_ms"]
            span = min(76, 300 - start)
            if 0 < k - start < span and span >= 50:
                speed += (
                    self.action["swing_mm_s"]
                    * 0.001
                    * sin(2 * pi * (k - start) / span) ** 3
                )
        return load, speed, bias


def load_rules(policy):
    if (
        policy["format"] != FORMAT
        or policy["gate"] != GATES
        or policy["decision_ms"] != DECIDE_MS
    ):
        raise ValueError("Wrong tone feedback policy")
    rules = {}
    for item in policy["rules"]:
        angle = item["angle"]
        if (
            angle in rules
            or angle not in (-0.36, -0.12, 0.12, 0.36)
            or not 0 < item["threshold"] <= GATES["fundamental_min"]
            or not 0.05 <= item["pressure_N"] <= 0.285
            or not abs(item["offset_mm"]) <= 12
            or not abs(item["swing"]) <= 1
        ):
            raise ValueError("Invalid recovery limits")
        rules[angle] = item
    return rules
