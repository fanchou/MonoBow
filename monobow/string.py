"""Transverse velocity waves. No oscillator, score, audio clip or pitch correction."""

import numpy as np
from numba import njit
from scipy.signal import butter, lfilter, resample_poly, sosfilt

RATE = 96000
SR = 24000
LENGTH = 0.330
DENSITY = 0.00066  # kg/m
TENSION = 55.659  # newtons; set by the instrument, independent of the listener


@njit(cache=True)
def reflected(ring, i, delay, loss):
    # Fractional round trip, symmetric 3-tap loss at each rigid termination.
    n = int(delay)
    k = (i - n) & (len(ring) - 1)
    a = delay - n
    x, y = ring[k], ring[(k - 1) & (len(ring) - 1)]
    v0 = 0.64 * x + 0.18 * (ring[(k + 1) & (len(ring) - 1)] + y)
    v1 = 0.64 * y + 0.18 * (x + ring[(k - 2) & (len(ring) - 1)])
    return -loss * ((1 - a) * v0 + a * v1)


@njit(cache=True)
def junction(
    left,
    right,
    pos,
    signal,
    dt,
    delay_l,
    delay_r,
    z2,
    mu,
    n0,
    n1,
    v0,
    v1,
    grip=1.0,
    leak=0.0,
    nut=0.0,
):
    """Advance one control interval, then return tangential force in newtons."""
    reaction = 0.0
    for j in range(dt):
        t = (j + 1) / dt
        normal = n0 + (n1 - n0) * t
        bow = v0 + (v1 - v0) * t
        i = pos + j
        a = reflected(left, i, delay_l, 0.991)
        b = reflected(right, i, delay_r, 0.996)
        if grip != 1.0:
            b = grip * b + leak * reflected(right, i, nut, 0.996)
        # Incoming velocity a+b at an unforced junction. Sticking needs
        # F = 2*impedance*(bow - a - b); if traction fails, use falling friction.
        dv = bow - a - b
        limit = mu * normal
        force = z2 * dv
        if abs(force) > limit:
            excess = abs(dv) - limit / z2
            force = np.copysign(limit * (0.24 + 0.22 / (1 + excess / 0.06)), dv)
        u = a + b + force / z2
        left[i & (len(left) - 1)] = u - a
        right[i & (len(right) - 1)] = u - b
        signal[i] = -a * z2  # signed bridge load, delayed by half a short round trip
        reaction += force
    return reaction / dt


MODES = [
    (286, 5, 0.31),
    (468, 4, 0.44),
    (575, 6, 0.26),
    (1130, 5, 0.36),
    (1670, 4, 0.23),
    (2540, 3, 0.29),
    (3270, 4, 0.22),
]


def radiate(load):
    """Simple fixed linear body/pickup response to bridge force, at a common gain."""
    # Uncalibrated modes. The response never receives the desired note.
    y = 0.23 * load
    for f, q, weight in MODES:
        w = 2 * np.pi * f / RATE
        a = np.sin(w) / (2 * q)
        y += weight * lfilter([a, 0, -a], [1 + a, -2 * np.cos(w), 1 - a], load)
    sos = butter(2, (90, 6500), btype="band", fs=RATE, output="sos")
    return resample_poly(sosfilt(sos, y), 1, RATE // SR) * 0.86
