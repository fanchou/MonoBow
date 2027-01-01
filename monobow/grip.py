"""A contact-driven right hand for the guided bow. All dimensions in SI."""

from dataclasses import dataclass
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np

from .arms import BOW, FROG, JOINT_START, SoftViolin, assembly, numbers, quat
from .dexterous import DIGITS
from .hand import SUBSTEPS
from .physics import HZ, smooth
from .violin import PhraseGesture

# Local frog coordinates. X runs along the stick. Both bends are positive
# increments about X from a pre-curled rest posture. Thumb opposes the row.
FINGERS = tuple(
    ((x, 0.038, 0.021), (x, 0.004, 0.035), (x, -0.012, 0.028), (x, -0.012, 0.011))
    for x in (-0.027, -0.009, 0.009, 0.027)
) + (
    (
        (0.0, 0.042, -0.003),
        (0.0, 0.029, -0.009),
        (0.0, 0.017, -0.005),
        (0.0, 0.012, 0.011),
    ),
)
# The right fingers are children of the right wrist, before the left arm
# in the kinematic tree. Their motors follow the two sets of arm motors.
GRIP_Q = slice(JOINT_START + 7, JOINT_START + 17)
GRIP_CONTROL = slice(SoftViolin.actuators, SoftViolin.actuators + 10)
START = SoftViolin.columns
FIELDS = (
    tuple(f"grip_{d}_{part}" for d in DIGITS for part in ("base_rad", "curl_rad"))
    + tuple(f"grip_{d}_N" for d in DIGITS)
    + ("grip_dx", "grip_dy", "grip_dz", "grip_rx", "grip_ry", "grip_rz")
)
KP = np.array([3.5, 2.5] * 5)
# Static joint moment per newton of inward normal force.
LEVER = np.array([abs(p[i][2] - p[-1][2]) for p in FINGERS for i in (0, 1)])


def instrument(xml):
    assembly(xml)
    xml.find("option").set("cone", "elliptic")
    world = xml.find("worldbody")
    eq = xml.find("equality")
    eq.remove(eq.find("weld[@site1='bow_end']"))
    bow = world.find(".//body[@name='bow']")
    bow.remove(bow.find("geom[@name='grip']"))
    bow.find("geom[@name='pommel']").set("fromto", ".370 0 .018 .407 0 .018")
    ET.SubElement(
        bow,
        "geom",
        name="frog",
        type="box",
        pos=".33 0 .011",
        size=".04 .006 .010",
        mass=".003",
        contype="64",
        conaffinity="167",
        condim="3",
        friction="1.2",
        solimp=".95 .98 .00002",
        solref=".00075 1",
        priority="2",
    )
    wrist = world.find(".//body[@name='bow_wrist']")
    # Match the other wrist. The old fixed glove's oversized hub occupied
    # the space now swept by the thumb and middle-finger hinges.
    wrist.find("geom[@name='bow_bearing']").set("size", ".022")
    palm = ET.SubElement(
        wrist,
        "body",
        name="grasp",
        quat=quat(BOW.frame.T),
        pos=numbers(BOW.frame.T @ (np.array([0.33, 0.0, 0.0]) - FROG)),
    )
    ET.SubElement(
        palm,
        "geom",
        name="dorsum",
        type="box",
        pos="0 .050 .01",
        size=".036 .012 .019",
        mass=".028",
        contype="128",
        conaffinity="255",
    )
    for j, pts in enumerate(FINGERS):
        parent = palm
        points = np.array(pts)
        for k in range(3):
            tag = f"right_{DIGITS[j]}_{k}"
            if k < 2:
                parent = ET.SubElement(
                    parent,
                    "body",
                    name=tag,
                    pos=numbers(points[k] - (points[k - 1] if k else 0)),
                )
                ET.SubElement(
                    parent,
                    "joint",
                    name=tag,
                    type="hinge",
                    axis="1 0 0",
                    range="-.32 .32",
                    armature=".000024",
                )
                ET.SubElement(
                    xml.find("actuator"),
                    "position",
                    joint=tag,
                    kp=str(KP[2 * j + k]),
                    kv=".018",
                    forcerange="-.45 .45",
                )
            a = points[k] - points[min(k, 1)]
            b = points[k + 1] - points[min(k, 1)]
            if k == 2:
                b = b + 0.35 * (a - b)
            ET.SubElement(
                parent,
                "geom",
                name=tag,
                type="capsule",
                fromto=numbers([*a, *b]),
                size=".0044",
                mass=".0025",
                contype="128",
                conaffinity="255",
            )
        ET.SubElement(
            parent,
            "geom",
            name=f"right_pad{j}",
            type="sphere",
            pos=numbers(points[-1] - points[1]),
            size=".006",
            mass=".002",
            contype="128",
            conaffinity="255",
            condim="3",
        )
    return xml


@dataclass(frozen=True)
class GripGesture(PhraseGesture):
    squeeze: float = 4.8
    balance: float = 0.0


class GripViolin(SoftViolin):
    grip_q = GRIP_Q
    grip_control = GRIP_CONTROL
    roll_rate = 4.85  # rad/s, allow the frog to settle on wide crossings
    assembly = staticmethod(instrument)
    arm_q = np.r_[JOINT_START : JOINT_START + 7, JOINT_START + 17 : JOINT_START + 24]
    arm_v = arm_q
    joints = 59
    actuators = 49
    welds = 1
    columns = START + len(FIELDS)

    def setup_grip(self, add):
        for j in range(5):
            add("frog", f"right_pad{j}", "grip", j)
        if [
            self.m.joint(f"right_{digit}_{i}").qposadr[0]
            for digit in DIGITS
            for i in range(2)
        ] != list(range(self.grip_q.start, self.grip_q.stop)):
            raise ValueError("Unexpected right-hand joint order")
        self.pressures = np.zeros(5)
        self.peak_grip = np.zeros(5)
        self.min_opposition = float("inf")
        self.max_drift = 0.0
        self.prev = self.d.qpos[:4].copy()
        self.dv = np.zeros(4)
        self.guide_acc = np.zeros(self.m.nv)
        self.squeeze = 4.8
        self.balance = 0.0
        self.preparing = True
        self.set_grip(self.squeeze)

    def setup(self):
        super().setup()
        self.preparing = False
        self.min_opposition = float("inf")
        self.peak_grip.fill(0)
        self.least = float("inf")
        self.max_fingers = np.zeros(5)
        self.farthest = 0.0
        self.certified = True

    def play(self, b, **kwargs):
        target = getattr(b, "squeeze", 4.8)
        bias = getattr(b, "balance", 0.0)
        if not 3.6 <= target <= 6 or not -0.07 <= bias <= 0.07:
            raise ValueError("Unsafe grip request")
        self.start_grip = self.squeeze, self.balance
        self.goal = target, bias
        self.min_opposition = float("inf")
        self.peak_grip.fill(0)
        self.max_drift = 0.0
        result = super().play(b, **kwargs)
        self.least = min(self.least, self.min_opposition)
        self.max_fingers = np.maximum(self.max_fingers, self.peak_grip)
        self.farthest = max(self.farthest, self.max_drift)
        self.certified = self.certified and self.valid_grip()
        return result

    def guide(self):
        """Compensate guide inertia and damping except along the force-controlled normal."""
        u = self.d.ctrl[:4]
        vel = (u - self.prev) * HZ
        vel[1] = 0
        self.guide_acc[:4] = (vel - self.dv) * HZ
        self.prev = u.copy()
        self.dv = vel
        mj.mj_mulM(self.m, self.d, self.effort, self.guide_acc)
        ff = (
            self.effort[:4] - self.m.actuator_biasprm[:4, 2] * vel
        ) / self.m.actuator_gainprm[:4, 0]
        ff[1] = 0
        u[:] += ff

    def set_grip(self, load):
        weights = np.array([0.28 + self.balance, 0.26, 0.24, 0.22 - self.balance, 1.0])
        self.d.ctrl[self.grip_control] = LEVER * np.repeat(load * weights, 2) / KP

    def loaded(self):
        kinds = [
            self.pairs[tuple(sorted(pair))][0] for pair in self.d.contact.geom.tolist()
        ]
        return kinds.count("support") != 1 or any(
            k not in ("support", "grip") for k in kinds
        )

    def inspect(self, row, wrench):
        self.pressures.fill(0)
        support = super().inspect(row, wrench)
        if not self.preparing:
            self.peak_grip = np.maximum(self.peak_grip, self.pressures)
            opposed = min(self.pressures[-1], sum(self.pressures[:4]))
            self.min_opposition = min(self.min_opposition, opposed)
        return support

    def step_hand(self, row, limits, wrench, k, *args):
        if k <= 85:
            u = smooth(k / 85)
            self.squeeze, self.balance = (
                a + u * (b - a) for a, b in zip(self.start_grip, self.goal, strict=True)
            )
            self.set_grip(self.squeeze)
        result = super().step_hand(row, limits, wrench, k, *args)
        d = self.d
        row[START : START + 10] = limits[(k + 1) * SUBSTEPS - 2, self.grip_q]
        row[START + 10 : START + 15] = self.pressures
        end, mount = self.arm_sites[:2]
        axes = d.site_xmat[mount].reshape(3, 3)
        delta = axes.T @ (d.site_xpos[end] - d.site_xpos[mount])
        row[START + 15 : START + 18] = delta
        rot = axes.T @ d.site_xmat[end].reshape(3, 3)
        q = np.empty(4)
        mj.mju_mat2Quat(q, rot.ravel())
        row[START + 18 : START + 21] = q[1:] * np.sign(q[0])
        self.max_drift = max(self.max_drift, np.linalg.norm(delta))
        return result

    def valid_grip(self):
        return bool(
            self.min_opposition > 0
            and self.max_drift < 0.002
            and self.peak_grip.max() < 12
        )

    def audit_hand(self, trace, plan):
        report = super().audit_hand(trace, plan)
        report["hand_fields"] += FIELDS
        report["hand_geometry"]["grip"] = dict(points=FINGERS, start=START - 10)
        report["grip_safety"] = dict(
            hinges=10,
            right_weld=False,
            min_opposition_N=float(self.least),
            peak_digit_N=self.max_fingers.tolist(),
            max_mount_drift_m=float(self.farthest),
        )
        if not self.certified:
            raise ValueError("Lost the grip or exceeded a grip limit")
        return report
