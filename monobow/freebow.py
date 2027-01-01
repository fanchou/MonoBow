"""Free rigid bow driven solely through the actuated hand and arm.

The controller reads the simulated bow pose and normal
loads. Microphone feedback selects gestures. No inverse-dynamics solution
is written into the state. All dimensions in the instrument frame are SI.
"""

from math import atan2, cos, sin
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np

from .arms import STAGE, command, numbers
from .grip import FINGERS, GripViolin, instrument
from .physics import HZ, smooth
from .string import LENGTH
from .violin import X, Z, tangent

FINGER_GAIN = 9


def free_model(xml):
    """Use the same armature and contact masks as the assisted experiment."""
    instrument(xml)
    world = xml.find("worldbody")
    carrier = world.find("body[@name='wrist']")
    bow = carrier.find("body")
    carrier.remove(bow)
    world.remove(carrier)
    world.insert(0, bow)
    bow.remove(bow.find("joint"))
    bow.insert(0, ET.Element("freejoint", name="free_bow"))
    motors = xml.find("actuator")
    if [a.get("joint") for a in list(motors)[:4]] != [
        "bridge",
        "height",
        "tilt",
        "travel",
    ]:
        raise ValueError("Unexpected bow drive order")
    for a in list(motors)[:4]:
        motors.remove(a)
    opt = xml.find("option")
    opt.set("gravity", numbers(-9.81 * STAGE[:, 1]))
    # The elliptic cone resolves high-friction, nearly sticking pads. A
    # small tangential compliance error at the frog is amplified at the tip.
    opt.set("impratio", "10000")
    # The compliant hair and the now unsupported shaft have different
    # inertia from the carriage. Keep the existing overlap and load gates.
    for pair in xml.findall("./contact/pair[@geom1='hair']"):
        pair.attrib.update(solref=".0015 1", solimp=".92 .975 .00005")
    bow.find("geom[@name='hair']").set("mass", ".003")
    bow.find("geom[@name='pommel']").set("mass", ".003")
    frog = bow.find("geom[@name='frog']")
    frog.attrib.update(
        mass=".017",
        condim="4",
        friction="2.0 .005 .0015",
        solimp=".97 .995 .00002",
        solref=".002 1",
    )
    ET.SubElement(
        bow,
        "geom",
        name="shaft",
        type="capsule",
        fromto="-.31 0 .014 .29 0 .018",
        size=".0035",
        mass=".008",
        contype="64",
        conaffinity="167",
    )
    # Change the servo gains, retaining the same torque limits.
    for j, a in enumerate(list(motors)[21:28]):
        a.set("kp", str([630, 630, 270, 410, 78, 78, 65][j]))
        a.set("kv", str([8, 8, 2, 3, 0.34, 0.34, 0.24][j]))
    for a in list(motors)[35:]:
        a.set("kp", str(float(a.get("kp")) * FINGER_GAIN))
        a.set("kv", ".050")


def finger_trim(points):
    # Linearized contact Jacobian for motion parallel to the face of the
    # frog. Include the rolling radius, keeping normal pressure unchanged.
    _, y, z = points[-1]
    face = 0.006 if y > 0 else -0.006
    jac = np.array([[z0 - z, face - y0] for _, y0, z0 in points[:2]])
    return np.linalg.solve(jac.T, [0.0, 1.0])


RESEAT = np.concatenate([finger_trim(f) for f in FINGERS])
S = GripViolin.columns


class FreeBow(GripViolin):
    assembly = staticmethod(free_model)
    # The 4 scalar bow joints become 7 positions and 6 velocities.
    # Left hand, wires, right arm, right fingers, left arm follow in order.
    q_offset, motor_offset = 3, -4
    arm_q = GripViolin.arm_q + 3
    arm_v = GripViolin.arm_v + 2
    drives = slice(21, 35)
    first_arm = 32
    joints = 62
    actuators = 45
    grip_q = slice(45, 55)
    grip_control = slice(35, 45)
    columns = S + 7

    reserve = 0.00180
    adaptive_trim = False
    pad_shift = 0.0
    pad_delta = 0.0

    def reset_bow(self):
        self.d.qpos[:7] = [0, LENGTH - 0.055, tangent(0) + 0.004, 1, 0, 0, 0]
        # Start pre-curled, just clear of the frog. Close the finger motors
        # under gravity during preloading. There is no support fixture.
        self.d.qpos[self.grip_q] = -0.00015
        self.bend_min = np.full(10, np.inf)
        self.bend_max = np.full(10, -np.inf)
        self.bid = self.m.body("bow").id
        self.wid = self.m.body("bow_wrist").id
        if (
            self.m.jnt_type[0] != mj.mjtJoint.mjJNT_FREE
            or self.m.jnt_bodyid[0] != self.bid
            or (self.m.actuator_trnid[:, 0] == 0).any()
            or self.m.neq != self.welds
            or (
                self.welds
                and (
                    self.m.site(self.m.eq_obj1id[0]).name != "neck_end"
                    or self.m.site(self.m.eq_obj2id[0]).name != "neck_mount"
                )
            )
        ):
            raise ValueError("Bow must be free of transmissions and constraints")
        self.mass = self.m.body_mass[self.bid]
        self.com = self.m.body_ipos[self.bid].copy()
        self.last_com = self.com + self.d.qpos[:3]
        self.com_speed = np.zeros(3)
        self.omega = 0
        self.last_pitch = 0
        self.torque = np.zeros(3)
        self.R = np.zeros(9)
        self.last_gap = 0.004
        self.reference = [0.055, tangent(0) + 0.004, 0.0, 0.0, 0.0]
        self.touch = np.zeros(3)
        self.trim = 0.0
        self.last_trim = 0.0
        self.new_trim = 0.0

    def check_limits(self, q):
        self.check_path(q)

    def check_path(self, q):
        limits = self.m.jnt_range[1:]
        if q.ndim == 2:
            bends = q[:, self.grip_q]
            self.bend_min = np.minimum(self.bend_min, bends.min(axis=0))
            self.bend_max = np.maximum(self.bend_max, bends.max(axis=0))
        bad = (q[..., 7:] < limits[:, 0]) | (q[..., 7:] > limits[:, 1])
        if bad.any() or not np.isfinite(q).all():
            names = [
                self.m.joint(int(j + 1)).name for j in np.unique(np.where(bad)[-1])
            ]
            raise RuntimeError(f"Invalid free bow or joint limit {names}")

    def bow_state(self):
        q = self.d.qpos
        mj.mju_quat2Mat(self.R, q[3:7])
        if self.R[0] < 0.5:
            raise RuntimeError("Lost usable hair orientation")
        a = atan2(-self.R[6], self.R[0])
        distance = LENGTH - q[1] + q[0] * self.R[3] / self.R[0]
        return distance, q[2] + q[0] * np.tan(a), a, q[0] / self.R[0]

    def bow_speed(self):
        return self.R[::3] @ self.d.qvel[:3]

    def set_grip(self, load):
        super().set_grip(load)
        self.d.ctrl[self.grip_control] /= FINGER_GAIN

    def balance_arm(self, applied):
        """Convert feedforward effort to capped arm motor setpoints."""
        d = self.d
        d.qfrc_applied.fill(0)
        # Left hand and neck continue to run in the balanced instrument frame.
        d.qfrc_applied[6:37] = d.qfrc_bias[6:37]
        d.qfrc_applied[54:] = d.qfrc_bias[54:]
        d.ctrl[self.drives] = (
            self.ref + (self.vel * self.kv + applied[self.arm_v]) / self.kp
        )

    def settle(self, k):
        self.effort[:] = self.d.qfrc_bias
        mj.mj_applyFT(
            self.m,
            self.d,
            -self.m.opt.gravity * self.mass,
            np.zeros(3),
            self.last_com,
            self.wid,
            self.effort,
        )
        self.balance_arm(self.effort)

    def previous_bow(self):
        return self.reference[:4]

    def play(self, b, **kw):
        # Between strokes, feel for persistent migration of the handle.
        # Adjust all ten hinges over the next stroke without opening the hand.
        end, mount = self.arm_sites[:2]
        relative = self.d.site_xmat[mount].reshape(3, 3).T @ (
            self.d.site_xpos[end] - self.d.site_xpos[mount]
        )
        self.pad_start = self.pad_shift
        dz = relative[2]
        # When lateral slip uses up the remaining clearance, reduce
        # vertical drift proactively. Keep the 2 mm rejection gate separate.
        slip = np.linalg.norm(relative)
        near_limit = slip > self.reserve
        change = (
            np.clip(dz, -0.00024, 0.00024)
            if abs(dz) > (0.00035 if near_limit else 0.00105)
            else 0.0
        )
        # Trim is finger travel in the contact Jacobian, not permitted
        # handle drift. When the normal trim saturates, use the measured
        # hinge reserves to keep centering without lifting any pad. Reserve
        # half the range for grip, and stay on the middle half of the frog.
        travel = 0.002
        if self.adaptive_trim and (slip > 0.00175 or abs(self.pad_start) > travel):
            joints = self.m.actuator_trnid[self.grip_control, 0]
            reserve = np.min(np.abs(self.m.jnt_range[joints]), axis=1) / 2
            travel = min(
                self.m.geom("frog").size[2] / 2,
                float(np.min(reserve / abs(RESEAT))),
            )
        self.pad_delta = (
            np.clip(self.pad_start + change, -travel, travel) - self.pad_start
        )
        self.last_trim = self.trim
        self.x0 = self.x
        self.slope = self.reference[2] - self.bow_state()[2]
        self.old_a = self.reference[2]
        self.new_a = b.angle
        self.duration = b.duration
        return super().play(b, **kw)

    def crossing(self, delta):
        return max(0.133, 0.172 * (abs(delta) / 0.48) ** 0.5)

    @staticmethod
    def transition(t):
        u = max(0.0, min(1.0, t))
        return u**3 * (10 - 15 * u + 6 * u * u)

    def approach_delay(self, transition_time):
        return max(0.0, transition_time - 0.134)

    def bow_height(self, angle, down, load, t):
        tail = self.duration - t - self.landing_delay
        self.push = load * smooth((t - 0.128) / 0.021) * smooth((tail - 0.024) / 0.039)
        top = tangent(self.new_a)
        if self.old_a != self.new_a:
            blend = (angle - self.old_a) / (self.new_a - self.old_a)
            top += (tangent(self.old_a) - top) * (1 - blend)
        self.time = t
        lift = (
            (1 - self.transition((t - 0.041) / 0.098))
            if t < 0.14
            else self.transition((0.068 - tail) / 0.059)
        )
        return top + 0.004 * lift

    def drive(self, reference):
        self.reference = reference
        self.d.ctrl[0] = reference[4]

    def move_arms(self, k):
        d, m = self.d, self.m
        dist, height, a, x, shift = self.reference
        # Adjust hand height smoothly for residual grip slip. Carry the
        # angular error along the changing lever arm during this stroke.
        self.trim = self.last_trim + (self.new_trim - self.last_trim) * self.transition(
            (k - 15) / 80
        )
        self.trim += self.slope * (x - self.x0) / cos(a)
        if self.pad_start or self.pad_delta:
            move = self.pad_delta * self.transition(
                (k / HZ - 0.17) / min(self.duration - 0.28, 0.50)
            )
            self.pad_shift = self.pad_start + move
            self.set_grip(self.squeeze)
            self.d.ctrl[self.grip_control] += RESEAT * self.pad_shift
            self.trim -= move / cos(a)
        aim = height
        height += self.trim
        r = np.array(command(dist, height, a, x, shift, 0.0))
        if getattr(self, "score_swivel", 0):
            from .stand import blend, pose, wrist

            r[:7] = pose(
                wrist(dist, height, a, x), a, self.score_swivel * blend(d.time)
            )
        vel = (r - self.ref) * HZ
        self.acc[self.arm_v] = (vel - self.vel) * HZ
        self.ref, self.vel = r, vel
        # Project the estimated weight, inertia and playing load onto
        # the WRIST Jacobian. effort is scratch memory for the servos.
        mj.mj_mulM(m, d, self.effort, self.acc)
        self.effort += d.qfrc_bias
        c, s = cos(a), sin(a)
        ox, oy, oz = self.com
        com = np.array(
            [(x + ox) * c + oz * s, LENGTH - dist + oy, height + oz * c - (x + ox) * s]
        )
        speed = (com - self.last_com) * HZ
        omega = (a - self.last_pitch) * HZ
        self.torque[1] = (omega - self.omega) * HZ * m.body_inertia[self.bid].max()
        force = self.mass * ((speed - self.com_speed) * HZ - m.opt.gravity)
        mj.mj_applyFT(m, d, force, self.torque, com, self.wid, self.effort)
        self.com_speed, self.last_com, self.last_pitch, self.omega = (
            speed,
            com,
            a,
            omega,
        )
        idx = max(range(4), key=lambda j: X[j] * s + Z[j] * c)
        self.touch[:] = X[idx], LENGTH - dist, Z[idx]
        normal = np.array([s, 0, c])
        goal = aim - tangent(a)
        desired = (goal - self.last_gap) * HZ
        self.last_gap = goal
        actual = (
            d.qpos[2]
            + d.qpos[0] * (-self.R[6] / self.R[0])
            - tangent(atan2(-self.R[6], self.R[0]))
        )
        closing = (
            d.qvel[2]
            - self.R[6] / self.R[0] * d.qvel[0]
            + (d.qpos[0] - X[idx]) / c**2 * d.qvel[4]
        )
        # Sample the unloaded gap before beginning descent, after lift
        # transients. Fast approach braking fades as force feedback takes over.
        if k == 14:
            self.new_trim = self.last_trim + max(-0.002, min(0.002, goal - actual))
        fix = (actual - goal) * 760 + 6.8 * (closing - desired)
        self.push += np.clip(fix, -0.7, 0.7) * (1 - smooth((self.time - 0.130) / 0.023))
        drag = self.R[::3].copy() * self.friction
        mj.mj_applyFT(
            m,
            d,
            drag - normal * self.push,
            np.zeros(3),
            self.touch,
            self.wid,
            self.effort,
        )
        self.balance_arm(self.effort)
        # The only external generalized force on the free joint is the
        # reaction of the travelling waves at the measured sounding wire.
        # MuJoCo solves the normal and five fingertip contacts separately.
        if self.friction:
            i = int(np.argmax(self.normals))
            self.touch[:] = (
                X[i],
                d.qpos[1] + (X[i] - d.qpos[0]) * self.R[3] / self.R[0],
                Z[i],
            )
            mj.mj_applyFT(
                m, d, -drag, np.zeros(3), self.touch, self.bid, d.qfrc_applied
            )

    def step_hand(self, row, *args):
        result = super().step_hand(row, *args)
        row[S : S + 3] = self.d.xpos[self.bid]
        row[S + 3 : S + 7] = self.d.xquat[self.bid]
        return result

    def audit_hand(self, trace, plan):
        report = super().audit_hand(trace, plan)
        report["hand_fields"] += tuple(
            "free_bow_" + k for k in ("x", "y", "z", "qw", "qx", "qy", "qz")
        )
        report["hand_geometry"]["free_bow"] = dict(start=S - 10)
        report["free_safety"] = dict(
            dof=6,
            actuated=False,
            gravity_m_s2=self.m.opt.gravity.tolist(),
            bow_mass_kg=float(self.mass),
            hinges_deg=np.rad2deg(np.stack([self.bend_min, self.bend_max])).tolist(),
            max_rotation_deg=float(
                np.rad2deg(
                    2 * np.arcsin(np.linalg.norm(trace[:, S - 3 : S], axis=1).max())
                )
            ),
        )
        return report
