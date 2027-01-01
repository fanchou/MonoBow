"""Five torque-limited digits and a compliant wrist in the four-string rig.

Coordinates are SI. X crosses strings, Y points to the bridge, Z is up.
IK supplies references only. The sound board sees measured contacts exclusively.
"""

from math import acos, atan2, cos, hypot, pi, sin
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np

from .hand import FIELDS, GAP, HOMES, LIFT, PAD, RADIUS, STIFFNESS, SUBSTEPS
from .physics import HZ, smooth
from .string import LENGTH
from .violin import EXTRA, TENSIONS, Violin, X, Z, bow_parts

DIGITS = ("index", "middle", "ring", "little", "thumb")
JOINTS = ("yaw", "base", "middle", "end")
# Each row runs from the metacarpal head to the compliant pad. The middle
# finger is longest. The little finger has the shortest distal link.
LINKS = (
    (0.039, 0.031, 0.019),
    (0.042, 0.032, 0.020),
    (0.040, 0.031, 0.019),
    (0.036, 0.032, 0.017),
)
# The palm points out from behind the neck. The radial side stays near
# the nut, leaving room for the little finger to reach toward the bridge.
KNUCKLES = (
    (0.042, 0.028, 0.013),
    (0.045, 0.049, 0.015),
    (0.044, 0.070, 0.014),
    (0.040, 0.091, 0.014),
)
ROOTS = (
    (0.052, 0.024, -0.043),
    (0.054, 0.036, -0.043),
    (0.048, 0.056, -0.055),
    (0.040, 0.069, -0.065),
)
WRIST = (0.054, 0.049, -0.066)
PALM = (0.051, 0.043, -0.032)
THUMB = (0.024, 0.020, 0.012)
FINGER_RADII = (0.009, 0.0085, 0.005)
THUMB_RADII = (0.0058, 0.0048, 0.003)
KP = (120, 120, 70, 30)
UNDER = -0.024
CUSHION = 0.005
GRASP = (-0.41, 0.19, 1.34)
LIMIT = 0.00006
# Relaxed fingertips hover above the fingerboard at different heights.
# The free fingers follow part of a string crossing but never take load.
# Each target gives transverse position, spread from home, height and
# tip inclination from vertical. Contact is always made with a vertical pad.
HOVER = (
    (-0.003, -0.003, 0.010, 0.27),
    (-0.006, -0.002, 0.013, 0.38),
    (-0.001, 0.000, 0.015, 0.42),
    (0.006, 0.003, 0.012, 0.28),
)
APPROACH = 0.005
HAND_FIELDS = (
    FIELDS
    + EXTRA
    + ("support_N", "wrist_z")
    + tuple(
        f"{name}_{point}_{axis}"
        for name in DIGITS
        for point in (*JOINTS[1:], "pad")
        for axis in "xyz"
    )
    + tuple(f"{name}_{j}_rad" for name in DIGITS for j in JOINTS)
    + ("thumb_compression", "digit", "support_min", "support_max")
)


class UnreachableTarget(ValueError):
    """A fingertip reference falls outside the two-link workspace."""


def target(j, x, y, z, force=0.0, *, tilt=0.0):
    """Solve the two proximal links up to the last joint of a curled finger."""
    l1, l2, l3 = LINKS[j]
    bx, by, bz = KNUCKLES[j]
    dx, dy = bx - x, y - by
    reach = hypot(dx, dy) - l3 * sin(tilt)
    h = z + l3 * cos(tilt) - bz
    c = (reach * reach + h * h - l1 * l1 - l2 * l2) / (2 * l1 * l2)
    if abs(c) > 1:
        raise UnreachableTarget("Target outside finger workspace")
    pip = -acos(c)
    mcp = atan2(h, reach) - atan2(l2 * sin(pip), l1 + l2 * c)
    # Feed forward the desired pressing moment at each servo.
    return (
        atan2(-dy, dx),
        mcp - force * reach / KP[1],
        pip - force * l2 * cos(mcp + pip) / KP[2],
        tilt - pi / 2 - mcp - pip,
    )


def hover(lateral):
    return np.array(
        [
            target(j, x + 0.35 * lateral, HOMES[j] + dy, z, tilt=tilt)
            for j, (x, dy, z, tilt) in enumerate(HOVER)
        ]
    )


def grasp(load):
    a, b, c = GRASP
    torques = [
        sum(r * cos(t) for r, t in zip(THUMB[i:], GRASP[i:], strict=True))
        for i in range(3)
    ]
    return (
        0.0,
        a + load * (torques[0] / KP[1] + 0.002),
        b - a + load * torques[1] / KP[2],
        c - b + load * torques[2] / KP[3],
    )


def hand_geometry():
    """Rigid dimensions in the same frame as the recorded joint centres."""
    return dict(
        palm=PALM, wrist=WRIST, knuckles=KNUCKLES, roots=ROOTS, links=(*LINKS, THUMB)
    )


def model(extend=None):
    bodies, motors, pairs, pair = bow_parts()
    bodies.extend(
        [
            f"""<geom name="neck" type="box" pos="0 .105 -.017" size=".018 .105 .007"/>
    <geom name="nut" type="box" pos="0 -.002 -.006" size=".019 .002 .006"/>
    <geom name="shoulder" type="box" pos="0 .245 -.049" size=".085 .100 .025"/>
    <body name="palm">
    <joint name="hand" type="slide" axis="0 1 0" range="-.002 .062"/>
    <joint name="give" type="slide" axis="0 0 1" stiffness="14000" damping="77" range="-.002 .002"/>
    <geom name="palm_shell" type="box" pos="{" ".join(map(str, PALM))}" size=".012 .029 .018" mass=".040"/>
    <geom name="wrist_hub" type="sphere" pos="{" ".join(map(str, WRIST))}" size=".024" mass=".035"/>
    <geom name="thenar" type="capsule" fromto=".048 .030 -.037 .052 .044 -.029" size=".008" mass=".015"/>"""
        ]
    )
    for name, root, knuckle in zip(DIGITS[:4], ROOTS, KNUCKLES, strict=True):
        # The palm fans out from the wrist to four distinct MCP hinges.
        endpoints = " ".join(map(str, (*root, *knuckle)))
        bodies.append(
            f'<geom name="{name}_metacarpal" type="capsule" '
            f'fromto="{endpoints}" size=".009" mass=".008"/>'
        )
    for j, name in enumerate(DIGITS):
        thumb = j == 4
        lengths = THUMB if thumb else LINKS[j]
        radii = THUMB_RADII if thumb else FINGER_RADII
        z = (
            UNDER - CUSHION - sum(r * sin(t) for r, t in zip(THUMB, GRASP, strict=True))
            if thumb
            else KNUCKLES[j][2]
        )
        if thumb:
            limits = ((-1.15, 1.15), (-0.95, 1.85), (-2.65, 1.5), (-1.95, 1.75))
        else:
            # Flexion is negative about local Y. Straight is the upper
            # stop for the two interphalangeal joints. At the knuckle
            # use the full horizontal span of each metacarpal. This
            # bounds its projection for every yaw, even on the E string.
            x, y, height = KNUCKLES[j]
            rx, ry, rz = ROOTS[j]
            straight = atan2(height - rz, hypot(rx - x, ry - y))
            limits = ((-1.15, 1.15), (0, straight), (-2.65, 0), (-1.95, 0))
        base = (0.052, 0.044, z) if thumb else KNUCKLES[j]
        for i, axis in enumerate(JOINTS):
            if i != 1:
                origin = (
                    " ".join(map(str, base)) if i == 0 else f"{-lengths[i - 2]} 0 0"
                )
                bodies.append(f'<body name="{name}_{max(1, i)}" pos="{origin}">')
            joint = f"{name}_{axis}"
            lo, hi = limits[i]
            shaft = "0 0 1" if not i else "0 1 0"
            inertia = (0.00011, 0.00011, 0.000055, 0.000019)[i]
            bodies.append(
                f'<joint name="{joint}" type="hinge" axis="{shaft}" range="{lo} {hi}" armature="{inertia}"/>'
            )
            kv = (0.24, 0.24, 0.15, 0.08)[i]
            cap = (1.8, 1.6, 1.0, 0.6)[i]
            motors.append(
                f'<position joint="{joint}" kp="{KP[i]}" kv="{kv}" forcerange="{-cap} {cap}"/>'
            )
            if i:
                radius = radii[i - 1]
                mass = (0.008, 0.005, 0.003)[i - 1]
                length = lengths[i - 1] - (0.005 if i == 3 else 0)
                bodies.append(
                    f'<geom name="{joint}" type="capsule" fromto="0 0 0 {-length} 0 0" size="{radius}" mass="{mass}"/>'
                )
        bodies.append(f'''<body name="{name}_4" pos="{-lengths[2]} 0 0">
            <joint name="{name}_skin" type="slide" axis="1 0 0" stiffness="{STIFFNESS}" damping="5" armature=".006" range="-.00045 .0017"/>
            <geom name="tip{j}" type="sphere" size="{CUSHION if thumb else PAD}" mass=".003"/>
            </body></body></body></body>''')
    bodies.append("</body>")
    for i, (x, z) in enumerate(zip(X, Z, strict=True)):
        bodies.append(f'''<body name="string{i}" pos="{x} 0 {z}">
            <joint name="bend{i}" type="slide" axis="0 0 -1" damping="6" armature=".008" range="-.001 .0012"/>
            <geom name="wire{i}" type="capsule" fromto="0 0 0 0 .210 0" size="{RADIUS}" mass=".0002"/>
            </body>''')
        pair(f"wire{i}", f"board{i}")
    # Hand vs hand (non-adjacent links), neck, instrument, hair and all wires.
    # Only wire-board and hair-bridge contacts need explicit same-lane pairs.
    xml = ET.fromstring(f'''<mujoco><compiler angle="radian"/>
    <option timestep="{1 / (HZ * SUBSTEPS)}" integrator="implicitfast" gravity="0 0 0"/>
    <default><geom condim="1" solref=".00065 1" solimp=".97 .985 .00002"/></default>
    <worldbody>{"".join(bodies)}</worldbody>
    <contact>{"".join(pairs)}</contact>
    <actuator>{"".join(motors)}</actuator></mujoco>''')
    for g in xml.findall("./worldbody/geom") + xml.findall(
        "./worldbody/body/geom[@name]"
    ):
        g.set("contype", "4" if g.get("name").startswith("wire") else "2")
    xml.find('.//geom[@name="hair"]').set("contype", "8")
    for g in xml.findall('./worldbody/body[@name="palm"]//geom'):
        g.set("contype", "1")
        g.set("conaffinity", "15")
    if extend is not None:
        extend(xml)
    return mj.MjModel.from_xml_string(ET.tostring(xml, encoding="unicode"))


class HandViolin(Violin):
    columns = 10 + len(HAND_FIELDS)

    def setup(self):
        m, d = self.m, self.d
        self.pairs = {}

        def add(a, b, kind, i=-1, j=-1):
            self.pairs[tuple(sorted((m.geom(a).id, m.geom(b).id)))] = (kind, i, j)

        for i in range(4):
            add("hair", f"strand{i}", "bow", i)
            add(f"wire{i}", f"board{i}", "seat", i)
            for j in range(4):
                add(f"wire{i}", f"tip{j}", "pad", i, j)
        add("neck", "tip4", "support")
        self.setup_grip(add)
        self.points = np.array(
            [m.body(f"{n}_{i}").id for n in DIGITS for i in range(1, 5)]
        )
        self.angles = m.jnt_qposadr[
            [m.joint(f"{n}_{a}").id for n in DIGITS for a in JOINTS]
        ]
        wire = m.joint("bend0")
        self.wires = slice(wire.qposadr[0], wire.qposadr[0] + 4)
        self.bend_dof = int(wire.dofadr[0])
        self.rest = hover(0.0)
        if not self.q_offset:
            d.ctrl[:4] = d.qpos[:4]
        u = self.motor_offset
        d.qpos[self.angles] = [*self.rest.ravel(), *grasp(0)]
        d.ctrl[5 + u : 25 + u] = d.qpos[self.angles]
        self.last = 0.055
        self.count = 0
        self.allowed = -1
        self.peak = {}
        self.support_id = m.geom("tip4").id
        self.preload = 7.0
        self.feedback = 0.0
        for k in range(self.prepare_steps):
            d.ctrl[21 + u : 25 + u] = grasp(7.0 * smooth(k / 210))
            self.settle(k)
            mj.mj_step(m, d)
            self.inspect(np.zeros(self.columns), np.zeros(6))
            self.check_limits(d.qpos)
            if self.prepared:
                break
        d.time = 0.0
        self.count = 0

    def __init__(self, rig=None):
        super().__init__(rig or model())

    prepared = False
    prepare_steps = 360

    def settle(self, k):
        """Apply optional actuator commands during preloading."""

    def setup_grip(self, add):
        """Optional contacts on the bow side of the instrument."""

    def initial_hand(self):
        return (
            self.d.ctrl[5 + self.motor_offset : 21 + self.motor_offset]
            .reshape(4, 4)
            .copy()
        )

    def loaded(self):
        return self.d.ncon != 1 or self.support_id not in self.d.contact.geom[0]

    def check_limits(self, q):
        if np.any(q < self.m.jnt_range[:, 0]) or np.any(q > self.m.jnt_range[:, 1]):
            raise RuntimeError(f"Joint limit at {self.d.time}: {q}")

    bow_samples = None

    def inspect(self, row, wrench):
        d, m = self.d, self.m
        support = 0.0
        contacts = d.contact
        for idx, (p, dist) in enumerate(
            zip(contacts.geom.tolist(), contacts.dist.tolist(), strict=True)
        ):
            key = tuple(sorted(p))
            if key not in self.pairs or -dist > LIMIT:
                raise RuntimeError(
                    f"Collision {m.geom(p[0]).name}/{m.geom(p[1]).name} {-dist:.8f} at {d.time}"
                )
            kind, _, _ = self.pairs[key]
            if kind == "pad" and self.count and self.pairs[key][2] != self.allowed:
                raise RuntimeError(f"Idle digit touched wire at {d.time}")
            col = 41 if kind == "bow" else 17
            row[col] = max(row[col], -dist)
            self.peak[kind] = max(self.peak.get(kind, 0.0), -dist)
            if kind == "bow" and self.bow_samples is not None:
                mj.mj_contactForce(m, d, idx, wrench)
                row[self.bow_samples + self.count % SUBSTEPS] += max(0.0, wrench[0])
            if kind == "grip":
                mj.mj_contactForce(m, d, idx, wrench)
                self.pressures[self.pairs[key][1]] += max(0.0, wrench[0])
            if kind == "support":
                mj.mj_contactForce(m, d, idx, wrench)
                support = wrench[0]
        self.count += 1
        return support

    def step_hand(
        self, row, limits, wrench, k, t, tail, b, osc, side, incoming, outgoing
    ):
        if incoming or outgoing:
            raise ValueError("This hand uses detached strokes")
        m, d = self.m, self.d
        q = d.qpos[self.q_offset :]
        # Translate while clear of the strings, then flex the selected digit.
        move = smooth(t / 0.052)
        self.allowed = j = b.finger - 1
        u = self.motor_offset
        arms = d.ctrl[5 + u : 21 + u].reshape(4, 4)
        if k == 0:
            self.rest = hover(b.lateral)
        if move < 1:
            arms[:] = side + (self.rest - side) * move
        else:
            arms[:] = self.rest
        if j >= 0:
            reach = smooth((t - 0.044) / 0.031) * smooth((tail - 0.006) / 0.034)
            push = (
                b.force * smooth((t - 0.074) / 0.040) * smooth((tail - 0.030) / 0.030)
            )
            z = (
                PAD
                + RADIUS
                - b.lateral**2 / 0.086
                + 0.00035
                - (GAP + 0.00035) * smooth((t - 0.074) / 0.022)
            )
            goal = target(
                j,
                b.lateral,
                b.stop + osc,
                APPROACH + (z - APPROACH) * reach - push / STIFFNESS,
                push,
            )
            arms[j] = goal if move == 1 else side[j] + (goal - side[j]) * move
        # The thumb responds to the measured neck reaction and pad load.
        self.preload = min(10.0, max(4.0, self.preload + 0.075 * self.feedback))
        d.ctrl[21 + u : 25 + u] = grasp(self.preload)
        wires = d.qpos[self.wires]
        for i, bend in enumerate(wires.tolist()):
            d.qfrc_applied[self.bend_dof + i] -= (
                TENSIONS[i]
                * bend
                * (1 / hypot(self.last, bend) + 1 / hypot(LENGTH - self.last, bend))
            )
        support = []
        for tick in range(SUBSTEPS):
            if tick == SUBSTEPS - 1:
                # MuJoCo computes contacts and transforms before integration.
                # Record hinge states at that same instant for FK checks.
                row[105:125] = d.qpos[self.angles]
                row[125] = q[30]
                row[35], row[44] = q[4:6]
                row[26:30] = q[10:30:5]
            mj.mj_step(m, d)
            limits[k * SUBSTEPS + tick] = d.qpos
            support.append(self.inspect(row, wrench))
        row[43] = support[-1]
        row[127:129] = min(support), max(support)
        if row[127] <= 0:
            raise RuntimeError(f"Thumb detached at {d.time}")
        norm = [0.0] * 4
        seats = [0.0] * 4
        pad = bend = stop = 0.0
        lane = -1
        for idx, p in enumerate(d.contact.geom.tolist()):
            kind, i, digit = self.pairs[tuple(sorted(p))]
            mj.mj_contactForce(m, d, idx, wrench)
            f = max(0.0, wrench[0])
            if kind == "bow":
                norm[i] += f
            elif kind == "seat":
                seats[i] += f
            elif kind == "pad" and f:
                if digit != j or lane >= 0:
                    raise RuntimeError("Unexpected contact")
                lane = i
                stop = self.last = d.contact.pos[idx, 1]
                pad = f
                bend = wires[i]
                row[12:14] = row[26 + j], bend
                row[30 + j] = bend
                row[126] = digit + 1
        points = d.xpos[self.points]
        tips = points[3:16:4]
        row[18:22] = tips[:, 1]
        row[22:26] = LIFT + PAD + RADIUS - tips[:, 2] + row[26:30]
        row[34:41] = q[2], row[35], *norm, tips[max(j, 0), 0]
        row[42] = lane
        row[45:105] = points.ravel()
        self.feedback = 2.15 + 0.30 * pad - row[43]
        return lane, stop, bend, pad, seats[lane] if lane >= 0 else 0.0, norm

    def audit_hand(self, trace, plan):
        if self.count != len(trace) * SUBSTEPS or trace[:, 127].min() <= 0:
            raise ValueError("Incomplete support trace")
        offset = 0
        for b in plan:
            end = offset + round(HZ * b.duration)
            tr = trace[offset:end]
            offset = end
            singing = tr[tr[:, 4] > 0.001]
            if (singing[:, 126] != b.finger).any() or (
                b.finger and singing[:, 14].min() <= 0
            ):
                raise ValueError(f"Wrong finger or unseated string at step {offset}")
            if tr[-1, 126] or tr[-1, 11]:
                raise ValueError("Finger did not lift")
        return dict(
            dexterous=True,
            hand_geometry=hand_geometry(),
            hand_fields=HAND_FIELDS,
            safety=dict(
                substeps=self.count,
                peak_overlap_m=self.peak,
                limit_m=LIMIT,
                thumb_min_N=float(trace[:, 127].min()),
                thumb_max_N=float(trace[:, 128].max()),
                active_hinges=len(self.angles),
                digit_notes=[sum(b.finger == j for b in plan) for j in range(5)],
            ),
        )
