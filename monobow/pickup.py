"""Take an unpowered bow from a stationary rest, then play with both arms."""

from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np

from .arms import NATIVE, command, numbers
from .freebow import S
from .grip import START
from .hand import SUBSTEPS
from .physics import HZ
from .reach import ReachBow, mount_hand
from .string import LENGTH
from .violin import tangent

RATE = HZ * SUBSTEPS
SAMPLE = RATE // 100  # 100 Hz viewer poses, with contact checks at every step.
CLOSED = round(0.440 * RATE)
CLEAR = round(0.525 * RATE)
Y, Z = 0.570, 0.165
SADDLE_OFFSET = (0.348, 0, -0.003)
SADDLE_HALF = (0.010, 0.005, 0.004)
REST = {
    "ledge": ("hair", [-0.085, Y, Z - 0.0053], [0.012, 0.010, 0.004]),
    "saddle": ("frog", np.add([0, Y, Z], SADDLE_OFFSET).tolist(), list(SADDLE_HALF)),
    "heel": ("pommel", [0.417, Y, Z + 0.018], [0.004, 0.008, 0.009]),
}


def rack(xml, rests=REST):
    mount_hand(xml)
    for name, (_, pos, size) in rests.items():
        ET.SubElement(
            xml.find("worldbody"),
            "geom",
            name=name,
            type="box",
            pos=numbers(pos),
            size=numbers(size),
            contype="256",
            conaffinity="255",
            condim="3",
            friction=".8 .001 .0001",
            priority="3",
            solref=".001 1",
            solimp=".98 .995 .00002",
        )


class RackRecontact(RuntimeError):
    """A loaded support after verified separation invalidates the lift."""


class PickupBow(ReachBow):
    assembly = staticmethod(rack)
    rests = REST
    approach = 0.054
    opening = -0.180
    prepare_steps = round(1.6 * RATE)

    def reset_bow(self):
        super().reset_bow()
        self.d.qpos[:3] = [0, Y, Z]
        self.d.qpos[self.grip_q] = self.opening
        if not np.isclose(self.m.opt.timestep * RATE, 1.0):
            raise ValueError("Expected one physics step per contact sample")
        self.holding = False
        self.rest_count = 0
        self.pick_trace = np.zeros((self.prepare_steps // SAMPLE, self.columns))
        self.rest_load = np.zeros(self.prepare_steps // SAMPLE)
        self.acquire_step = None
        self.last_rest = -1
        self.air_min = np.inf
        self.load_peak = 0.0
        self.air_drift = 0.0

    def initial_pose(self):
        super().initial_pose()
        return LENGTH - Y, Z + self.approach, 0, 0, 0, 0

    def setup_grip(self, add):
        super().setup_grip(add)
        for name, (part, _, _) in self.rests.items():
            add(part, name, "stand")
        self.rest_ids = {self.m.geom(name).id for name in self.rests}
        self.last_wrist = np.array([0, Y, Z + self.approach])
        self.hand_speed = np.zeros(3)

    def setup(self):
        super().setup()
        # Outside the acquisition phase, even a permitted support pair
        # becomes an unexpected collision.
        self.pairs = {
            pair: spec for pair, spec in self.pairs.items() if spec[0] != "stand"
        }

    def settle(self, k):
        d = self.d
        if k == CLOSED and (not self.holding or self.rest_count == 0):
            raise RuntimeError(
                "Do not lift without five contacts and a supported start"
            )
        self.before = d.qpos.copy()
        t = k * self.m.opt.timestep
        ease = self.transition
        close = ease((t - 0.320) / 0.110)
        lift = ease((t - 0.50) / 0.24)
        back = ease((t - 0.71) / 0.40)
        down = ease((t - 1.10) / 0.37)
        home = tangent(0) + 0.004
        z = (
            Z
            + self.approach * (1 - ease((t - 0.06) / 0.245))
            + 0.060 * lift
            + (home - Z - 0.060) * down
        )
        y = Y + (LENGTH - 0.055 - Y) * back
        x = -0.012 * lift * (1 - back)
        pos = np.array([x, y, z])
        self.servo(pos, close, ease((t - 0.44) / 0.06))

    def wrist_drive(self, pos):
        x, y, z = pos
        return np.array(command(LENGTH - y, z, 0, x, 0, 0)), pos + self.com

    def servo(self, pos, close, weight):
        d = self.d
        self.set_grip(self.squeeze)
        d.ctrl[self.grip_control] = (
            self.opening * (1 - close) + d.ctrl[self.grip_control] * close
        )
        r, center = self.wrist_drive(pos)
        vel = (r - self.ref) * RATE
        self.acc[self.arm_v] = (vel - self.vel) * RATE
        self.ref, self.vel = r, vel
        mj.mj_mulM(self.m, d, self.effort, self.acc)
        self.effort += d.qfrc_bias
        v = (pos - self.last_wrist) * RATE
        force = self.mass * ((v - self.hand_speed) * RATE - self.m.opt.gravity) * weight
        # Project the load into a scratch vector for wrist motor targets.
        # Never write feedforward effort to the free bow.
        mj.mj_applyFT(self.m, d, force, np.zeros(3), center, self.wid, self.effort)
        self.last_wrist, self.hand_speed = pos, v
        self.balance_arm(self.effort)

    def closed(self, k):
        return k >= CLOSED

    def clear(self, k):
        return k >= CLEAR

    def inspect(self, row, wrench):
        support = super().inspect(row, wrench)
        d = self.d
        if not self.preparing:
            return support
        k = self.count - 1
        load = 0.0
        for i, pair in enumerate(d.contact.geom.tolist()):
            if self.rest_ids.intersection(pair):
                mj.mj_contactForce(self.m, d, i, wrench)
                load += max(0.0, wrench[0])
        if load > 0:
            self.rest_count += 1
            self.last_rest = k
            if self.clear(k):
                raise RackRecontact("Returned to rack after pickup")
        if self.pressures.min() > 0:
            if self.acquire_step is None:
                self.acquire_step = k
            self.holding = True
        else:
            self.holding = False
        if self.closed(k) and not self.holding:
            raise RuntimeError("Lost the bow during transfer")
        self.load_peak = max(self.load_peak, float(max(self.pressures)))
        end, mount = self.arm_sites[:2]
        axes = d.site_xmat[mount].reshape(3, 3)
        delta = axes.T @ (d.site_xpos[end] - d.site_xpos[mount])
        if self.clear(k):
            self.air_min = min(self.air_min, float(min(self.pressures)))
            self.air_drift = max(self.air_drift, float(np.linalg.norm(delta)))
            if self.air_drift >= 0.002 or self.load_peak >= 12:
                raise RuntimeError("Unsafe lift")
        if k % SAMPLE == 0:
            q = self.before
            frame = self.pick_trace[k // SAMPLE]
            self.rest_load[k // SAMPLE] = load
            frame[18:22] = d.xpos[self.points[3:16:4], 1]
            frame[26:30] = q[39:59:5]
            frame[42] = -1
            frame[43] = support
            frame[45:105] = d.xpos[self.points].ravel()
            frame[105:125] = q[self.angles]
            frame[125] = q[-1]
            self.record_palm(frame)
            frame[NATIVE : NATIVE + 14] = q[self.arm_q]
            for j in range(2):
                off = NATIVE + 14 + j * 6
                frame[off : off + 3] = d.xpos[self.elbows[j]]
                frame[off + 3 : off + 6] = d.site_xpos[self.arm_sites[2 * j]]
            frame[START : START + 10] = q[self.grip_q]
            frame[START + 10 : START + 15] = self.pressures
            frame[START + 15 : START + 18] = delta
            rot = axes.T @ d.site_xmat[end].reshape(3, 3)
            quat = np.empty(4)
            mj.mju_mat2Quat(quat, rot.ravel())
            frame[START + 18 : START + 21] = quat[1:] * np.sign(quat[0])
            frame[S : S + 3] = d.xpos[self.bid]
            frame[S + 3 : S + 7] = d.xquat[self.bid]
        return support

    def audit_hand(self, trace, plan):
        report = super().audit_hand(trace, plan)
        report["pickup"] = self.preparation()
        report["hand_geometry"]["rack"] = self.rests
        return report

    def preparation(self):
        return dict(
            hz=RATE,
            steps=self.prepare_steps,
            approach_m=self.approach,
            contact_step=self.acquire_step,
            last_support_step=self.last_rest,
            loaded_steps=self.rest_count,
            peak_digit_N=self.load_peak,
            air_min_N=self.air_min,
            air_max_m=self.air_drift,
            rest_N=self.rest_load.round(6).tolist(),
            poses=self.pick_trace[:, 10:].round(8).tolist(),
        )
