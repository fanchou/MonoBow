"""A four-finger carriage, compliant tips and local transverse string modes.

The bow and all fingers live in one MuJoCo model. Each rail carries a
collocated vertical string coordinate (a moving sample, not a fret).
Only one finger may load the string at a time. The fast transverse waves
are solved separately in string.py, with a load-dependent termination.
"""

from math import hypot
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np

from .string import LENGTH

# Metres measured along the string from the nut, index to little finger.
SUBSTEPS = 4
HOMES = (0.033, 0.059, 0.083, 0.115)
RANGES = ((0.022, 0.037), (0.045, 0.069), (0.075, 0.093), (0.102, 0.149))
GAP = 0.00085
LIFT = 0.0026
RADIUS = 0.00056
PAD = 0.003
STIFFNESS = 3600.0
# Appended to the original ten motion columns, in SI units.
FIELDS = (
    "contact_position",
    "normal_force",
    "pad_compression",
    "string_travel",
    "board_force",
    "reflection",
    "tension",
    "max_overlap",
) + tuple(
    f"{kind}_{i}" for kind in ("rail", "plunge", "pad", "string") for i in range(1, 5)
)


def model_with_hand(arm, height):
    xml = ET.parse(arm)
    world, pairs, motors = [xml.find(k) for k in ("worldbody", "contact", "actuator")]
    # Split the rigid bow-side normal proxy off from the mobile stopped region.
    world.find("geom[@name='string']").set("fromto", "0 -.125 .19 0 -.023 .19")
    z = 0.19 + height
    world.find("geom[@name='fingerboard']").set(
        "pos", f"0 .106 {z - RADIUS - GAP - 0.009}"
    )
    for j, (home, (lo, hi)) in enumerate(zip(HOMES, RANGES, strict=True), 1):
        world.append(
            ET.fromstring(f"""
        <body name="rail{j}" pos="0 {0.205 - home} {z}">
          <joint name="shift{j}" type="slide" axis="0 -1 0" range="{lo - home - 0.001} {hi - home + 0.001}" damping=".2"/>
          <inertial pos="0 0 .018" mass=".024" diaginertia="1e-6 1e-6 1e-6"/>
          <body name="piston{j}" pos="0 0 {LIFT + PAD + RADIUS}">
            <joint name="push{j}" type="slide" axis="0 0 -1" damping="11" range="-.001 .006"/>
            <geom type="capsule" fromto="0 0 .004 0 0 .014" size=".0018" mass=".016"/>
            <body name="skin{j}">
              <joint name="squash{j}" type="slide" axis="0 0 1" stiffness="{STIFFNESS}"
                     damping="5" armature=".006" range="-.0004 .0017"/>
              <geom name="tip{j}" type="sphere" size="{PAD}" mass=".003"/>
            </body>
          </body>
          <body name="node{j}">
            <joint name="bend{j}" type="slide" axis="0 0 -1" damping="6" armature=".008" range="-.001 .0012"/>
            <geom name="wire{j}" type="capsule" fromto="0 -.0015 0 0 .0015 0" size="{RADIUS}" mass=".0002"/>
          </body>
        </body>""")
        )
        for surface in (f"tip{j}", "fingerboard"):
            ET.SubElement(
                pairs,
                "pair",
                geom1=surface,
                geom2=f"wire{j}",
                condim="1",
                solref=".00065 1",
                solimp=".97 .985 .00002",
            )
        ET.SubElement(
            motors, "position", joint=f"shift{j}", kp="3400", kv="24", forcerange="-8 8"
        )
        ET.SubElement(motors, "motor", joint=f"push{j}", forcerange="-6 4.8")
    return mj.MjModel.from_xml_string(ET.tostring(xml.getroot(), encoding="unicode"))


class Hand:
    def __init__(self, model, rig):
        self.tension = rig.tension
        self.targets = list(HOMES)
        self.pairs = {}
        for j in range(1, 5):
            wire = model.geom(f"wire{j}").id
            for surface in (f"tip{j}", "fingerboard"):
                self.pairs[tuple(sorted((model.geom(surface).id, wire)))] = (
                    j,
                    surface == "fingerboard",
                )
        self.wrench = np.zeros(6)

    def drive(self, data, bow, t, smooth):
        # Piston force is commanded, displacement is an outcome. The
        # low-level return servo disengages once the finger is down.
        for j, home in enumerate(HOMES):
            k = 4 + 4 * j
            shift, plunge, _, bend = data.qpos[k : k + 4]
            down = 0.0
            if j + 1 == bow.finger:
                self.targets[j] = bow.stop
                down = smooth((t - 0.056) / 0.052) * smooth(
                    (bow.duration - 0.030 - t) / 0.028
                )
            data.ctrl[4 + 2 * j] = self.targets[j] - home
            reach = (
                LIFT
                * smooth((t - 0.005) / 0.046)
                * smooth((bow.duration - 0.005 - t) / 0.027)
                if j + 1 == bow.finger
                else 0.0
            )
            data.ctrl[5 + 2 * j] = down * bow.force + (1 - down) * 1800 * (
                reach - plunge
            )
            # Restoring load of the two sloping spans at this moving point.
            x = home + shift
            data.qfrc_applied[k + 3] -= (
                self.tension * bend * (1 / hypot(x, bend) + 1 / hypot(LENGTH - x, bend))
            )

    def step(self, model, data, allowed):
        depth = 0.0
        for _ in range(SUBSTEPS):
            mj.mj_step(model, data)
            if data.geom_xpos[allowed[1], 2] <= data.geom_xpos[allowed[0], 2]:
                raise RuntimeError("bow crossed string plane")
            contacts = data.contact
            for pair, dist in zip(
                contacts.geom.tolist(), contacts.dist.tolist(), strict=True
            ):
                if tuple(pair) == allowed:
                    continue
                if tuple(sorted(pair)) not in self.pairs:
                    raise RuntimeError(f"unexpected contact at {data.time}")
                depth = max(depth, -dist)
        if depth > 0.00006:
            raise RuntimeError(f"excessive contact overlap {depth} at {data.time}")
        return depth

    def observe(self, model, data, allowed, out):
        contact = None
        self.bow_index = -1
        pad = seat = stop = bend = compression = 0.0
        loaded = 0
        contacts = data.contact
        for i, g in enumerate(contacts.geom.tolist()):
            pair = tuple(g)
            if pair == allowed and contact is None:
                contact = contacts[i]
                self.bow_index = i
                continue
            pair = tuple(sorted(pair))
            if pair not in self.pairs:
                raise RuntimeError(f"unexpected contact {pair} at {data.time}")
            j, board = self.pairs[pair]
            if loaded and j != loaded:
                raise RuntimeError("overlapping string stops")
            loaded = j
            mj.mj_contactForce(model, data, i, self.wrench)
            if board:
                seat += max(0.0, self.wrench[0])
            else:
                pad += max(0.0, self.wrench[0])
                stop = 0.205 - contacts.pos[i, 1]
            compression, bend = data.qpos[4 * j + 2 : 4 * j + 4]
        out[8:12] = data.qpos[4::4] + HOMES
        out[12:16] = data.qpos[5::4]
        out[16:20] = data.qpos[6::4]
        out[20:24] = data.qpos[7::4]
        # A soft touch damps the open string. A seated wire presents a
        # much stiffer termination. This passive split is a reduced model.
        clamped = min(pad, seat)
        reflection = clamped / (clamped + 0.006)
        tension = self.tension
        length = LENGTH
        if pad > 0:
            length = hypot(LENGTH - stop, bend)
            tension += 4300 * (length + hypot(stop, bend) - LENGTH) / LENGTH
        out[:7] = stop, pad, compression, bend, seat, reflection, tension
        return contact, length, tension, reflection, (1 - reflection) / (1 + pad * 0.65)


def check_hand_limits(model, trace):
    """The four moving coordinates per digit are saved in four contiguous banks."""
    joints = trace[:, 18:34].reshape(-1, 4, 4).transpose(0, 2, 1).copy()
    joints[:, :, 0] -= HOMES
    lower, upper = model.jnt_range[4:].reshape(4, 4, 2).transpose(2, 0, 1)
    if (joints < lower).any() or (joints > upper).any():
        raise RuntimeError("left hand joint limit exceeded")
    if (np.diff(trace[:, 18:22], axis=1) < 2 * PAD).any():
        raise RuntimeError("adjacent fingertips crossed")
