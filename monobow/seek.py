"""Learn contact-safe reaches from measured depth and tactile feedback."""

from dataclasses import asdict, dataclass
from math import hypot

import mujoco as mj
import numpy as np

from .arms import FROG
from .depth import FROG_TOP, depth_sensor, locate
from .pickup import RATE, REST, SAMPLE, PickupBow, rack
from .reach import ReachBow
from .string import LENGTH
from .violin import tangent

PARK = np.array([0.073, 0.664, 0.237])
HOME = np.array([0.0, LENGTH - 0.055, tangent(0) + 0.004])


@dataclass(frozen=True)
class Skill:
    lead: float = 1.0
    clearance: float = 0.0
    squeeze: float = 4.8
    speed: float = 0.72


class Miss(RuntimeError):
    """A rejected MuJoCo attempt. Never resume integration from a collision."""


def travel_time(distance, speed):
    # Peak velocity and peak acceleration of a minimum-jerk displacement.
    return max(1.875 * distance / speed, (5.78 * distance / 10) ** 0.5, 0.04)


@dataclass
class Reach:
    """A path generator with only a depth observation, skill and wrist feedback."""

    start: np.ndarray
    goal: np.ndarray
    skill: Skill
    ticks: float = 0
    rate: float = 1

    def __post_init__(self):
        self.travel = self.goal - self.start
        self.length = float(np.linalg.norm(self.travel))
        self.duration = travel_time(self.length, self.skill.speed)

    def step(self, measured, last):
        # Follow the arm, not a deadline. Limit the rate change when joint
        # tracking lags. A blocked arm cannot advance into finger closure.
        error = hypot(*(measured - last))
        desired = max(0.0, min(1.0, (0.002 - error) / 0.001))
        self.rate += max(-0.0125, min(0.0125, desired - self.rate))
        u = self.ticks / RATE / self.duration
        self.ticks += self.rate
        ease = ReachBow.transition
        xy = ease(u / self.skill.lead)
        ref = self.start + self.travel * [xy, xy, ease(u)]
        return ref, u >= 1 and hypot(*(measured - self.goal)) < 0.0003


class SeekBow(PickupBow):
    prepare_steps = 3 * RATE
    learned_pickup = True

    def __init__(self, offset=(0.0, 0.0, 0.0), skill=Skill()):
        if not (
            0.45 <= skill.lead <= 1
            and 0 <= skill.clearance <= 0.16
            and 3.6 <= skill.squeeze <= 6
            and 0.45 <= skill.speed <= 1.0
        ):
            raise ValueError("Unsafe pickup parameters")
        self.skill = skill
        self.offset = np.asarray(offset, dtype=float)
        if self.offset.shape != (3,) or not np.isfinite(self.offset).all():
            raise ValueError("Expected three finite displacements")
        self.rests = {
            name: (part, (np.array(pos) + self.offset).tolist(), size)
            for name, (part, pos, size) in REST.items()
        }
        super().__init__()

    def assembly(self, xml):
        rack(xml, self.rests)

    def reset_bow(self):
        super().reset_bow()
        self.d.qpos[:3] += self.offset

    def initial_pose(self):
        ReachBow.initial_pose(self)
        x, y, z = PARK
        return LENGTH - y, z, 0, x, 0, 0

    def setup_grip(self, add):
        super().setup_grip(add)
        self.last_wrist = PARK.copy()
        self.phase = "scan"
        self.events = {"scan": 0}
        self.streak = 0
        self.squeeze = self.skill.squeeze
        self.entry_error = 0.0
        self.in_air = False

    def closed(self, k):
        return self.phase in ("carry", "ready")

    def clear(self, k):
        return self.in_air

    def enter(self, phase, k):
        self.phase = phase
        self.events[phase] = k
        self.streak = 0

    def settle(self, k):
        d = self.d
        self.before = d.qpos.copy()  # used only by the replay recorder
        if k == 0:
            mj.mj_forward(self.m, d)
            self.found = locate(depth_sensor(self.m, d))
            self.target = np.array(self.found.center) - [FROG[0], 0, FROG_TOP]
            self.planner = Reach(PARK, self.target, self.skill)
            self.approach = self.planner.length
        current = d.site_xpos[self.arm_sites[0]] - FROG
        s = self.skill
        ease = self.transition
        now = (k - self.events[self.phase]) / RATE
        if self.phase == "scan":
            self.servo(PARK, 0, 0)
            if k >= self.found.views * SAMPLE:
                self.enter("reach", k + 1)
        elif self.phase == "reach":
            p, arrived = self.planner.step(current, self.last_wrist)
            if current[2] - self.target[2] <= FROG_TOP:
                self.entry_error = max(
                    self.entry_error, float(np.linalg.norm((current - self.target)[:2]))
                )
            self.servo(p, 0, 0)
            if arrived:
                self.enter("grasp", k + 1)
        elif self.phase == "grasp":
            close = ease(now / 0.11)
            self.servo(self.target, close, ease(self.streak / 240))
            if self.streak >= 240 and self.rest_count and close >= 1:
                self.duration = travel_time(
                    float(np.linalg.norm(HOME - self.target)) + 2 * s.clearance, s.speed
                )
                self.enter("carry", k + 1)
            elif now > 0.24:
                raise Miss("grasp: no sustained five-finger opposition")
        elif self.phase == "carry":
            u = min(1.0, now / self.duration)
            bump = 64 * (u * (1 - u)) ** 3
            p = self.target + (HOME - self.target) * ease(u)
            p[0] -= s.clearance * bump * 0.25
            p[2] += s.clearance * bump
            self.servo(p, 1, 1)
            if u >= 1 and np.linalg.norm(current - HOME) < 0.00035 and self.in_air:
                self.enter("ready", k + 1)
        else:
            self.servo(HOME, 1, 1)
            if now > 0.10 and (k + 1) % (RATE // 20) == 0:
                self.prepared = True
                self.prepare_steps = k + 1
                n = (k + 1) // SAMPLE
                self.pick_trace = self.pick_trace[:n]
                self.rest_load = self.rest_load[:n]

    def inspect(self, row, wrench):
        try:
            result = super().inspect(row, wrench)
        except RuntimeError as e:
            if not self.preparing:
                raise
            raise Miss(f"{self.phase}: {e}") from e
        if not self.preparing:
            return result
        if self.phase == "reach" and max(self.pressures) > 0:
            raise Miss("reach: touched frog before closing")
        if self.phase == "grasp":
            self.streak = self.streak + 1 if self.holding else 0
        if self.phase == "carry" and not self.in_air:
            # Require a contact-free interval, including transient bounces.
            if self.count - 1 - max(self.last_rest, self.events["carry"]) >= 80:
                self.in_air = True
                self.events["free"] = self.count - 1
        return result

    def setup(self):
        super().setup()
        if not self.prepared or not self.in_air:
            raise Miss(f"{self.phase}: timed out")

    def preparation(self):
        return {
            **super().preparation(),
            "search": asdict(self.found),
            "events": self.events,
            "skill": asdict(self.skill),
        }


def seeking_factory(profile, offset):
    """Bind a world layout and frozen parameters. Each new simulation starts with a fresh scan."""
    skill = Skill(**profile["skill"])

    class TrainedBow(SeekBow):
        def __init__(self):
            super().__init__(offset, skill)

        def preparation(self):
            data = super().preparation()
            data["scene_offset"] = self.offset.tolist()
            if "history" in profile:
                data["training"] = profile["history"]
                data["selected"] = profile["selected"]
            return data

    return TrainedBow
