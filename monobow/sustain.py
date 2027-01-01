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


def checkpoint(b, samples):
    """Broad observation windows. The learned policy can decline every one."""
    ms, _, _, _, f = samples[-1]
    if b.duration < 1:
        return ms == 180 and f < 0.34
    if b.angle == 0.36:
        return False
    if ms == 200:
        return f < 0.455
    return (
        ms == 300
        and f < 0.51
        and samples[1][-1] >= 0.455
        and f < samples[2][-1] - 0.018
    )


class SustainMonitor(TractionMonitor):
    def start(self, action):
        super().start(action)
        self.candidate = self.recovery = None

    def observe(self, chunk):
        super().observe(chunk)
        if getattr(self, "pulse", None):
            return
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


# Contact shift (mm), target pressure (N), unloading time (ms), rise time (ms).
PULSES = (
    (0, 0.230, 0, 12),
    (0, 0.065, 0, 12),
    (0, 0.140, 0, 16),
    (-10, 0.205, 0, 22),
    (10, 0.105, 0, 22),
    (-8, 0.085, 0, 18),
    (8, 0.220, 0, 22),
    (0, 0.195, 20, 14),
    (0, 0.095, 26, 12),
    (-10, 0.160, 32, 20),
    (10, 0.155, 24, 16),
    (0, 0.225, 40, 12),
)


def confirm(samples, drift):
    """Wait out a dip that can still resolve itself without a pressure change."""
    from .listener import GATES

    a, b, c = samples[-3:]
    return (
        c[0] == 400
        and 0 <= drift < 1.7
        and a[4] > b[4] > c[4]
        and c[4] < 0.43
        and a[4] - c[4] >= 0.005
        and all(x[3] >= GATES["coherence_min"] for x in (a, b, c))
    )


class DecayMonitor(SustainMonitor):
    def start(self, action):
        super().start(action)
        self.pulse = None
        self.pending = 0
        self.checks = []

    def observe(self, chunk):
        super().observe(chunk)
        if self.pending and self.end == 400:
            self.recheck()
        if (
            self.end in (180, 200, 300)
            and not self.pulse
            and checkpoint(self.b, self.samples)
        ):
            self.inspect_decay()

    def inspect_decay(self):
        b = self.b
        if self.drift is None or not 0 <= self.drift < float("inf"):
            raise ValueError("Missing grip observation")
        cue = dict(
            ms=self.end,
            angle=b.angle,
            finger=b.finger,
            duration=b.duration,
            distance=b.stroke.distance,
            load=b.stroke.load,
            speed=b.stroke.speed,
            drift=self.drift,
            frames=[list(s) for s in self.samples[-3:]],
        )
        self.checks.append(cue)
        code = self.policy.decay(cue)
        if type(code) is not int or not 0 <= code <= len(PULSES):
            raise ValueError("Invalid pressure pulse")
        if not code:
            return
        if (
            getattr(self.policy, "confirm", False)
            and self.end == 300
            and cue["frames"][-1][-1] >= 0.43
        ):
            self.pending = code
            return
        self.apply_pulse(code)

    def recheck(self):
        code, self.pending = self.pending, 0
        if not code or self.drift is None or not 0 <= self.drift < float("inf"):
            raise ValueError("Missing confirmation")
        self.checks.append(
            dict(
                self.checks[-1],
                ms=self.end,
                drift=self.drift,
                frames=[list(s) for s in self.samples[-3:]],
            )
        )
        if confirm(self.samples, self.drift):
            self.apply_pulse(code)

    def apply_pulse(self, code):
        if self.end == 200:
            # A still unexecuted attack must not stack with the new pressure.
            self.action = self.profile = None
            self.events = [
                e for e in self.events if e["kind"] not in ("tone", "capture")
            ]
        self.pulse = PULSES[code - 1]
        self.start_ms = self.end
        self.events.append(dict(kind="decay", ms=self.end, code=code))

    def bridge(self, k, reference):
        d = super().bridge(k, reference)
        if not self.pulse:
            return d
        tail = self.b.duration * 1000 - k
        gate = ramp((k - self.start_ms) / 38) * ramp((tail - 60) / 110)
        return min(0.085, max(0.025, d + 0.001 * self.pulse[0] * gate))

    def control(self, k, load, speed):
        p, v, bias = super().control(k, load, speed)
        if not self.pulse:
            return p, v, bias
        _, goal, dip, rise = self.pulse
        t = k - self.start_ms
        p += (0.01 - p) * ramp(t / 8) * ramp((dip - t) / 8)
        p += (
            (goal - p)
            * ramp((t - dip) / rise)
            * ramp((self.b.duration * 1000 - k - 90) / 80)
        )
        return p, v, bias
