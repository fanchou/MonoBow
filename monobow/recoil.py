"""Two-axis waist under shoulder impact during the silent feedback interval.

The stopped instrument, arms and torso form one lumped inertia. A moving
effective tip mass hits a compliant shoulder pad. Its incoming speed is a
model parameter, not a measurement of the illustrated flexible cord.
"""

from functools import lru_cache

import mujoco as mj
import numpy as np

from .feedback import FPS

RATE = 4000
# The page pivot is (35,57,0) and the contact site (-120.92201,165,6)
# in the same tabletop frame. SI conversion here uses stage millimetres.
SITE = np.array([-0.15592201, 0.108, 0.006])
NORMAL = np.array([0.93, 0.0, -0.37])
NORMAL /= np.linalg.norm(NORMAL)


def model():
    def xyz(v):
        return " ".join(str(x) for x in v)

    return mj.MjModel.from_xml_string(f"""
    <mujoco>
      <compiler angle="radian"/>
      <option gravity="0 0 0" timestep="{1 / RATE}" integrator="implicitfast"/>
      <default><geom condim="1" solref=".001 1" solimp=".95 .99 .0004"/></default>
      <worldbody>
        <body name="torso">
          <joint name="yaw" axis="0 1 0" stiffness="3.2" damping=".25" range="-.19 .19"/>
          <joint name="roll" axis="0 0 1" stiffness="4.2" damping=".31" range="-.24 .24"/>
          <inertial pos="0 .1 0" mass="1.1" diaginertia=".009 .014 .011"/>
          <geom name="shoulder" type="sphere" pos="{xyz(SITE + 0.019 * NORMAL)}" size=".019"/>
        </body>
        <body name="tip" pos="{xyz(SITE - 0.006 * NORMAL)}">
          <joint type="slide" axis="{xyz(NORMAL)}"/>
          <geom name="tip" type="sphere" mass=".072" size=".006"/>
        </body>
      </worldbody>
    </mujoco>""")


@lru_cache(maxsize=8)
def impact(speed):
    m = model()
    d = mj.MjData(m)
    d.qvel[2] = speed
    angles = np.zeros((RATE + 1, 2))
    wrench = np.empty(6)
    impulse = 0.0
    depth = 0.0
    for i in range(RATE):
        mj.mj_step(m, d)
        if d.ncon:
            mj.mj_contactForce(m, d, 0, wrench)
            impulse += wrench[0] / RATE
            depth = max(depth, -d.contact.dist[0])
        angles[i + 1] = d.qpos[:2]
    if np.any(abs(angles) > m.jnt_range[:2, 1]):
        raise ValueError("Waist joint range exceeded")
    # Interpolate instead of rounding samples at the 4000/60 clock boundary.
    keys = np.linspace(0, RATE, FPS + 1)
    values = np.stack(
        [np.interp(keys, np.arange(RATE + 1), c) for c in angles.T], axis=1
    )
    return dict(
        speed_m_s=speed,
        impulse_Ns=float(impulse),
        compression_m=float(depth),
        angles=values.round(9).tolist(),
    )


def attach(result):
    """Cache by wind-up duration. Only a rejected note can generate contact."""
    profiles = {}
    for row in result["rows"]:
        e = row["event"]
        if "impact" not in e:
            continue
        if row["audio"]["passed"] or e["ready"] - e["impact"] != FPS:
            raise ValueError("Inconsistent impact clock")
        span = e["impact"] - e["wind"]
        profiles[str(span)] = impact(8.5 * 36 / span)
    result["waist"] = profiles
