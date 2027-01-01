"""Causal bow recapture. Only recorded sound, grip drift and the intended gesture."""

from math import isfinite

from .intonation import VibratoMonitor
from .listener import GATES
from .resonance import DECIDE_MS, command, ramp
from .steady import prepare_release

# Signed bridge correction (mm), settled load (N), fraction of speed headroom,
# pressure feedback (N per unit fundamental shortfall), unloading time (ms).
PROFILES = (
    (-10, 0.175, 0.72, 0.19, 30),
    (-12, 0.210, -0.68, 0.14, 24),
    (-6, 0.135, -0.75, 0.22, 26),
    (8, 0.155, 0.68, 0.18, 30),
    (-10, 0.085, 0.5, -0.12, 32),
    (5, 0.19, -0.5, -0.18, 22),
    (-9, 0.14, 0.5, 0.22, 41),
    (0, 0.205, 0.82, 0.20, 20),
)
FORMAT = "monobow.traction/1"


def region(features):
    # A weak attack, a marginal fundamental and a healthy onset are not
    # interchangeable. Distances here are goal distances, not simulator state.
    angle, fraction, _, distance = features
    band = "weak" if fraction < 0.32 else "edge" if fraction < 0.40 else "high"
    contact = "near" if distance < 0.045 else "far" if distance >= 0.060 else "middle"
    return f"{angle}/{band}/{contact}"


def prepare_crossings(plan):
    """Transfer load before reversing after a sustained, more heavily held note."""
    revised = list(plan)
    for i, (current, nxt) in enumerate(zip(plan, plan[1:], strict=False)):
        if (
            current.duration >= 1.5
            and current.direction != nxt.direction
            and current.angle != nxt.angle
            and getattr(nxt, "brace", 0) > 0
            and current.squeeze - nxt.squeeze >= 0.3
            and current.balance > nxt.balance
            and not hasattr(current, "release_force")
        ):
            revised[i] = prepare_release(current, nxt.squeeze, nxt.balance)
    return revised


class Policy:
    def __init__(self, data, *, conservative=False):
        self.conservative = conservative
        if (
            data["format"] != FORMAT
            or data["gate"] != GATES
            or tuple(map(tuple, data["profiles"])) != PROFILES
        ):
            raise ValueError("Incompatible traction policy")
        self.rules = data["rules"]
        for item in self.rules.values():
            if (
                type(item["code"]) is not int
                or not 0 <= item["code"] < len(PROFILES)
                or item["worlds"] < 2
                or item["gain"] <= 0
            ):
                raise ValueError("Invalid traction rule")

    def __call__(self, features):
        if self.conservative:
            _, fraction, rise, _ = features
            if not 0.10 <= fraction <= 0.44 or rise > 0.10:
                return None
        item = self.rules.get(region(features))
        return None if item is None else item["code"]


def cue(b, samples, slip):
    """Exclude late crossings, quiet attacks and gestures without grip reserve."""
    if b.duration < 1 or len(samples) < 2 or b.angle == 0.36:
        return None
    ms, cents, db, coherence, fraction = samples[-1]
    if (
        ms != DECIDE_MS
        or cents is None
        or abs(cents) > 60
        or coherence < 0.78
        or db < -39
        or fraction >= 0.47
        or slip is None
        or not 0 <= slip < 1.5
    ):
        return None
    return [b.angle, fraction, fraction - samples[-2][-1], b.stroke.distance]


class TractionMonitor(VibratoMonitor):
    """Use the existing controller if the development data cannot support a change."""

    def __init__(self, hz, slope, rules, *, guard, policy):
        if not guard:
            raise ValueError("Recapture requires the grip sensor")
        super().__init__(hz, slope, rules, guard=True)
        self.policy = policy

    def start(self, action):
        super().start(action)
        self.profile = None
        self.trim = self.old_trim = 0.0
        self.trim_ms = 0
        self.drift = None
        self.grip_trace = []

    def sense_grip(self, slip_m):
        super().sense_grip(slip_m)
        self.drift = slip_m * 1000

    def observe(self, chunk):
        super().observe(chunk)
        if self.end == DECIDE_MS:
            features = cue(self.b, self.samples, self.slip_mm)
            if not features:
                return
            code = self.policy(features)
            if code is None:
                return
            if type(code) is not int or not 0 <= code < len(PROFILES):
                raise ValueError("Invalid traction profile")
            self.profile = PROFILES[code]
            offset, load, swing, _, _ = self.profile
            self.action = command(
                self.b, dict(offset_mm=offset, pressure_N=load, swing=swing)
            )
            # Supersede the stage VIII action before any command is applied.
            self.events = [e for e in self.events if e["kind"] != "tone"]
            self.events.append(
                dict(
                    kind="capture",
                    ms=self.end,
                    profile=code,
                    cue=features,
                    **self.action,
                )
            )
        if self.profile is None or not 280 <= self.end <= 440:
            return
        self.grip_trace.append(self.drift)
        if not isfinite(self.drift) or self.drift < 0:
            raise ValueError("Bad grip feedback")
        _, cents, db, rho, f = self.samples[-1]
        if (
            self.drift >= 1.5
            or cents is None
            or abs(cents) > 35
            or db < -38
            or rho < 0.80
        ):
            return
        # Filter two observations. Slew-limit load while preserving the existing
        # velocity pulse and release. Hold the last trim after the transient.
        mean = (f + self.samples[-2][-1]) / 2
        requested = self.profile[3] * max(0.0, 0.45 - mean)
        change = min(0.012, max(-0.012, requested - self.trim))
        if abs(change) < 0.001:
            return
        self.old_trim, self.trim = self.trim, self.trim + change
        self.trim_ms = self.end
        self.events.append(
            dict(
                kind="trim",
                ms=self.end,
                fundamental=mean,
                drift_mm=self.drift,
                trim_N=self.trim,
            )
        )

    def control(self, k, load, speed):
        base, speed, bias = super().control(k, load, speed)
        if self.profile is None:
            return base, speed, bias
        # Parent handles pitch, balanced speed and volume. Replace only the
        # pressure envelope, shortening the dip for fast recapture profiles.
        t = k - DECIDE_MS
        tail = self.b.duration * 1000 - k
        span = self.profile[4]
        edge = min(12, span / 2)
        release = ramp(t / edge) * ramp((span - t) / edge)
        settle = ramp((t - span) / 22) * ramp((tail - 90) / 70)
        trim = self.old_trim + (self.trim - self.old_trim) * ramp(
            (k - self.trim_ms) / 20
        )
        target = max(0.05, min(0.255, self.profile[1] + trim))
        return load + (0.02 - load) * release + (target - load) * settle, speed, bias
