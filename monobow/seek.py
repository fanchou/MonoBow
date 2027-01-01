"""Learn contact-safe reaches from measured depth and tactile feedback."""

from dataclasses import asdict, dataclass
from math import hypot

import mujoco as mj
import numpy as np

from .arms import BOW, ELBOW_TRIM, FOREARM_RADIUS, FROG, WRIST_TRIM
from .depth import FROG_TOP, depth_sensor, locate
from .pickup import RATE, REST, SADDLE_HALF, SADDLE_OFFSET, SAMPLE, PickupBow, rack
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

    def at(self, u):
        ease = ReachBow.transition
        xy = ease(u / self.skill.lead)
        return self.start + self.travel * [xy, xy, ease(u)]

    def step(self, measured, last):
        # Follow the arm, not a deadline. Limit the rate change when joint
        # tracking lags. A blocked arm cannot advance into finger closure.
        error = hypot(*(measured - last))
        desired = max(0.0, min(1.0, (0.002 - error) / 0.001))
        self.rate += max(-0.0125, min(0.0125, desired - self.rate))
        u = self.ticks / RATE / self.duration
        self.ticks += self.rate
        self.progress = u
        ref = self.at(u)
        return ref, u >= 1 and hypot(*(measured - self.goal)) < 0.0003


def carry_point(target, clearance, u):
    bump = 64 * (u * (1 - u)) ** 3
    p = target + (HOME - target) * ReachBow.transition(u)
    p[0] -= clearance * bump * 0.25
    p[2] += clearance * bump
    return p


def forearm_gap(target, clearance):
    """Predict capsule-to-saddle clearance in the observed frog frame.

    The saddle dimensions and its relation to the seated bow are known.
    No simulator poses enter the plan. Sampling is a planning heuristic,
    with actual collisions still checked at every integration step.
    """
    wrist = (
        np.array([carry_point(target, clearance, i / 200) for i in range(201)]) + FROG
    )
    yaw, lift = np.array([BOW.solve(*pt, 0)[:2] for pt in wrist]).T
    direction = np.column_stack(
        (np.cos(lift) * np.cos(yaw), np.cos(lift) * np.sin(yaw), np.sin(lift))
    )
    elbow = BOW.base + BOW.u * (direction @ BOW.frame.T)
    along = np.linspace(ELBOW_TRIM, BOW.v - WRIST_TRIM, 160) / BOW.v
    axis = elbow[:, None, :] + along[None, :, None] * (wrist - elbow)[:, None, :]
    outside = np.maximum(np.abs(axis - (target + SADDLE_OFFSET)) - SADDLE_HALF, 0)
    return float(np.linalg.norm(outside, axis=2).min() - FOREARM_RADIUS)


def plan_lift(target, clearance):
    """Try the learned lift first. Increase only when the arm needs room."""
    while True:
        try:
            if forearm_gap(target, clearance) >= 0.003:
                return clearance
        except ValueError as exc:
            raise Miss("carry: unreachable lift") from exc
        if clearance >= 0.16:
            raise Miss("carry: no clear lift within the allowed travel")
        clearance = min(0.16, clearance + 0.01)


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
        self.check_palm()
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

    def scan(self, sensor):
        self.found = locate(sensor)
        self.target = np.array(self.found.center) - [FROG[0], 0, FROG_TOP]
        self.lift = plan_lift(self.target, self.skill.clearance)
        self.planner = Reach(PARK, self.target, self.skill)

    def carry(self, u):
        return carry_point(self.target, self.lift, u)

    def hand_aligned(self):
        return True

    def settle(self, k):
        d = self.d
        self.before = d.qpos.copy()  # used only by the replay recorder
        if k == 0:
            mj.mj_forward(self.m, d)
            self.scan(depth_sensor(self.m, d))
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
            if arrived and self.hand_aligned():
                self.enter("grasp", k + 1)
        elif self.phase == "grasp":
            close = ease(now / 0.11)
            self.servo(self.target, close, ease(self.streak / 240))
            if self.streak >= 240 and self.rest_count and close >= 1:
                self.duration = travel_time(
                    float(np.linalg.norm(HOME - self.target)) + 2 * self.lift, s.speed
                )
                self.enter("carry", k + 1)
            elif now > 0.24:
                raise Miss("grasp: no sustained five-finger opposition")
        elif self.phase == "carry":
            u = min(1.0, now / self.duration)
            self.servo(self.carry(u), 1, 1)
            if (
                u >= 1
                and np.linalg.norm(current - HOME) < 0.00035
                and self.in_air
                and self.hand_aligned()
            ):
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
            **({"lift_m": self.lift} if self.lift != self.skill.clearance else {}),
            "events": self.events,
            "skill": asdict(self.skill),
        }


def seeking_factory(profile, offset, *, rack_yaw=None):
    """Bind a world layout and frozen parameters. Each new simulation starts with a fresh scan."""
    skill = Skill(**profile["skill"])

    base = SeekBow
    options = {}
    if rack_yaw is not None:
        from .orient import OrientedBow

        base = OrientedBow
        options["rack_yaw"] = float(rack_yaw)

    class TrainedBow(base):
        def __init__(self):
            super().__init__(offset, skill, **options)

        def preparation(self):
            data = super().preparation()
            data.update(options)
            if "rack_seed" in profile:
                data["rack_seed"] = profile["rack_seed"]
            if profile.get("failed_trials"):
                data["failed_trials"] = profile["failed_trials"]
            data["scene_offset"] = self.offset.tolist()
            if "history" in profile:
                data["training"] = profile["history"]
                data["selected"] = profile["selected"]
            return data

    return TrainedBow
