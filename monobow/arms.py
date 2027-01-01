"""Serial, torque-limited arms coupled to the guided frog and finger carriage.

All lengths are in the violin's SI frame. The arm motors share loads with
the existing fine-positioning stages. The two welds are solved alongside
the wire contacts at every substep, including the microphone probes.
"""

from math import acos, atan2, cos, hypot, sin
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np

from .dexterous import HAND_FIELDS, WRIST, HandViolin, model
from .hand import SUBSTEPS
from .physics import HZ, smooth
from .string import LENGTH
from .violin import tangent

SCALE = 154 / LENGTH
WELD_SCALE = 0.055  # converts rotational residuals to solver length units
PEDESTAL_RISE = 65  # stage millimetres, shared with the web scene
MOUNT_TOLERANCE = 0.00006
ROTATION_TOLERANCE = sin(np.deg2rad(1.0) / 2)
# The stage has a mirrored display frame (the peg box is screen right).
STAGE = np.array(
    [
        [-0.03776372, -0.91780319, 0.39523564],
        [-0.99828814, 0.01697253, -0.05597074],
        [-0.04466197, 0.39667271, 0.91687298],
    ]
)
ORIGIN = np.array([79, 215, 114]) + STAGE.T @ np.array([0.0, -148.0, 22.45])


def physical(p):
    return STAGE @ (p - ORIGIN) / SCALE


def numbers(values):
    return " ".join(str(float(x)) for x in values)


def unit(x):
    return x / np.linalg.norm(x)


def quat(rotation):
    q = np.empty(4)
    mj.mju_mat2Quat(q, np.ascontiguousarray(rotation).ravel())
    return numbers(q)


def pitch(theta):
    c, s = cos(theta), sin(theta)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


JOINTS = (
    "shoulder_yaw",
    "shoulder_lift",
    "shoulder_twist",
    "elbow",
    "wrist_flex",
    "wrist_deviation",
    "wrist_roll",
)
BOUNDS = (
    (-1.3, 1.3),
    (-1.35, 1.5),
    (-0.9, 0.9),
    (0.14, 2.56),
    (-1.30, 1.30),
    (-1.2, 1.2),
    (-1.1, 1.1),
)
FOREARM_RADIUS = 0.037
ELBOW_TRIM, WRIST_TRIM = 0.022, 0.064
FROG = (0.33, 35 / SCALE, 2 / SCALE)
NATIVE = 10 + len(HAND_FIELDS)
JOINT_START = 35
ACT_START = 25


class Chain:
    def __init__(self, side, base, pole, neutral, lengths):
        self.side = side
        self.base = physical(base)
        self.u, self.v = lengths
        z = unit(np.array(pole))
        y = unit(np.cross(z, np.subtract(neutral, self.base)))
        self.frame = np.stack([np.cross(y, z), y, z], axis=1)
        self.axes = self.frame.T.tolist()
        self.origin = self.base.tolist()
        self.offset = 0
        self.offset = self.solve(*neutral, 0)[4]

    def solve(self, x, y, z, roll):
        # Pick the positive elbow branch. The reference is sent only to
        # actuators. Only initial assembly sets the actual joint positions.
        ox, oy, oz = self.origin
        x, y, z = x - ox, y - oy, z - oz
        (a, b, c), (d, e, f), (g, h, i) = self.axes
        X, Y, Z = a * x + b * y + c * z, d * x + e * y + f * z, g * x + h * y + i * z
        r = hypot(X, Y, Z)
        u, v = self.u, self.v
        if not abs(u - v) < r < u + v:
            raise ValueError(f"{self.side} unreachable at {r:.5f} m")
        yaw = atan2(Y, X)
        lift = atan2(Z, hypot(X, Y)) + acos((u * u + r * r - v * v) / (2 * u * r))
        flex = acos((r * r - u * u - v * v) / (2 * u * v))
        return yaw, lift, 0.0, flex, lift - flex - self.offset, -yaw, roll

    def append(self, xml):
        tag = self.side
        world = xml.find("worldbody")

        def body(parent, suffix, pos, rot):
            return ET.SubElement(
                parent, "body", name=tag + suffix, pos=numbers(pos), quat=quat(rot)
            )

        upper = body(world, "_upper", self.base, self.frame)
        fore = body(upper, "_fore", (self.u, 0, 0), np.eye(3))
        wrist = body(fore, "_wrist", (self.v, 0, 0), pitch(self.offset))
        for k, (owner, axis) in enumerate(
            zip(
                [upper] * 3 + [fore] + [wrist] * 3,
                [
                    (0, 0, 1),
                    (0, -1, 0),
                    (1, 0, 0),
                    (0, 1, 0),
                    (0, 1, 0),
                    (0, 0, 1),
                    self.frame[1],
                ],
                strict=True,
            )
        ):
            name = tag + "_" + JOINTS[k]
            ET.SubElement(
                owner,
                "joint",
                type="hinge",
                name=name,
                axis=numbers(axis),
                range=numbers(BOUNDS[k]),
                armature=".00012",
            )
            kp, kv, cap = [
                (90, 1.1, 16),
                (90, 1.1, 16),
                (40, 0.42, 9),
                (60, 0.64, 12),
                (10, 0.04, 4),
                (10, 0.04, 4),
                (8, 0.035, 3),
            ][k]
            ET.SubElement(
                xml.find("actuator"),
                "position",
                joint=name,
                kp=str(kp),
                kv=str(kv),
                forcerange=numbers((-cap, cap)),
            )

        def geom(parent, name, r, mass, **kw):
            ET.SubElement(
                parent,
                "geom",
                name=tag + name,
                size=str(r),
                mass=str(mass),
                contype="16",
                conaffinity="127" if tag == "neck" or parent is upper else "63",
                **kw,
            )

        geom(
            upper,
            "_humerus",
            0.040,
            0.125,
            type="capsule",
            fromto=numbers((0.05, 0, 0, self.u - 0.022, 0, 0)),
        )
        geom(fore, "_elbow_hub", 0.047, 0.036, type="sphere")
        geom(
            fore,
            "_radius",
            FOREARM_RADIUS,
            0.090,
            type="capsule",
            fromto=numbers((ELBOW_TRIM, 0, 0, self.v - WRIST_TRIM, 0, 0)),
        )
        geom(wrist, "_bearing", 0.035 if tag == "bow" else 0.022, 0.018, type="sphere")
        ET.SubElement(
            wrist, "site", name=tag + "_end", size=".001", quat=quat(self.frame.T)
        )
        tool = "bow" if tag == "bow" else "palm"
        ET.SubElement(
            world.find(f'.//body[@name="{tool}"]'),
            "site",
            name=tag + "_mount",
            size=".001",
            pos=numbers(FROG if tag == "bow" else WRIST),
        )
        ET.SubElement(
            xml.find("equality"),
            "weld",
            site1=tag + "_end",
            site2=tag + "_mount",
            torquescale=str(WELD_SCALE),
            solref=".0007 1",
            solimp=".98 .995 .0001",
        )
        if tag == "neck":
            # The two mating halves of the same wrist bearing.
            ET.SubElement(
                xml.find("contact"), "exclude", body1="palm", body2="neck_wrist"
            )


BOW = Chain("bow", [-83, 160, 8], [0.04, 1, 0.39], (0.33, 0.35, 0.010), (0.383, 0.4))
NECK = Chain(
    "neck", [83, 160, 8], [-0.12, -0.13, -1], WRIST, (118 / SCALE, 116 / SCALE)
)
ARMS = (BOW, NECK)


def assembly(xml):
    ET.SubElement(xml, "equality")
    for chain in ARMS:
        chain.append(xml)
    world = xml.find("worldbody")
    for label, pos, size in [
        ("chest", (0, 150, 0), (55, 44, 39)),
        ("face", (0, 278, 0), (66, 40, 50)),
        ("column", (0, 85, 0), (32, 35, 32)),
        ("floor", (0, -PEDESTAL_RISE - 21, 0), (600, 21, 600)),
    ]:
        ET.SubElement(
            world,
            "geom",
            name=label,
            type="box",
            pos=numbers(physical(pos)),
            size=numbers(np.array(size) / SCALE),
            quat=quat(STAGE @ np.diag([-1, 1, 1])),
            contype="32",
            conaffinity="16",
        )
    # Right glove and pommel. The frog is fastened to its own wrist.
    grip = world.find('.//body[@name="bow"]')
    ET.SubElement(
        grip,
        "geom",
        name="grip",
        type="box",
        size=".036 .027 .022",
        pos=".330 .036 .015",
        mass="0",
        contype="64",
        conaffinity="39",
    )
    ET.SubElement(
        grip,
        "geom",
        name="pommel",
        type="capsule",
        fromto=".310 0 .018 .407 0 .018",
        size=".006",
        mass="0",
        contype="64",
        conaffinity="39",
    )
    return xml


def command(distance, height, roll, travel, shift, give):
    x, y, z = FROG
    x += travel
    c, s = cos(roll), sin(roll)
    return (
        *BOW.solve(x * c + z * s, LENGTH - distance + y, height + z * c - x * s, roll),
        *NECK.solve(WRIST[0], WRIST[1] + shift, WRIST[2] + give, 0),
    )


class DualViolin(HandViolin):
    """Each 1 kHz command is held for four 250 µs physics steps.

    Bound hair travel for the finite arm span and slow down wide string
    crossings. The bow-pressure loop still closes on measured normal force.
    """

    columns = NATIVE + 26
    travel_limit = 0.179
    roll_rate = 6.8
    coupled_drives = True

    assembly = staticmethod(assembly)
    arm_q = slice(JOINT_START, JOINT_START + 14)
    drives = slice(ACT_START, ACT_START + 14)
    arm_v = arm_q
    first_arm = JOINT_START
    joints = 49
    actuators = 39
    welds = 2

    def __init__(self):
        super().__init__(model(self.assembly))

    def initial_pose(self):
        return (*self.bow_state(), *self.d.qpos[4 + self.q_offset : 6 + self.q_offset])

    def setup(self):
        m, d = self.m, self.d
        if (m.nq, m.nu, m.neq) != (self.joints, self.actuators, self.welds) or m.joint(
            "bow_shoulder_yaw"
        ).id != self.first_arm:
            raise ValueError("Unexpected arm model layout")
        self.arm_sites = [
            m.site(a.side + post).id for a in ARMS for post in ("_end", "_mount")
        ]
        self.elbows = [m.body(a.side + "_fore").id for a in ARMS]
        d.qpos[self.arm_q] = d.ctrl[self.drives] = command(*self.initial_pose())
        self.ref = d.ctrl[self.drives].copy()
        self.vel = np.zeros(14)
        self.acc = np.zeros(m.nv)
        self.effort = np.zeros(m.nv)
        self.max_gap = 0.0
        self.max_rot = 0.0
        self.peak_bow = 0.0
        self.angle_min = np.full(14, np.inf)
        self.angle_max = np.full(14, -np.inf)
        self.peak_effort = np.zeros(14)
        self.kp = m.actuator_gainprm[self.drives, 0].copy()
        self.kv = -m.actuator_biasprm[self.drives, 2].copy()
        super().setup()

    def inspect(self, row, wrench):
        # Each weld contributes three displacement and three scaled
        # quaternion residuals before limits and unilateral contacts.
        if self.d.ne != self.welds * 6:
            raise RuntimeError("Missing wrist coupling")
        residual = self.d.efc_pos
        a, b, c, x, y, z = residual[:6].tolist() if self.welds else (0,) * 6
        e, f, g, u, v, w = residual[6:12].tolist() if self.welds == 2 else (0,) * 6
        self.peak_effort = np.maximum(
            self.peak_effort, np.abs(self.d.actuator_force[self.drives])
        )
        self.max_gap = max(self.max_gap, hypot(a, b, c), hypot(e, f, g))
        self.max_rot = max(self.max_rot, hypot(x, y, z), hypot(u, v, w))
        if (
            self.max_gap > MOUNT_TOLERANCE
            or self.max_rot > WELD_SCALE * ROTATION_TOLERANCE
        ):
            raise RuntimeError(
                f"Wrist attachment slipped at {self.d.time}: {self.max_gap}, {self.max_rot}"
            )
        return super().inspect(row, wrench)

    def guide(self):
        """Optional guide feedforward for contact-driven grips."""

    def trim_height(self, t):
        """Optional fine correction after computing the arm reference."""

    def move_arms(self, k):
        d = self.d
        ref = np.array(command(*d.ctrl[:5], 0.0))
        vel = (ref - self.ref) * HZ
        self.acc[self.arm_v] = (vel - self.vel) * HZ
        # Acceleration feedforward and damping compensation. The position
        # actuators still saturate at their configured torque limits.
        mj.mj_mulM(self.m, d, self.effort, self.acc)
        d.ctrl[self.drives] = ref + (vel * self.kv + self.effort[self.arm_v]) / self.kp
        self.vel = vel
        self.ref = ref
        self.guide()
        self.trim_height(k / HZ - self.landing_delay)

    def step_hand(self, row, limits, wrench, k, *args):
        d = self.d
        self.move_arms(k)
        result = super().step_hand(row, limits, wrench, k, *args)
        # The transforms in mjData are those entering the last integration
        # substep. Use that same instant for angles, just as for the fingers.
        row[NATIVE : NATIVE + 14] = limits[(k + 1) * SUBSTEPS - 2, self.arm_q]
        for j in range(2):
            idx = NATIVE + 14 + 6 * j
            row[idx : idx + 3] = d.xpos[self.elbows[j]]
            row[idx + 3 : idx + 6] = d.site_xpos[self.arm_sites[2 * j]]
        joints = limits[k * SUBSTEPS : (k + 1) * SUBSTEPS, self.arm_q]
        self.angle_min = np.minimum(self.angle_min, joints.min(axis=0))
        self.angle_max = np.maximum(self.angle_max, joints.max(axis=0))
        self.peak_bow = max(self.peak_bow, sum(result[-1]))
        return result

    def audit_hand(self, trace, plan):
        report = super().audit_hand(trace, plan)
        data = dict(
            bases=[a.frame.tolist() for a in ARMS],
            offsets=[a.offset for a in ARMS],
            lengths=[[a.u, a.v] for a in ARMS],
            shoulders=[a.origin for a in ARMS],
            frog=FROG,
            scale=SCALE,
            stage=STAGE.tolist(),
            origin=ORIGIN.tolist(),
            lift=PEDESTAL_RISE,
            start=NATIVE - 10,
            travel=self.travel_limit,
        )
        report["hand_geometry"]["arms"] = data
        report["hand_fields"] = (
            HAND_FIELDS
            + tuple(a.side + "_" + joint + "_rad" for a in ARMS for joint in JOINTS)
            + tuple(
                a.side + "_" + part + "_" + c
                for a in ARMS
                for part in ("elbow", "wrist")
                for c in "xyz"
            )
        )
        report["arm_safety"] = dict(
            max_gap_m=self.max_gap,
            weld_sine_half=self.max_rot / WELD_SCALE,
            peak_bow_N=self.peak_bow,
            peak_torque_Nm=self.peak_effort.tolist(),
            ranges_deg=np.rad2deg(np.stack([self.angle_min, self.angle_max])).tolist(),
        )
        return report


class SoftViolin(DualViolin):
    """Land by tracking the gap and its closing speed before applying load.

    The gross arm follows a smooth reference. Only the height actuator
    receives the fast gap correction, so its derivatives are never fed
    forward through the shoulder. Force feedback takes over after contact.
    """

    # An additional load guard on nominated gestures, separate from
    # the original microphone grade and the collision tolerances.
    peak_limit = 1.0
    soft_landing = True
    bow_samples = DualViolin.columns
    columns = bow_samples + SUBSTEPS
    approach = 0.039
    hover = 0.116
    seat = 0.140
    clearance = 0.000024

    def play(self, b, *, previous=None, following=None):
        wave, trace = super().play(b, previous=previous, following=following)
        self.stroke_peak = float(
            trace[:, self.bow_samples : self.bow_samples + SUBSTEPS].max()
        )
        return wave, trace

    def approach_delay(self, transition_time):
        # Large rolls need more time above the strings. Gate the force
        # integrator on the same clock so it cannot wind up during the lift.
        return transition_time - 0.079

    def landing(self, t):
        # Quintic descent with zero endpoint velocity and acceleration,
        # then a short, slow approach to the tangent of the nearest wire.
        span = self.hover - self.approach
        u = max(0.0, min(1.0, (t - self.approach) / span))
        v = max(0.0, min(1.0, (t - self.hover) / (self.seat - self.hover)))
        drop = 0.004 - self.clearance
        gap = drop * (1 - u**3 * (10 - 15 * u + 6 * u * u))
        gap += self.clearance * (1 - smooth(v))
        speed = -drop * 30 * u * u * (1 - u) ** 2 / span
        speed -= self.clearance * 6 * v * (1 - v) / (self.seat - self.hover)
        return gap, speed

    def bow_height(self, angle, down, load, t):
        if t >= self.seat + 0.018:
            return super().bow_height(angle, down, load, t)
        self.target_gap, self.target_speed = self.landing(t)
        preload = load * smooth((t - self.seat + 0.002) / 0.017)
        return tangent(angle) + self.target_gap - preload / 1600

    def trim_height(self, t):
        if not 0.086 < t < self.seat + 0.018:
            return
        d = self.d
        angle = d.qpos[2]
        surface = tangent(angle)
        # Include the wire-relative normal velocity while rolling the bow.
        slope = (tangent(angle + 1e-6) - surface) * 1e6
        gap = d.qpos[1] - surface
        speed = d.qvel[1] - slope * d.qvel[2]
        weight = smooth((t - 0.086) / 0.022) * (1 - smooth((t - self.seat) / 0.018))
        trim = (
            6000 * (self.target_gap - gap)
            + 38 * (self.target_speed - speed)
            + 19 * self.target_speed
        ) / 1600
        d.ctrl[1] += weight * (trim + surface - tangent(d.ctrl[2]))

    def audit_hand(self, trace, plan):
        report = super().audit_hand(trace, plan)
        report["hand_fields"] += tuple(f"bow_N_{j}" for j in range(SUBSTEPS))
        forces = trace[:, self.bow_samples : self.bow_samples + SUBSTEPS]
        if not np.array_equal(forces[:, -1], trace[:, 4]):
            raise RuntimeError("Bow force samples out of phase")
        report["arm_safety"].update(
            peak_bow_N=float(forces.max()),
            peak_limit_N=self.peak_limit,
            peak_bow_1khz_N=float(trace[:, 4].max()),
            peak_step=int(forces.argmax()),
            above_1N=int(np.count_nonzero(forces > 1)),
            loaded_median_N=float(np.median(forces[forces > 0.001])),
        )
        return report
