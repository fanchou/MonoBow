"""Shape the attack while preserving the commanded millimetres of each bow."""

from dataclasses import replace
from functools import lru_cache

from .physics import smooth

# onset ms, acceleration ms, initial accent, settled N (0 keeps nominal)
ACTIONS = (
    (0, 0, 1, 0),
    (146, 48, 1, 0),
    (141, 66, 1, 0.12),
    (150, 38, 1, 0.16),
    (150, 40, 1.35, 0.1),
    (149, 80, 0.7, 0.16),
    (150, 36, 0.6, 0.21),
    (140, 50, 1, 0.08),
    (132, 45, 0.6, 0.18),
    (125, 64, 1.4, 0.13),
    (111, 89, 1.25, 0.17),
    (101, 100, 1, 0.10),
    (78, 66, 1, 0.16),
    (95, 85, 0.65, 0.20),
    (135, 52, 0.7, 0.09),
    (150, 36, 1, 0.07),
)


@lru_cache(maxsize=1024)
def integral(onset, attack):
    # Missing distance relative to a full-speed attack, on the actual 1 ms clock.
    return sum(1 - smooth((k / 1000 - onset) / attack) for k in range(321))


def land(b, code, *, pilot=False):
    if not code:
        return b
    on, ramp, accent, pressure = ACTIONS[code]
    s = b.stroke
    onset, attack = on / 1000, ramp / 1000
    span = (
        1000 * (b.duration - b.cutoff) - 52.5
        if pilot
        else 1000 * b.duration + 1 - integral(b.cutoff, 0.106)
    )
    v = (
        s.speed
        * (span - integral(b.onset, s.attack))
        / (span - integral(onset, attack))
    )
    if not 0.08 <= v <= 0.27:
        return b
    return replace(
        b,
        onset=onset,
        stroke=replace(
            s, load=pressure or s.load, accent=accent, speed=v, attack=attack
        ),
    )


# Alternative contacts in metres and newtons. Keep the original timing.
CONTACTS = (None,) + tuple(
    (mm / 1000, f) for mm in (32, 42, 54, 64, 76) for f in (0.072, 0.130, 0.198)
)


def contact(b, code):
    if not code or b.angle == 0.36:
        return b
    distance, pressure = CONTACTS[code]
    return replace(
        b, stroke=replace(b.stroke, distance=distance, load=pressure, accent=1.0)
    )
