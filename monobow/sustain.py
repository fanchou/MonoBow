"""Second observation after the initial attack. Pressure and contact only."""

from .resonance import ramp
from .traction import TractionMonitor

WHEN = 240
# Change of contact distance (mm), final load (N), brief unloading time (ms).
OPTIONS = (
    (-5, 0.165, 0),
    (5, 0.11, 0),
    (-6, 0.19, 16),
    (3, 0.15, 18),
    (0, 0.215, 0),
    (0, 0.075, 0),
)


class SustainMonitor(TractionMonitor):
    def start(self, action):
        super().start(action)
        self.candidate = self.recovery = None

    def observe(self, chunk):
        super().observe(chunk)
        if self.end != WHEN or self.b.duration < 1 or not 0 <= self.slip_mm < 1.75:
            return
        _, cents, level, rho, f = self.samples[-1]
        if f >= 0.395 or level < -47:
            return
        self.candidate = [
            self.b.angle,
            self.b.finger,
            self.b.stroke.distance,
            f,
            self.samples[-2][-1],
            self.slip_mm,
            bool(self.action),
        ]
        code = self.policy.recovery(self.candidate)
        if not code:
            return
        if type(code) is not int or not 1 <= code <= len(OPTIONS):
            raise ValueError("Invalid sustain intervention")
        self.recovery = OPTIONS[code - 1]
        self.events.append(dict(kind="sustain", ms=WHEN, code=code, cue=self.candidate))

    def bridge(self, k, reference):
        dist = super().bridge(k, reference)
        if not self.recovery:
            return dist
        tail = self.b.duration * 1000 - k
        m = ramp((k - WHEN) / 42) * ramp((tail - 60) / 110)
        return min(0.085, max(0.025, dist + self.recovery[0] * 0.001 * m))

    def control(self, k, load, speed):
        target, v, shift = super().control(k, load, speed)
        if not self.recovery:
            return target, v, shift
        _, pressure, dip = self.recovery
        t = k - WHEN
        target += (0.02 - target) * ramp(t / 8) * ramp((dip - t) / 8)
        target += (
            (pressure - target)
            * ramp((t - dip) / 19)
            * ramp((self.b.duration * 1000 - k - 90) / 80)
        )
        return target, v, shift
