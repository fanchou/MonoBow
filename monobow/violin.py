"""Four physical bow contacts and moving finger stops. SI units throughout.

Only the normal direction of a wire is resolved in MuJoCo. Tangential waves
on four independent delay lines feed back friction into the bow slide.
"""

import copy
from dataclasses import dataclass
from math import cos, hypot, pi, sin, sqrt, tan

import mujoco as mj
import numpy as np
from scipy.signal import butter, lfilter, sosfilt

from .hand import GAP, HOMES, LIFT, PAD, RADIUS, RANGES, STIFFNESS, SUBSTEPS
from .physics import HZ, NS, Fingering, smooth
from .string import LENGTH, MODES, RATE, SR, junction

STRINGS = "GDAE"
X = (-0.015, -0.005, 0.005, 0.015)
Z = tuple(-x * x / (2 * 0.043) for x in X)
HAIR = 0.0013
TENSIONS = (47.0, 49.0, 55.659, 66.0)
TUNING = (195.99772, 293.66477, 440.0, 659.25511)
DENSITIES = tuple(
    f / (2 * LENGTH * h) ** 2 for f, h in zip(TENSIONS, TUNING, strict=True)
)
EXTRA = (
    "tilt_rad",
    "shift_m",
    *(f"load_{s}" for s in STRINGS),
    "hand_x",
    "bow_overlap",
    "stop_wire",
)


@dataclass(frozen=True)
class Gesture(Fingering):
    angle: float = 0.0
    lateral: float = 0.0
    shift: float = 0.0
    depth: float = 0.0
    rate: float = 0.0


@dataclass(frozen=True)
class PhraseGesture(Gesture):
    """All times in seconds. The score sets the beat clock, not the envelopes."""

    onset: float = 0.095
    cutoff: float = 0.056
    vibrato_in: float = 0.12
    vibrato_out: float = 0.09


@dataclass(frozen=True)
class ArcGesture(PhraseGesture):
    """join connects to the preceding note. lead is the palm's head start."""

    join: bool = False
    lead: float = 0.0
    transfer: float = 0.0


def handoff(before, after, j, u):
    """One transfer in boundary time. Seat the nut-side finger first.
    Only the contact closest to the bridge terminates the speaking string.
    """
    u += after.transfer
    if j == before.finger == after.finger:
        return 1.0, 1.0
    if j == after.finger:
        since = u + (0.093 if j < before.finger else 0.032)
        return smooth(since / 0.045), smooth((since - 0.035) / 0.040)
    since = u - (0.026 if j < after.finger else -0.013)
    return 1 - smooth(since / 0.042), 1 - smooth((since + 0.007) / 0.021)


def bow_parts():
    bodies = [
        f"""<body name="wrist" pos="0 {LENGTH} 0">
      <joint name="bridge" type="slide" axis="0 -1 0" range=".018 .095"/>
      <joint name="height" type="slide" axis="0 0 1" range="-.002 .015"/>
      <joint name="tilt" type="hinge" axis="0 1 0" range="-.55 .55"/>
      <inertial pos="0 0 0" mass=".046" diaginertia=".0005 .0005 .0005"/>
      <body name="bow">
       <joint name="travel" type="slide" axis="1 0 0" range="-.28 .28" armature=".032"/>
       <geom name="hair" type="capsule" fromto="-.31 0 0 .31 0 0" size=".0013" mass=".001"/>
      </body></body>"""
    ]
    motors = [
        """<position joint="bridge" kp="3000" kv="24"/>
      <position joint="height" kp="1600" kv="19"/>
      <position joint="tilt" kp="36" kv=".27"/>
      <position joint="travel" kp="2400" kv="17"/>
      <position joint="hand" kp="7400" kv="76"/>"""
    ]
    pairs = []

    def pair(a, b):
        pairs.append(
            f'<pair geom1="{a}" geom2="{b}" condim="1" solref=".00065 1" solimp=".97 .985 .00002"/>'
        )

    for i, (x, z) in enumerate(zip(X, Z, strict=True)):
        bodies.append(f'''<geom name="strand{i}" type="capsule" fromto="{x} .212 {z} {x} .33 {z}" size="{RADIUS}"/>
         <geom name="board{i}" type="box" pos="{x} .105 {z - RADIUS - GAP - 0.004}" size=".0048 .105 .004"/>''')
        pair("hair", f"strand{i}")
    return bodies, motors, pairs, pair


def model():
    """Gravity-balanced wrist and carriage. Each rail samples all four wires."""
    bodies, motors, pairs, pair = bow_parts()
    bodies.append("""<body name="palm">
      <joint name="hand" type="slide" axis="0 1 0" range="-.002 .062"/>
      <inertial pos="0 0 .024" mass=".072" diaginertia=".0001 .0001 .0001"/>""")
    for j, (home, (lo, hi)) in enumerate(zip(HOMES, RANGES, strict=True)):
        bodies.append(f'''<body name="rail{j}" pos="0 {home} 0">
        <joint name="rail{j}" type="slide" axis="0 1 0" range="{lo - home - 0.001} {hi - home + 0.001}"/>
        <inertial pos="0 0 .016" mass=".012" diaginertia="1e-6 1e-6 1e-6"/>
        <body pos="0 0 {LIFT + PAD + RADIUS}">
          <joint name="side{j}" type="slide" axis="1 0 0" range="-.018 .018"/>
          <joint name="push{j}" type="slide" axis="0 0 -1" damping="11" range="-.001 .009"/>
          <geom type="capsule" fromto="0 0 .004 0 0 .014" size=".0018" mass=".016"/>
          <body>
            <joint type="slide" axis="0 0 1" stiffness="{STIFFNESS}" damping="5" armature=".006" range="-.0004 .0017"/>
            <geom name="tip{j}" type="sphere" size="{PAD}" mass=".003"/>
          </body></body>''')
        for i, (x, z) in enumerate(zip(X, Z, strict=True)):
            bodies.append(f'''<body pos="{x} 0 {z}">
             <joint type="slide" axis="0 0 -1" damping="6" armature=".008" range="-.001 .0012"/>
             <geom name="wire{j}_{i}" type="capsule" fromto="0 -.0015 0 0 .0015 0" size="{RADIUS}" mass=".0002"/>
             </body>''')
            for g in [f"tip{j}", f"board{i}"]:
                pair(g, f"wire{j}_{i}")
        bodies.append("</body>")
        motors.append(f"""<position joint="rail{j}" kp="3400" kv="24"/>
          <position joint="side{j}" kp="2600" kv="15"/>
          <motor joint="push{j}" forcerange="-6 4.8"/>""")
    return mj.MjModel.from_xml_string(f'''<mujoco>
     <compiler angle="radian"/>
     <option timestep="{1 / (HZ * SUBSTEPS)}" integrator="implicitfast" gravity="0 0 0"/>
     <default><geom contype="0" conaffinity="0"/></default>
     <worldbody>{"".join(bodies)}</body></worldbody>
     <contact>{"".join(pairs)}</contact>
     <actuator>{"".join(motors)}</actuator></mujoco>''')


def tangent(angle):
    return max(x * tan(angle) + z for x, z in zip(X, Z, strict=True)) + (
        HAIR + RADIUS
    ) / cos(angle)


class Body:
    """Causal bridge filter and anti-alias decimator. Preserve all filter tails."""

    def __init__(self):
        self.modes = []
        for f, q, w in [*MODES, (238, 3, 0.43), (920, 3, 0.28)]:
            theta = 2 * pi * f / RATE
            a = sin(theta) / (2 * q)
            self.modes.append(
                ([w * a, 0, -w * a], [1 + a, -2 * cos(theta), 1 - a], np.zeros(2))
            )
        self.sos = np.vstack(
            [
                butter(2, (90, 6500), btype="band", fs=RATE, output="sos"),
                butter(10, 9000, fs=RATE, output="sos"),
            ]
        )
        self.state = np.zeros((len(self.sos), 2))

    def emit(self, load):
        y = 0.23 * load
        for b, a, state in self.modes:
            part, z = lfilter(b, a, load, zi=state)
            state[:] = z
            y += part
        y, self.state = sosfilt(self.sos, y, zi=self.state)
        return y[:: RATE // SR] * 0.86


class Violin:
    monitor = None
    tensions = TENSIONS
    rosin = 0.77
    roll_rate = float("inf")

    def __init__(self, rig=None):
        self.m = rig or model()
        self.d = mj.MjData(self.m)
        self.reset_bow()
        self.left = np.zeros((4, 1024))
        self.right = self.left.copy()
        self.body = Body()
        self.x = self.friction = self.velocity = 0.0
        self.normals = [0.0] * 4
        self.setup()

    q_offset = motor_offset = 0

    def reset_bow(self):
        self.d.qpos[:4] = [0.055, tangent(0) + 0.004, 0.0, 0.0]

    def bow_state(self):
        return self.d.qpos[:4]

    def crossing(self, delta):
        return max(0.079, abs(delta) / self.roll_rate)

    transition = staticmethod(smooth)

    def previous_shift(self):
        return float(self.d.qpos[4 + self.q_offset])

    def previous_bow(self):
        return self.bow_state()

    def bow_speed(self):
        return self.d.qvel[3] - sin(self.d.qpos[2]) * self.d.qvel[1]

    def drive(self, reference):
        d = self.d
        d.ctrl[:5] = reference
        d.qfrc_applied[:] = d.qfrc_bias
        d.qfrc_applied[3] -= self.friction

    def check_path(self, limits):
        m = self.m
        bad = (limits < m.jnt_range[:, 0]) | (limits > m.jnt_range[:, 1])
        if bad.any():
            raise RuntimeError(f"Joint limit {np.where(bad.any(axis=0))}")

    def setup(self):
        self.pairs = {}
        for i in range(4):

            def add(a, b, kind, j=-1, lane=i):
                self.pairs[tuple(sorted((self.m.geom(a).id, self.m.geom(b).id)))] = (
                    kind,
                    j,
                    lane,
                )

            add("hair", f"strand{i}", "bow")
            for j in range(4):
                add(f"tip{j}", f"wire{j}_{i}", "finger", j)
                add(f"board{i}", f"wire{j}_{i}", "board", j)

    def fork(self):
        return copy.deepcopy(self, {id(self.m): self.m})

    def play(self, b, *, previous=None, following=None):
        # Both ends of a slur share exactly the same actuator curve.
        incoming = previous if getattr(b, "join", False) else None
        outgoing = following if getattr(following, "join", False) else None
        if getattr(b, "join", False) and previous is None:
            raise ValueError("missing slur origin")
        for other in (incoming, outgoing):
            if other is None:
                continue
            if (
                not other.finger
                or not b.finger
                or b.angle != other.angle
                or b.lateral != other.lateral
                or b.direction != other.direction
                or b.shift != other.shift
                or b.finger == other.finger
                and abs(b.stop - other.stop) > 0.024
            ):
                raise ValueError("incompatible slur")
        if abs(getattr(b, "transfer", 0)) > 0.021 or (
            getattr(b, "transfer", 0) and not incoming
        ):
            raise ValueError("Invalid transfer timing")
        lead = getattr(b, "lead", 0)
        advance = getattr(following, "lead", 0)
        if (
            not (0 <= lead <= 0.022 and 0 <= advance <= 0.022)
            or (incoming and lead)
            or (outgoing and advance)
        ):
            raise ValueError("invalid shift timing")
        s = b.stroke
        onset, cutoff, vib_in, vib_out = 0.095, 0.056, 0.12, 0.09
        if isinstance(b, PhraseGesture):
            onset, cutoff = b.onset, b.cutoff
            vib_in, vib_out = b.vibrato_in, b.vibrato_out
            if not (
                0.055 <= onset <= 0.15
                and 0.028 <= cutoff <= 0.107
                and 0.04 <= vib_in <= 0.34
                and 0.04 <= vib_out <= 0.23
            ):
                raise ValueError("invalid phrasing")
        if not (
            0.5 <= b.duration <= 2
            and b.direction in (-1, 1)
            and 0.025 <= s.distance <= 0.085
            and 0.02 <= s.load <= 0.36
            and 0.08 <= s.speed <= 0.27
            and 0.035 <= s.attack <= 0.17
            and 0.5 <= s.accent <= 1.5
            and abs(b.angle) <= 0.48
            and 0 <= b.shift <= 0.058
            and abs(b.lateral) <= 0.015
            and 0 <= b.depth <= 0.003
            and 0 <= b.rate <= 8
            and type(b.finger) is int
            and 0 <= b.finger <= 4
            and 0 <= b.force <= 4.2
        ):
            raise ValueError("invalid gesture")
        if b.finger:
            low, high = RANGES[b.finger - 1]
            if not low + b.depth <= b.stop <= high - b.depth:
                raise ValueError("out of reach")
        elif any([b.force, b.depth, b.stop]):
            raise ValueError("open string cannot be stopped")
        m = self.m
        n = round(b.duration * HZ)
        monitor = self.monitor
        steer = getattr(monitor, "bridge", None)
        sense_grip = monitor.sense_grip if getattr(monitor, "guard", False) else None
        if monitor is not None:
            monitor.start(b)
            microphone = np.empty(round(b.duration * SR))
            block = HZ // 50
            if n % block:
                raise ValueError("Feedback requires whole 20 ms blocks")
        loads = np.zeros((4, n * NS))
        trace = np.zeros((n, self.columns))
        limits = np.empty((n * SUBSTEPS, m.nq))
        old_dist, _, old_angle, _ = map(float, self.previous_bow())
        old_shift = self.previous_shift()
        # The drive's mean roll-rate bound applies only to the initial
        # crossing. The strike and release schedule stays on the score clock.
        transition_time = self.crossing(b.angle - old_angle)
        self.landing_delay = self.approach_delay(transition_time)
        side = self.initial_hand()
        wrench = np.zeros(6)
        correction = self.correction if incoming else 0.0
        if incoming and (
            self.normals.count(0.0) != 3 or self.velocity * b.direction <= 0
        ):
            raise ValueError("slur requires a loaded moving bow")
        for k, row in enumerate(trace):
            t = k / HZ
            tail = b.duration - t
            transition = self.transition(t / transition_time)
            angle = old_angle + (b.angle - old_angle) * transition
            down = (1 if incoming else smooth((t - 0.061) / 0.075)) * (
                1 if outgoing else smooth((tail - 0.022) / 0.082)
            )
            pre = s.load * (1 + (s.accent - 1) * (1 - smooth((t - 0.16) / 0.28)))
            speed = s.speed
            if incoming:
                blend = smooth(t / 0.060)
                speed = incoming.stroke.speed + (speed - incoming.stroke.speed) * blend
                pre = incoming.stroke.load + (pre - incoming.stroke.load) * blend
            if monitor is not None:
                pre, speed, stop_bias = monitor.control(k, pre, speed)
            self.x += (
                b.direction
                * speed
                * (1 if incoming else smooth((t - onset) / s.attack))
                * (1 if outgoing else smooth((tail - cutoff) / 0.106))
                / HZ
            )
            shift = old_shift + (b.shift - old_shift) * transition
            if lead:
                shift = previous.shift + (b.shift - previous.shift) * smooth(
                    (t + lead) / (0.079 + lead)
                )
            if tail < advance:
                shift = b.shift + (following.shift - b.shift) * smooth(
                    (advance - tail) / (0.079 + advance)
                )
            if abs(self.x) > 0.272:
                raise ValueError("insufficient bow travel")
            target_dist = old_dist + (s.distance - old_dist) * transition
            if steer is not None:
                target_dist = steer(k, target_dist)
                if not 0.025 <= target_dist <= 0.085:
                    raise ValueError("Bridge target out of range")
            self.drive(
                [
                    target_dist,
                    self.bow_height(
                        angle, down, pre + correction, t - self.landing_delay
                    ),
                    angle,
                    self.x,
                    shift,
                ]
            )
            osc = (
                b.depth
                * sin(2 * pi * b.rate * t)
                * smooth((t - vib_in) / 0.15)
                * smooth((tail - vib_out) / 0.13)
            )
            if monitor is not None:
                osc += stop_bias
            lane, stop, bend, pad, seat, norm = self.step_hand(
                row, limits, wrench, k, t, tail, b, osc, side, incoming, outgoing
            )
            dist, height, tilt, displacement = self.bow_state()
            v = self.bow_speed()
            normal = sum(norm)
            gap = height - tangent(tilt)
            if self.q_offset:
                row[34] = tilt
            if gap < -0.00006:
                raise RuntimeError("bow crossed wire")
            self.friction = 0.0
            for i, base in enumerate(self.tensions):
                length, tension, grip, leak = LENGTH, base, 1.0, 0.0
                if i == lane:
                    length = hypot(LENGTH - stop, bend)
                    tension += 4300 * (length + hypot(stop, bend) - LENGTH) / LENGTH
                    clamp = min(pad, seat)
                    grip = clamp / (clamp + 0.006)
                    leak = (1 - grip) / (1 + pad * 0.65)
                    row[10:12] = stop, pad
                    row[14:17] = seat, grip, tension
                speed = sqrt(tension / DENSITIES[i])
                a = 2 * RATE / speed
                self.friction += junction(
                    self.left[i],
                    self.right[i],
                    k * NS,
                    loads[i],
                    NS,
                    a * dist,
                    a * (length - dist),
                    2 * DENSITIES[i] * speed,
                    self.rosin,
                    self.normals[i],
                    norm[i],
                    self.velocity,
                    v,
                    grip,
                    leak,
                    a * (LENGTH - dist),
                )
            if monitor is not None and (k + 1) % block == 0:
                # Finish only the elapsed slice. Preserve all filter tails and
                # use that exact emitted channel for the final recording too.
                end = k + 1
                load = loads[:, (end - block) * NS : end * NS].sum(axis=0)
                chunk = self.body.emit(load)
                microphone[(end - block) * SR // HZ : end * SR // HZ] = chunk
                if sense_grip is not None:
                    sense_grip(self.drift_peak)
                monitor.observe(chunk)
            if (incoming or 0.14 + self.landing_delay < t) and (
                outgoing or t < b.duration - 0.15
            ):
                correction = min(0.16, max(-0.16, correction + 0.036 * (pre - normal)))
            self.normals = norm
            self.velocity = v
            row[:10] = (
                dist,
                height,
                tilt,
                gap,
                normal,
                v,
                dist,
                self.friction,
                displacement - 0.33,
                LENGTH - dist,
            )
        if (
            not np.isfinite(trace).all()
            or (self.loaded() and not outgoing)
            or np.any(np.diff(trace[:, 18:22], axis=1) < 2 * PAD)
        ):
            raise RuntimeError("invalid trajectory or loaded transition")
        self.check_path(limits)
        # Each call writes the bridge signal from index zero. Rebase the
        # rings without discarding their phase or their decaying tails.
        self.correction = correction
        self.left = np.roll(self.left, -n * NS, axis=1)
        self.right = np.roll(self.right, -n * NS, axis=1)
        if monitor is not None:
            return microphone, trace
        return self.body.emit(loads.sum(axis=0)), trace

    columns = 34 + len(EXTRA)

    def approach_delay(self, transition_time):
        return 0.0

    def bow_height(self, angle, down, load, t):
        return tangent(angle) + 0.004 * (1 - down) - down * load / 1600

    def initial_hand(self):
        return self.d.qpos[6::8].tolist()

    def loaded(self):
        return self.d.ncon

    def step_hand(
        self, row, limits, wrench, k, t, tail, b, osc, side, incoming, outgoing
    ):
        m, d = self.m, self.d
        q = d.qpos
        bend = 0.0
        # Joint order per rail: longitudinal, lateral, push, skin, G/D/A/E bend.
        for j, home in enumerate(HOMES):
            p = 5 + 8 * j
            ctrl = 5 + 3 * j
            active = j + 1 == b.finger
            rail = b.stop - home + osc if active else 0.0
            d.ctrl[ctrl + 1] = side[j] + (b.lateral - side[j]) * smooth(t / 0.05)
            travel = pressure = 0.0
            force = b.force
            if active:
                travel = smooth((t - 0.043) / 0.045) * smooth((tail - 0.006) / 0.033)
                pressure = smooth((t - 0.078) / 0.044) * smooth((tail - 0.03) / 0.029)
            if incoming and t < 0.154 and j + 1 in (b.finger, incoming.finger):
                travel, pressure = handoff(incoming, b, j + 1, t)
                if j + 1 == incoming.finger:
                    if active:
                        rail += (incoming.stop - b.stop) * (
                            1 - smooth((t + 0.027 + b.transfer) / 0.044)
                        )
                    else:
                        rail = (incoming.stop - home) * (
                            1 - smooth((t - 0.100) / 0.054)
                        )
                        force = incoming.force
            if outgoing and tail < 0.174 and j + 1 in (b.finger, outgoing.finger):
                travel, pressure = handoff(b, outgoing, j + 1, -tail)
                if j + 1 == outgoing.finger:
                    if active:
                        rail += (outgoing.stop - b.stop) * smooth(
                            (0.027 - tail + outgoing.transfer) / 0.044
                        )
                    else:
                        rail = (outgoing.stop - home) * smooth((0.174 - tail) / 0.056)
                        force = outgoing.force
            d.ctrl[ctrl] = rail
            reach = (LIFT + b.lateral**2 / 0.086) * travel
            d.ctrl[ctrl + 2] = pressure * force + (1 - pressure) * 1800 * (
                reach - q[p + 2]
            )
            stop = q[4] + home + q[p]
            for i, bend in enumerate(q[p + 4 : p + 8].tolist()):
                d.qfrc_applied[p + 4 + i] -= (
                    self.tensions[i]
                    * bend
                    * (1 / hypot(stop, bend) + 1 / hypot(LENGTH - stop, bend))
                )
        for tick in range(SUBSTEPS):
            mj.mj_step(m, d)
            limits[SUBSTEPS * k + tick] = q
            contacts = d.contact
            for pair, dist in zip(
                contacts.geom.tolist(), contacts.dist.tolist(), strict=True
            ):
                kind, _, _ = self.pairs[tuple(sorted(pair))]
                col = 41 if kind == "bow" else 17
                row[col] = max(row[col], -dist)
                if -dist > 0.00006:
                    raise RuntimeError(f"overlap {kind} {-dist} at {d.time}")
        norm = [0.0] * 4
        pad = seat = stop = 0.0
        lane = -1
        bridge_digit = -1
        seats = [0.0] * 4
        for c, pair in enumerate(contacts.geom.tolist()):
            kind, j, i = self.pairs[tuple(sorted(pair))]
            mj.mj_contactForce(m, d, c, wrench)
            f = max(0.0, wrench[0])
            if kind == "bow":
                norm[i] += f
            elif kind == "board":
                seats[j] += f
            elif f:
                if lane != -1:
                    if i != lane or not (
                        incoming and t < 0.1 or outgoing and tail < 0.1
                    ):
                        raise RuntimeError("multiple finger stops")
                    if j <= bridge_digit:
                        continue
                bridge_digit = j
                lane = i
                stop = contacts.pos[c, 1]
                bend = q[9 + 8 * j + i]
                pad = f
                row[12:14] = q[8 + 8 * j], bend
        if bridge_digit >= 0:
            seat = seats[bridge_digit]
        row[18:22] = q[5::8] + HOMES + q[4]
        row[22:26] = q[7::8]
        row[26:30] = q[8::8]
        row[30:34] = q[9 + max(lane, 0) :: 8]
        row[34:41] = q[2], q[4], *norm, q[6]
        row[42] = lane
        return lane, stop, bend, pad, seat, norm
