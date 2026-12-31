"""Four commanded joints. Only the solved normal load and actual contact kinematics excite sound."""

from dataclasses import dataclass
from math import acos, atan2, pi, sin, sqrt
from pathlib import Path

import mujoco as mj
import numpy as np

from .hand import FIELDS, RANGES, SUBSTEPS, Hand, check_hand_limits, model_with_hand
from .string import DENSITY, LENGTH, RATE, TENSION, junction, radiate

HZ = 1000
NS = RATE // HZ
ARM = Path(__file__).with_name("arm.xml")


@dataclass(frozen=True)
class Stroke:
    load: float  # N nominal servo preload; positive pushes down
    speed: float  # m/s
    distance: float  # bow-to-bridge position in m
    attack: float  # ramp seconds
    accent: float  # starting preload relative to steady value


@dataclass(frozen=True)
class Rig:
    height: float = 0.0  # m string height perturbation
    mu: float = 0.77
    tension: float = TENSION
    tracking: float = 0.0  # fractional speed ripple


def solve(x, y):
    dx, dy = x + 0.53, y - 0.255
    q2 = acos((dx * dx + dy * dy - 0.18) / 0.18)
    q1 = atan2(dy, dx) - q2 * 0.5
    return q1, q2, -q1 - q2


def smooth(x):
    u = max(0.0, min(1.0, x))
    return u * u * (3 - 2 * u)


def check_contacts(model, data, allowed):
    """Return the single acoustic contact. Never score a collision as a note."""
    # The planar wrist never tilts. At every step the ribbon centreline
    # must remain above the string, even if a large step skipped contact.
    if data.geom_xpos[allowed[1], 2] <= data.geom_xpos[allowed[0], 2]:
        raise RuntimeError(f"bow crossed string plane at {data.time:.6f}s")
    if not data.ncon:
        return None
    contact = data.contact[0]
    if data.ncon != 1 or tuple(contact.geom) != allowed:
        pairs = [
            "/".join(model.geom(int(g)).name for g in c.geom) for c in data.contact
        ]
        raise RuntimeError(f"unexpected contact at {data.time:.6f}s: {pairs}")
    return contact


@dataclass(frozen=True)
class Bow:
    stroke: Stroke
    duration: float
    stop: float = 0.0  # distance from nut to an ideal rigid stop, metres
    direction: int = 1


@dataclass(frozen=True)
class Fingering(Bow):
    """The stop is now a rail target. Only detected contact stops the waves."""

    finger: int = 0
    force: float = 0.0


def _check(bow, rig):
    if isinstance(bow, Fingering):
        if not (
            type(bow.finger) is int and 0 <= bow.finger <= 4 and 0 <= bow.force <= 4.2
        ):
            raise ValueError("invalid finger or force")
        if bow.finger:
            low, high = RANGES[bow.finger - 1]
            if not low <= bow.stop <= high:
                raise ValueError("finger outside rail")
        elif bow.stop or bow.force:
            raise ValueError("open string has no stop")

    s, duration = bow.stroke, bow.duration
    if not (
        0.018 <= s.distance <= 0.095
        and 0.015 <= s.speed <= 0.225
        and 0.025 <= s.attack <= 0.36
        and -1 <= s.load <= 3.6
        and 0.15 <= s.accent <= 1.9
        and duration >= 1.0
        and 0 <= bow.stop <= (0.149 if isinstance(bow, Fingering) else 0.12)
        and bow.direction in (-1, 1)
        and s.speed * (duration - 0.2) <= 0.54
        and abs(rig.height) < 0.003
        and 40 < rig.tension < 70
        and 0 <= rig.mu <= 1.5
        and abs(rig.tracking) <= 0.1
    ):
        raise ValueError("outside simulation envelope")


def play(stroke, rig=Rig(), duration=2.5, *, feedback=True, regulate=True):
    # Keep the original centred single-stroke trajectory.
    x = -0.329 - stroke.speed * (duration - 0.27 - stroke.attack * 0.5) / 2
    return perform(
        [Bow(stroke, duration)], rig, start=x, feedback=feedback, regulate=regulate
    )


def perform(bows, rig=Rig(), *, start=-0.45, feedback=True, regulate=True):
    """One continuous MuJoCo and waveguide run. No score or target frequencies."""
    if not bows or not -0.58 <= start <= -0.08:
        raise ValueError("invalid bow programme")
    for bow in bows:
        _check(bow, rig)
    physical = isinstance(bows[0], Fingering)
    if any(isinstance(b, Fingering) != physical for b in bows):
        raise ValueError("cannot switch instruments during a take")
    model = (
        model_with_hand(ARM, rig.height)
        if physical
        else mj.MjModel.from_xml_path(str(ARM))
    )
    hand = Hand(model, rig) if physical else None
    assert model.opt.timestep == 1 / HZ
    if physical:
        model.opt.timestep = 1 / (SUBSTEPS * HZ)
    model.geom_pos[model.geom("string").id, 2] += rig.height
    data = mj.MjData(model)
    body = model.body("carriage").id
    count = sum(round(b.duration * HZ) for b in bows)
    load = np.zeros(count * NS)
    left, right = np.zeros(256), np.zeros(256)
    trace = np.zeros((count, 10 + (len(FIELDS) if physical else 0)))
    x = start
    y = -0.125 + bows[0].stroke.distance
    data.qpos[:4] = [*solve(x, y), 0.003]
    mj.mj_forward(model, data)
    allowed = (model.geom("string").id, model.geom("hair").id)
    c = check_contacts(model, data, allowed)
    wrench = np.zeros(6)
    wave = sqrt(rig.tension / DENSITY)
    ft = prev_n = prev_v = correction = 0.0
    # Friction is fed back as the opposite force on the carriage one tick later.
    offset = 0
    for bow in bows:
        s, duration = bow.stroke, bow.duration
        # A new finger command requires an unloaded bow. The ideal control
        # changes length here. The physical instrument uses solved contacts below.
        if offset and c is not None:
            raise RuntimeError("finger change under bow load")
        length = LENGTH if hand else LENGTH - bow.stop
        grip, leak = 1.0, 0.0
        old_y, dest_y = y, -0.125 + s.distance
        correction = 0.0
        for step in range(round(duration * HZ)):
            k = offset + step
            t = step / HZ
            y = old_y + (dest_y - old_y) * smooth(t / 0.09)
            move = smooth((t - 0.095) / s.attack) * smooth(
                (duration - 0.09 - t) / 0.105
            )
            x += (
                bow.direction
                * s.speed
                * move
                * (1 + rig.tracking * sin(2 * pi * 3.7 * t))
                / HZ
            )
            if not -0.592 < x < -0.068:
                raise ValueError("insufficient bow travel")
            down = smooth((t - 0.03) / 0.105) * smooth((duration - 0.035 - t) / 0.105)
            pre = s.load * (1 + (s.accent - 1) * (1 - smooth((t - 0.16) / 0.28)))
            data.ctrl[:4] = [
                *solve(x, y),
                0.003 * (1 - down) - down * (pre + correction) / 1600,
            ]
            data.qfrc_applied[:] = data.qfrc_bias
            if hand:
                hand.drive(data, bow, t, smooth)
            data.xfrc_applied[body, :] = 0
            if feedback and ft and c is not None:
                data.xfrc_applied[body, 0] = -ft
                data.xfrc_applied[body, 5] = ft * (c.pos[1] - data.xipos[body, 1])
            if hand:
                trace[k, 17] = hand.step(model, data, allowed)
            else:
                mj.mj_step(model, data)
            n = v = 0.0
            dist = y + 0.125 if offset else s.distance
            if hand:
                c, length, tension, grip, leak = hand.observe(
                    model, data, allowed, trace[k, 10:]
                )
                wave = sqrt(tension / DENSITY)
            else:
                c = check_contacts(model, data, allowed)
            if c is not None:
                mj.mj_contactForce(model, data, hand.bow_index if hand else 0, wrench)
                n = max(0.0, wrench[0])
                dist = c.pos[1] + 0.125
                # All body rotations are about Z. Evaluate v at the solved contact point.
                vel = data.cvel[body]
                v = vel[3] - vel[2] * (
                    c.pos[1] - data.subtree_com[model.body_rootid[body], 1]
                )
            if not (0.008 < dist < length - 0.008):
                raise RuntimeError("junction outside the speaking length")
            ft = junction(
                left,
                right,
                k * NS,
                load,
                NS,
                2 * dist * RATE / wave,
                2 * (length - dist) * RATE / wave,
                2 * DENSITY * wave,
                rig.mu,
                prev_n,
                n,
                prev_v,
                v,
                grip,
                leak,
                2 * (LENGTH - dist) * RATE / wave,
            )
            # Low-level normal-force integral trim. No pitch information here.
            if regulate and 0.14 < t < duration - 0.15:
                correction = min(0.16, max(-0.16, correction + 0.036 * (pre - n)))
            prev_n, prev_v = n, v
            trace[k, :4] = data.qpos[:4]
            trace[k, 4:10] = n, v, dist, ft, data.xpos[body, 0], data.xpos[body, 1]
        offset += round(duration * HZ)
    if not np.isfinite(trace).all() or abs(data.time - count / HZ) > 0.001:
        raise RuntimeError("invalid physics run")
    # mj_step reports contacts for the start of its integration interval.
    mj.mj_fwdPosition(model, data)
    check_contacts(model, data, allowed)
    if (trace[:, :4] < model.jnt_range[:4, 0]).any() or (
        trace[:, :4] > model.jnt_range[:4, 1]
    ).any():
        raise RuntimeError("joint limit exceeded")
    if hand:
        check_hand_limits(model, trace)
    return radiate(load), trace
