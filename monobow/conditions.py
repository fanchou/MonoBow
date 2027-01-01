"""Seeded worlds. Only depth, played audio and proprioception reach the policy."""

from dataclasses import dataclass, replace
from math import sqrt

import numpy as np

from .acquire import random_rack
from .depth import MissingAxis, locate_oriented
from .orient import OrientedBow
from .physics import smooth
from .pickup import RackRecontact
from .seek import Miss
from .violin import TENSIONS


@dataclass(frozen=True)
class World:
    seed: int
    mass_scale: float
    balance: float
    rosin: float
    hair_stiffness: float
    tension_scales: tuple
    noise_m: float
    disturbance_s: float
    disturbance_cents: float

    @classmethod
    def nominal(cls, seed):
        """Only layout varies. Preserve the old physics for the memory control."""
        return cls(seed, 1.0, 0.0, 0.77, 1.0, (1.0,) * 4, 0.0, 0.0, 0.0)

    @classmethod
    def draw(cls, seed):
        if not 0 <= seed < 2**32:
            raise ValueError("Expected unsigned 32-bit scene seed")
        rng = np.random.default_rng([seed, 1])
        return cls(
            seed,
            rng.uniform(0.97, 1.03),
            rng.uniform(-0.05, 0.05),
            rng.uniform(0.745, 0.795),
            rng.uniform(0.95, 1.05),
            tuple(rng.uniform(0.994, 1.006, 4)),
            rng.uniform(0.00001, 0.00004),
            rng.uniform(3, 93),
            float(rng.choice([-18, 18])),
        )


class TestBow(OrientedBow):
    """Randomize contact compliance as a proxy for hair tension."""

    def __init__(self, world, skill):
        self.world = world
        self.base_tensions = tuple(
            t * x for t, x in zip(TENSIONS, world.tension_scales, strict=True)
        )
        self.tensions = self.base_tensions
        self.rosin = world.rosin
        offset, yaw = random_rack(world.seed)
        super().__init__(offset, skill, rack_yaw=yaw)

    def assembly(self, xml):
        super().assembly(xml)
        w = self.world
        # Shift mass between shaft and frog before compiling inertia.
        for name, delta in (
            ("shaft", 0.008 * w.balance),
            ("frog", -0.008 * w.balance),
            ("hair", 0),
            ("pommel", 0),
        ):
            part = xml.find(f".//geom[@name='{name}']")
            part.set("mass", str((float(part.get("mass")) + delta) * w.mass_scale))
        for pair in xml.findall("./contact/pair[@geom1='hair']"):
            pair.set("solref", f"{0.0015 / sqrt(w.hair_stiffness)} 1")

    def detect(self, sensor):
        rng = np.random.default_rng([self.world.seed, 2])
        bound = self.world.noise_m

        rays_read = 0

        def noisy(rays):
            nonlocal rays_read
            z = sensor(rays)
            rays_read += z.size
            return z + rng.uniform(-bound, bound, z.shape)

        tolerance = max(1e-6, 2.01 * bound)
        try:
            return locate_oriented(noisy, tolerance=tolerance)
        except MissingAxis:
            second = locate_oriented(
                noisy, tolerance=tolerance, tiles=(0.51, 0.55, 0.59, 0.63)
            )
            return replace(second, views=second.views + 2, rays=rays_read)

    def drive(self, reference):
        # A finite pulse on the instrument, on the continuous clock. Both
        # wire mechanics and acoustic propagation see the changed tension.
        u = self.d.time - self.world.disturbance_s
        if 0 < u < 0.46:
            pulse = smooth(u / 0.08) * smooth((0.46 - u) / 0.08)
            scale = 2 ** (self.world.disturbance_cents * pulse / 600)
            self.tensions = tuple(x * scale for x in self.base_tensions)
        else:
            self.tensions = self.base_tensions
        super().drive(reference)


def acquire(world, skill, *, factory=TestBow):
    failures = []
    for delta in (0, 0.4, -0.4):
        load = round(skill.squeeze + delta, 1) if delta else skill.squeeze
        if not 3.6 <= load <= 6:
            continue
        try:
            return factory(world, replace(skill, squeeze=load)), failures
        except Miss as error:
            if not isinstance(error.__cause__, RackRecontact):
                raise
            failures.append(str(error))
    raise Miss("Repeated rack contact")
