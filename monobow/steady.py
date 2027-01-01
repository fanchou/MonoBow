"""Contact-aware free bow. Measure grip stability at every integration step."""

from dataclasses import dataclass, fields, replace
from math import hypot

import numpy as np

from .freebow import FreeBow
from .grip import GripGesture
from .hand import SUBSTEPS
from .physics import HZ


@dataclass(frozen=True)
class SupportedStroke(GripGesture):
    # Transient grip increment, in N, for changing strings in free flight.
    brace: float = 0.0
    brace_rise_ms: int = 12
    roll_scale: float = 1.0


@dataclass(frozen=True)
class ReleaseStroke(SupportedStroke):
    """Prepare the next crossing while lifting the bow off this string."""

    release_force: float = 4.8
    release_balance: float = 0.0


def prepare_release(b, force, balance):
    return ReleaseStroke(
        **{
            f.name: getattr(b, f.name)
            for f in fields(SupportedStroke)
            if hasattr(b, f.name)
        },
        release_force=force,
        release_balance=balance,
    )


def recover(action, previous):
    """Generate gentler approaches from the current hand, independent of the score."""
    step = previous.stroke.distance - action.stroke.distance if previous else 0.0
    base = {f.name: getattr(action, f.name) for f in fields(GripGesture)}
    for force, fraction in ((1.7, 0.5), (1.7, 0.0), (1.0, 0.5), (1.7, 1.0)):
        stroke = replace(
            action.stroke, distance=action.stroke.distance + fraction * step
        )
        yield SupportedStroke(**{**base, "stroke": stroke}, brace=force)


class SteadyBow(FreeBow):
    require_pads = True
    reserve = 0.00125

    def reset_bow(self):
        super().reset_bow()
        self.pad_minimum = np.full(5, np.inf)
        self.pad_steps = self.unloaded = 0
        self.drift_peak = 0.0
        self.worst_drift = 0.0
        self.brace = 0.0
        self.release_grip = None

    def play(self, b, **kw):
        self.release_grip = None
        if isinstance(b, ReleaseStroke):
            if not (3.6 <= b.release_force <= 6 and -0.07 <= b.release_balance <= 0.07):
                raise ValueError("Unsafe release grip")
            self.release_grip = (b.release_force, b.release_balance)
        self.brace = getattr(b, "brace", 0.0)
        self.rise = getattr(b, "brace_rise_ms", 12)
        self.roll_scale = getattr(b, "roll_scale", 1.0)
        if not (
            0 <= self.brace <= 1.7
            and 2 <= self.rise <= 12
            and 1 <= self.roll_scale <= 1.2
        ):
            raise ValueError("Out of range grip transient")
        self.unloaded = 0
        self.first_unload = None
        self.stroke_start = self.pad_steps
        self.lowest = np.full(5, np.inf)
        self.drift_peak = 0.0
        out = super().play(b, **kw)
        self.pad_minimum = np.minimum(self.pad_minimum, self.lowest)
        self.worst_drift = max(self.worst_drift, self.drift_peak)
        return out

    def crossing(self, delta):
        nominal = super().crossing(delta)
        # A slower roll also needs more time above the string. Starting
        # descent on the old clock would cause a large normal impulse.
        self.nominal_time = nominal * self.roll_scale
        return nominal * (1 + 0.12 * self.brace / 1.7) * self.roll_scale

    def approach_delay(self, transition_time):
        # The grip pulse uses the hover margin. Slower rolling delays landing.
        return super().approach_delay(self.nominal_time)

    def move_arms(self, k):
        if self.release_grip and k >= self.duration * HZ - 74:
            # Keep the attack and sustain. Ramp over 60 ms, then hold the
            # actual new squeeze and balance into the next stroke.
            u = self.transition((k - self.duration * HZ + 74) / 60)
            self.squeeze, self.balance = (
                a + (b - a) * u
                for a, b in zip(self.goal, self.release_grip, strict=True)
            )
            self.set_grip(self.squeeze)
        if not self.brace or k > 160:
            return super().move_arms(k)
        # Raise the normal load before the wrist rolls and give the little
        # finger more leverage. Remove the transient before steady bowing.
        pulse = (
            self.brace
            * self.transition(k / self.rise)
            * (1 - self.transition((k - 65) / 95))
        )
        load, share = self.squeeze, self.balance
        self.squeeze = min(6.0, load + pulse)
        self.balance = max(-0.07, share - 0.03 * pulse)
        self.set_grip(self.squeeze)
        super().move_arms(k)
        self.squeeze, self.balance = load, share

    def inspect(self, row, wrench):
        support = super().inspect(row, wrench)
        if not self.preparing:
            self.pad_steps += 1
            self.lowest = np.minimum(self.lowest, self.pressures)
            if min(self.pressures) <= 0:
                if self.first_unload is None:
                    self.first_unload = self.pad_steps - self.stroke_start
                self.unloaded += 1
            end, mount = self.arm_sites[:2]
            delta = self.d.site_xpos[end] - self.d.site_xpos[mount]
            self.drift_peak = max(self.drift_peak, hypot(*delta))
        return support

    def valid_grip(self):
        return super().valid_grip() and self.unloaded == 0 and self.drift_peak < 0.002

    def audit_hand(self, trace, plan):
        report = super().audit_hand(trace, plan)
        if (
            self.pad_steps != len(trace) * SUBSTEPS
            or not np.isfinite(self.pad_minimum).all()
            or min(self.pad_minimum) <= 0
            or self.worst_drift >= 0.002
        ):
            raise ValueError("Missing grip samples or unsafe grip")
        report["pad_safety"] = dict(
            hz=HZ * SUBSTEPS,
            steps=self.pad_steps,
            min_digit_N=self.pad_minimum.tolist(),
            max_drift_m=self.worst_drift,
            braced=sum(getattr(b, "brace", 0) > 0 for b in plan),
        )
        return report
