"""Serial left arm. The palm is a rigid child of the wrist, with no carriage."""

import mujoco as mj
import numpy as np

from .arms import NECK, numbers, quat
from .dexterous import WRIST
from .freebow import free_model
from .steady import SteadyBow


def mount_hand(xml):
    free_model(xml)
    world = xml.find("worldbody")
    palm = world.find("body[@name='palm']")
    wrist = world.find(".//body[@name='neck_wrist']")
    world.remove(palm)
    wrist.append(palm)
    palm.attrib.update(pos=numbers(-NECK.frame.T @ WRIST), quat=quat(NECK.frame.T))
    for joint in ["hand", "give"]:
        palm.remove(palm.find(f"joint[@name='{joint}']"))
    motors = xml.find("actuator")
    motors.remove(motors.find("position[@joint='hand']"))
    xml.remove(xml.find("equality"))
    # The bearing and the palm now belong to the same rigid body.
    contact = xml.find("contact")
    contact.remove(contact.find("exclude[@body1='palm']"))
    # Retune the seven left servos for the attached hand, retaining their torque caps.
    for i, a in enumerate(list(motors)[27:34]):
        a.set("kp", str([2400, 2400, 980, 1650, 300, 300, 240][i]))
        a.set("kv", str([26, 26, 5, 12, 0.75, 0.75, 0.55][i]))


class ReachBow(SteadyBow):
    assembly = staticmethod(mount_hand)
    arm_shift = True
    # Bow (7), four wires, bow arm (7+10), neck arm (7), five digits (25).
    joints, actuators, welds = 60, 44, 0
    q_offset, motor_offset = 29, -5
    arm_q = np.r_[11:18, 28:35]
    arm_v = arm_q - 1
    drives = slice(20, 34)
    first_arm = 5
    grip_q = slice(18, 28)
    grip_control = slice(34, 44)
    pose_start = SteadyBow.columns
    columns = pose_start + 7

    def check_palm(self):
        self.palm_id = self.m.body("palm").id
        driven = self.m.jnt_type[self.m.actuator_trnid[:, 0]]
        self.rails = int(np.count_nonzero(driven == mj.mjtJoint.mjJNT_SLIDE))
        if (
            self.rails
            or self.m.body_parentid[self.palm_id] != self.m.body("neck_wrist").id
        ):
            raise ValueError("Expected a wrist-mounted palm with no linear drives")

    def initial_pose(self):
        self.check_palm()
        return (*self.bow_state(), 0.0, 0.0)

    def step_hand(self, row, *args):
        result = super().step_hand(row, *args)
        # mj_step populates the transforms of the preceding qpos. Sample
        # the rigid palm alongside the elbow and fingertip transforms.
        self.record_palm(row)
        return result

    def record_palm(self, row):
        d = self.d
        pos = d.xpos[self.palm_id]
        row[35], row[44] = pos[1:]
        row[self.pose_start : self.pose_start + 3] = pos
        row[self.pose_start + 3 :] = d.xquat[self.palm_id]

    def previous_shift(self):
        return self.reference[4]

    def drive(self, reference):
        self.reference = reference

    def balance_arm(self, applied):
        d = self.d
        d.qfrc_applied.fill(0)
        # Only the four string deflection coordinates use the instrument frame.
        d.qfrc_applied[6:10] = d.qfrc_bias[6:10]
        d.ctrl[self.drives] = (
            self.ref + (self.vel * self.kv + applied[self.arm_v]) / self.kp
        )

    def audit_hand(self, trace, plan):
        d = super().audit_hand(trace, plan)
        d["hand_fields"] += tuple(
            "palm_" + s for s in ("x", "y", "z", "qw", "qx", "qy", "qz")
        )
        d["hand_geometry"]["palm_pose"] = self.pose_start - 10
        d["shift_safety"] = dict(
            rails=self.rails,
            welds=self.m.neq,
            range_m=[float(trace[:, 35].min()), float(trace[:, 35].max())],
        )
        return d
