"""Causal feedback for a single stroke. No access to simulator or future samples."""

from math import ceil, log2, pi, sin

import numpy as np

from .hand import RANGES
from .listener import features
from .melody import pcm
from .physics import smooth
from .string import SR


class Monitor:
    """20 ms control period. A command starts *after* its microphone window."""

    def __init__(self, hz, slope, *, enabled=True, recatch=False, balanced=False):
        self.hz = hz
        self.slope = slope
        self.enabled = enabled
        self.recatch = recatch
        self.balanced = balanced
        if balanced and recatch:
            raise ValueError("Cannot brake during travel-preserving control")

    def start(self, action):
        self.b = action
        self.end = 0
        self.old = None
        self.bias = self.previous = 0.0
        self.flare = None
        self.volume = 1.0
        self.events = []
        self.samples = []
        self.weak = 0

    def observe(self, chunk):
        if chunk.shape != (SR // 50,) or not np.isfinite(chunk).all():
            raise ValueError("Expected 20 ms of microphone samples")
        self.end += 20
        old, self.old = self.old, pcm(chunk).astype(float) / 32767
        if old is None or self.end < 180 or self.end > self.b.duration * 1000 - 120:
            return
        window = np.concatenate((old, self.old))[None, :]
        f, db, rho, fund = (float(x[0]) for x in features(window, SR, self.hz))
        cents = 1200 * log2(f / self.hz) if f else None
        self.samples.append((self.end, cents, db, rho, fund))
        if not self.enabled:
            return
        b = self.b
        self.center_pitch(cents, rho)
        # Low fundamental power at an otherwise audible pitch indicates
        # extra slipping within each cycle. Briefly unload and re-catch.
        self.weak = self.weak + 1 if fund < 0.36 and db > -40 else 0
        if self.recatch and self.weak >= 2 and self.end == 200 and self.flare is None:
            self.flare = self.end
            self.weak = 0
            self.events.append(dict(kind="slip", ms=self.end, fundamental=fund))
        if self.end >= 300 and self.volume == 1 and (db < -30 or db > -19):
            self.volume = 1.09 if db < -30 else 0.92
            self.volume_ms = self.end
            if self.balanced:
                # An antisymmetric pulse on the full-speed plateau has
                # zero integral, even on the discrete millisecond clock.
                self.volume_ms = max(self.end, ceil(1000 * (b.onset + b.stroke.attack)))
                self.span = int(1000 * (b.duration - b.cutoff - 0.106)) - self.volume_ms
                room = min(0.27 / b.stroke.speed - 1, 1 - 0.08 / b.stroke.speed)
                if self.span < 100 or room <= 0:
                    self.volume = 1
                    return
                self.volume = 1 + max(-room, min(room, self.volume - 1))
            self.events.append(dict(kind="level", ms=self.end, db=db, gain=self.volume))

    def center_pitch(self, cents, rho):
        b = self.b
        # Estimate the centre over a whole modulation cycle so the control
        # does not flatten deliberate vibrato.
        if b.finger and cents is not None and rho > 0.88 and abs(cents) < 45:
            span = round(50 / b.rate) if b.rate and b.depth else 1
            recent = self.samples[-span:]
            if len(recent) == span and all(
                x[1] is not None and abs(x[1]) < 45 and x[3] > 0.88 for x in recent
            ):
                error = sum(x[1] for x in recent) / span
                last = next(
                    (x["ms"] for x in reversed(self.events) if x["kind"] == "pitch"), 0
                )
                if (
                    self.end >= 220
                    and abs(error) > (2.8 if b.depth else 6)
                    and self.end - last >= max(80, span * 20)
                ):
                    change = (2 ** (-error / 1200) - 1) / (self.hz * self.slope)
                    lo, hi = RANGES[b.finger - 1]
                    goal = min(
                        0.003,
                        hi - b.stop - b.depth,
                        max(-0.003, lo - b.stop + b.depth, self.bias + 0.85 * change),
                    )
                    if abs(goal - self.bias) > 1e-6:
                        self.previous, self.bias = self.bias, goal
                        self.shift_ms = self.end
                        self.events.append(
                            dict(kind="pitch", ms=self.end, cents=error, mm=1000 * goal)
                        )

    def control(self, k, load, speed):
        tail = self.b.duration * 1000 - k
        if self.flare is not None:
            u = k - self.flare
            # A pressure-only pulse leaves a doubled slip cycle intact.
            # Brake and release together, then recover the lost travel.
            brake = smooth(u / 22) * smooth((58 - u) / 18)
            load *= 1 - 0.90 * brake
            dilate = 2 if self.b.duration == 0.5 else 6
            recovery = (u - 58) / dilate
            speed *= (
                1
                - brake
                + smooth(recovery / 22) * smooth((58 - recovery) / 18) / dilate
            )
            speed = min(0.27, speed)
        if self.volume != 1 and self.balanced:
            u = (k - self.volume_ms) / self.span
            if 0 < u < 1:
                speed *= 1 + (self.volume - 1) * sin(2 * pi * u) ** 3
        elif self.volume != 1:
            # Restore nominal speed before the release envelope.
            speed *= 1 + (self.volume - 1) * smooth((k - self.volume_ms) / 45) * smooth(
                (tail - 95) / 50
            )
            speed = max(0.08, min(0.27, speed))
        bias = 0.0
        if self.bias or self.previous:
            bias = self.previous + (self.bias - self.previous) * smooth(
                (k - self.shift_ms) / 20
            )
            bias *= smooth((tail - 35) / 42)
        return load, speed, bias
