"""Use the scanned fixture to reserve elbow space during the score."""

from dataclasses import replace
from math import cos, sin

import numpy as np

from .arms import BOUNDS, BOW, ELBOW_TRIM, FOREARM_RADIUS, FROG, WRIST_TRIM
from .explore import length
from .orient import PIVOT, supports, turn, wrist_ik
from .seek import Miss
from .string import LENGTH
from .violin import tangent

RESERVE = 0.004
RAMP = 0.65


def wrist(distance, height, roll, travel):
    x, y, z = FROG
    x += travel
    c, s = cos(roll), sin(roll)
    return np.array([x * c + z * s, LENGTH - distance + y, height + z * c - x * s])


def pose(pt, roll, swivel):
    q = list(wrist_ik(pt, 0.0, swivel))
    q[-1] += roll
    if not BOUNDS[-1][0] < q[-1] < BOUNDS[-1][1]:
        raise Miss("Insufficient wrist roll")
    return q


def blend(t):
    u = min(1.0, max(0.0, t / RAMP))
    return u**3 * (10 + u * (6 * u - 15))


def sweep(plan, *, previous=None, x=0.0):
    """Nominal score samples, including the roll between consecutive strings."""
    # A mid-phrase check starts at the actual previous command. At least
    # two notes have elapsed so the planned shoulder swivel is fully engaged.
    t = RAMP if previous is not None else 0.0
    old_angle = previous.angle if previous is not None else 0.0
    old_dist = previous.stroke.distance if previous is not None else 0.055
    for b in plan:
        a = b.angle
        dist = b.stroke.distance
        end = x + b.direction * b.stroke.speed * length(b)
        for u in np.linspace(0, 1, 6, endpoint=False):
            roll = old_angle + u * (a - old_angle)
            yield (
                wrist(old_dist + u * (dist - old_dist), tangent(roll) + 0.004, roll, x),
                roll,
                t + u * b.onset,
            )
        for u in np.linspace(0, 1, 13):
            yield (
                wrist(dist, tangent(a), a, x + u * (end - x)),
                a,
                t + b.onset + u * (b.duration - b.onset),
            )
        t += b.duration
        x, old_angle, old_dist = end, a, dist


def assess(target, yaw, plan, trials, *, previous=None, x=0.0):
    """No privileged fixture coordinates. Reconstruct the rack in the sensed frame."""
    samples = list(sweep(plan, previous=previous, x=x))
    points = np.stack([pt for pt, _, _ in samples])
    low, high = np.array(BOUNDS).T
    along = np.linspace(ELBOW_TRIM, BOW.v - WRIST_TRIM, 112) / BOW.v
    # Bound the distance of a missed point between two sampled centres.
    reserve = RESERVE + 0.5 * (along[1] - along[0]) * BOW.v
    attempts = []
    for swivel in trials:
        try:
            q = np.array([pose(pt, a, swivel * blend(t)) for pt, a, t in samples])
        except Miss:
            continue
        margin = float(np.minimum(q - low, high - q).min())
        if margin < 0.10:
            continue
        az, el = q[:, :2].T
        unit = np.column_stack(
            (np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el))
        )
        elbow = BOW.base + BOW.u * (unit @ BOW.frame.T)
        axis = elbow[:, None, :] + along[None, :, None] * (points - elbow)[:, None, :]
        local = (axis - (target + FROG)) @ turn(yaw) + PIVOT + [0, FROG[1], FROG[2]]
        gaps = {}
        worst = {}
        for name, (_, pos, size) in supports().items():
            if (
                np.min(np.abs(local[:, :, 0] - pos[0]))
                > size[0] + FOREARM_RADIUS + 0.08
            ):
                continue
            outside = np.maximum(np.abs(local - pos) - size, 0)
            distances = np.linalg.norm(outside, axis=2).min(axis=1) - FOREARM_RADIUS
            worst[name] = int(np.argmin(distances))
            gaps[name] = float(distances.min())
        gap = min(gaps.values(), default=0.08)
        attempts.append(
            dict(
                swivel=swivel,
                closest=min(gaps, key=gaps.get) if gaps else None,
                sample_roll=samples[worst[min(gaps, key=gaps.get)]][1]
                if gaps
                else None,
                gap_m=gap,
                margin_rad=margin,
            )
        )
        if gap >= reserve:
            return attempts, True
    return attempts, False


def clearance(target, yaw, plan, limit=0.24):
    if not 0 <= limit <= 0.24:
        raise ValueError("Outside shoulder swivel budget")
    trials = [0.0, -0.08, 0.08, -0.12, 0.12, -0.16, 0.16, -0.20, 0.20, -0.24, 0.24]
    if 0 < limit < 0.08:
        trials.extend([-limit, limit])
    attempts, ok = assess(
        target,
        yaw,
        plan,
        [x for x in trials if abs(x) <= limit],
    )
    if ok:
        return plan, attempts
    if not attempts:
        raise Miss("No feasible elbow pose")
    # If elbow rotation alone cannot clear the stand, constrain just the
    # threatening string's contact line. Preserve pressure, travel and fingering.
    first = attempts[0]
    # At lift-off the nearest point can belong to the previous
    # string even though it is the first sample of the next transition.
    angle = min(plan, key=lambda b: abs(b.angle - first["sample_roll"])).angle
    best = sorted(attempts, key=lambda a: -a["gap_m"])[:3]
    for distance in (0.046, 0.052, 0.058, 0.064, 0.070, 0.076, 0.082):
        adjusted = [
            replace(b, stroke=replace(b.stroke, distance=distance))
            if b.angle == angle and b.stroke.distance < distance
            else b
            for b in plan
        ]
        if adjusted == plan:
            continue
        more, ok = assess(
            target, yaw, adjusted, sorted([v["swivel"] for v in best], key=abs)
        )
        attempts.extend(dict(v, angle=angle, floor_m=distance) for v in more)
        if ok:
            return adjusted, attempts
    raise Miss("No feasible forearm posture for the score")
