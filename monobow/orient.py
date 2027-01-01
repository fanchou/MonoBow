"""Orient the wrist from a directed range observation in the rack plane."""

from dataclasses import asdict, dataclass, replace
from math import asin, atan2, cos, hypot, pi, sin

import numpy as np

from .acquire import MAX_HEADING_DEG
from .arms import (
    BOUNDS,
    BOW,
    ELBOW_TRIM,
    FOREARM_RADIUS,
    FROG,
    WRIST_TRIM,
    numbers,
    pitch,
)
from .depth import FROG_TOP, locate_oriented
from .pickup import REST, RackRecontact, Y, Z
from .seek import HOME, PARK, Miss, Reach, SeekBow, Skill

PIVOT = np.array([FROG[0], Y, Z])


def turn(angle):
    c, s = cos(angle), sin(angle)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def supports():
    rests = REST.copy()
    for sign, suffix in [(-1, "left"), (1, "right")]:
        rests["tip_" + suffix] = (
            "shaft",
            [-0.085, Y + sign * 0.00565, Z + 0.008],
            [0.005, 0.002, 0.009],
        )
        rests["end_" + suffix] = (
            "pommel",
            [0.398, Y + sign * 0.00815, Z + 0.013],
            [0.007, 0.002, 0.007],
        )
    return rests


class OrientedBow(SeekBow):
    adaptive_trim = True

    def __init__(self, offset=(0.0, 0.0, 0.0), skill=None, *, rack_yaw=0):
        if not np.isfinite(rack_yaw):
            raise ValueError("Non-finite fixture angle")
        self.rack_yaw = float(rack_yaw)
        super().__init__(offset, skill or Skill())

    def assembly(self, xml):
        rot = turn(self.rack_yaw)
        rests = supports()
        self.rests = {
            name: (part, (PIVOT + self.offset + rot @ (pos - PIVOT)).tolist(), size)
            for name, (part, pos, size) in rests.items()
        }
        super().assembly(xml)
        for name in self.rests:
            xml.find(f"worldbody/geom[@name='{name}']").set(
                "quat", numbers([cos(self.rack_yaw / 2), 0, 0, sin(self.rack_yaw / 2)])
            )

    def reset_bow(self):
        super().reset_bow()
        self.d.qpos[:3] = PIVOT + self.offset - turn(self.rack_yaw)[:, 0] * FROG[0]
        self.d.qpos[3:7] = [cos(self.rack_yaw / 2), 0, 0, sin(self.rack_yaw / 2)]

    def detect(self, sensor):
        return locate_oriented(sensor)

    def scan(self, sensor):
        self.found = self.detect(sensor)
        self.yaw = self.found.yaw
        self.target = (
            np.array(self.found.center)
            + turn(self.yaw) @ [0, FROG[1], FROG[2] - FROG_TOP]
            - FROG
        )
        self.planner = Reach(PARK, self.target, self.skill)
        self.planner.duration = max(self.planner.duration, abs(self.yaw) * 1.7)
        self.posture, self.options = select(self.planner, self.yaw)
        self.lift = self.posture.lift
        self.angle = 0.0

    def carry(self, u):
        self.angle = self.yaw * (1 - self.posture.departure(u))
        return self.posture.point(self.target, u)

    def preparation(self):
        return dict(
            super().preparation(), posture=asdict(self.posture), options=self.options
        )

    def wrist_drive(self, pos):
        if self.phase == "reach":
            self.angle = self.yaw * self.transition(
                self.planner.progress / self.skill.lead
            )
        if not self.angle:
            return super().wrist_drive(pos)
        q = self.ref.copy()
        q[:7] = wrist_ik(pos + FROG, self.angle, self.posture.swivel * self.angle)
        return q, pos + FROG + turn(self.angle) @ (self.com - FROG)

    def hand_aligned(self):
        axes = self.d.site_xmat[self.arm_sites[0]].reshape(3, 3)
        return np.linalg.norm(axes - turn(self.angle)) < 0.003

    def audit_hand(self, trace, plan):
        report = super().audit_hand(trace, plan)
        report["hand_geometry"]["rack_yaw"] = self.rack_yaw
        return report


def wrist_ik(pt, angle, swivel):
    """Rotate the positive elbow branch around the shoulder-to-wrist line.
    Solve the last three hinges by matching the wrist roll axis, then roll.
    """
    try:
        a, b, _, f, *_ = BOW.solve(*pt, 0)
    except ValueError as e:
        raise Miss("unreachable wrist position") from e
    upper = turn(a) @ pitch(-b)
    twist = 0.0
    if swivel:
        v = BOW.frame.T @ (pt - BOW.base)
        v /= np.linalg.norm(v)
        x, y, z = v
        cross = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
        upper = (
            np.eye(3) + sin(swivel) * cross + (1 - cos(swivel)) * (cross @ cross)
        ) @ upper
        a = atan2(upper[1, 0], upper[0, 0])
        b = asin(upper[2, 0])
        twist = atan2(upper[2, 1], upper[2, 2])
    base = BOW.frame @ upper @ pitch(f + BOW.offset)
    desired = base.T @ turn(angle)
    w = desired[:, 1]
    vx, vy, vz = BOW.frame[1]
    res = w[1] / hypot(vx, vy)
    if abs(res) >= 0.99999:
        raise Miss("wrist singularity")
    deviation = atan2(vy, -vx) - asin(res)
    wx = cos(deviation) * vx - sin(deviation) * vy
    flex = atan2(vz, wx) - atan2(w[2], w[0])
    flex = (flex + pi) % (2 * pi) - pi
    residual = (pitch(flex) @ turn(deviation) @ BOW.frame.T).T @ desired
    roll = atan2(residual[0, 2], residual[0, 0])
    joints = (a, b, twist, f, flex, deviation, roll)
    if any(not lo < q < hi for q, (lo, hi) in zip(joints, BOUNDS, strict=True)):
        raise Miss("outside joint limits")
    return joints


@dataclass(frozen=True)
class Posture:
    swivel: float
    lift: float
    side: float

    def departure(self, u):
        # Wait for vertical clearance over the open supports. Solve for
        # the rising crossing of the carry arc, reserving 5 mm above them.
        threshold = (0.032 / self.lift) ** (1 / 3)
        start = (1 - (1 - threshold) ** 0.5) / 2
        return SeekBow.transition((u - start) / (1 - start))

    def point(self, target, u):
        v = self.departure(u)
        pt = target + (HOME - target) * v
        pt[0] -= self.side * 4 * v * (1 - v)
        pt[2] += self.lift * 64 * (u * (1 - u)) ** 3
        return pt


def assess(reach, angle, posture):
    # Arm redundancy permits several elbow locations for the same grip pose.
    # Rank only paths with positive flexion, joint reserves and rack clearance.
    samples = []
    for u in np.linspace(0.0, 1.0, 25):
        samples.append(
            (reach.at(u) + FROG, angle * SeekBow.transition(u / reach.skill.lead))
        )
    for u in np.linspace(0.0, 1.0, 61):
        samples.append(
            (posture.point(reach.goal, u) + FROG, angle * (1 - posture.departure(u)))
        )
    q = np.array([wrist_ik(pt, t, posture.swivel * t) for pt, t in samples])
    low, high = np.array(BOUNDS).T
    margin = float(np.minimum(q - low, high - q).min())
    if margin < 0.025:
        raise Miss("joint reserve")
    wrist = np.array([pt for pt, _ in samples])
    yaw, lift = q[:, :2].T
    direction = np.column_stack(
        [np.cos(lift) * np.cos(yaw), np.cos(lift) * np.sin(yaw), np.sin(lift)]
    )
    elbow = BOW.base + BOW.u * (direction @ BOW.frame.T)
    along = np.linspace(ELBOW_TRIM, BOW.v - WRIST_TRIM, 56) / BOW.v
    axis = elbow[:, None, :] + along[None, :, None] * (wrist - elbow)[:, None, :]
    local = (axis - (reach.goal + FROG)) @ turn(angle) + PIVOT + [0, FROG[1], FROG[2]]
    gap = min(
        float(
            np.linalg.norm(np.maximum(abs(local - pos) - size, 0), axis=2).min()
            - FOREARM_RADIUS
        )
        for _, pos, size in supports().values()
    )
    if gap < 0.006:
        raise Miss("forearm clearance")
    work = float(np.linalg.norm(np.diff(q, axis=0), axis=1).sum())
    cost = work + 0.035 / margin + 0.001 / gap + 1.5 * posture.side + posture.lift
    return dict(cost=cost, gap_mm=1000 * gap, margin_deg=float(np.rad2deg(margin)))


def select(reach, angle):
    # Keep picks inside the validated range, including subpixel error at its ends.
    if abs(angle) > np.deg2rad(MAX_HEADING_DEG) + 2e-5:
        raise Miss("orientation outside tested reach envelope")
    options = []
    best = None
    coarse = (0.0, 0.5, 1.0, 1.45)
    midpoints = tuple((a + b) / 2 for a, b in zip(coarse[:-1], coarse[1:], strict=True))
    for swivel in (*coarse, *midpoints):
        if swivel == midpoints[0] and best is not None:
            break
        for side in (0.025, 0.055, 0.085):
            p = Posture(
                swivel, min(0.16, max(0.10, reach.skill.clearance + 0.025)), side
            )
            try:
                result = assess(reach, angle, p)
            except Miss as e:
                result = dict(reason=str(e))
            options.append(dict(**asdict(p), **result))
            if "cost" in result and (best is None or best[0] > result["cost"]):
                best = result["cost"], p
    if best is None:
        raise Miss("no feasible grasp posture")
    return best[1], options


def rehearse(offset, skill, rack_yaw):
    """Discard a rejected simulation. Only change finger load after recontact.

    No retry on other impacts, uncertain headings, IK or joint violations.
    The caller freezes the chosen load for a fresh take.
    """
    failures = []
    for change in (0.0, 0.4, -0.4):
        force = skill.squeeze if not change else round(skill.squeeze + change, 1)
        if not 3.6 <= force <= 6:
            continue
        try:
            rig = OrientedBow(offset, replace(skill, squeeze=force), rack_yaw=rack_yaw)
            return rig, failures
        except Miss as exc:
            if not isinstance(exc.__cause__, RackRecontact):
                raise
            failures.append(dict(squeeze=force, reason=str(exc)))
    raise Miss("No clean release after grip calibration")
