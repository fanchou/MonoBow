"""Track a disturbed pitch centre without cancelling the intended vibrato."""

from math import log, pi, sin

from .hand import RANGES
from .physics import smooth
from .resonance import ToneMonitor


class VibratoMonitor(ToneMonitor):
    """Subtract commanded modulation at the centre of the last audible frame.
    Account for the already applied finger motion before asking for another
    correction. Neither the perturbation schedule nor a world ID is available.
    """

    def start(self, action):
        super().start(action)
        self.commands = []
        self.tracking = False

    def control(self, k, load, speed):
        result = super().control(k, load, speed)
        self.commands.append(result[2])
        return result

    def center_pitch(self, cents, rho):
        b = self.b
        if not (b.finger and b.rate and b.depth):
            return super().center_pitch(cents, rho)
        if cents is None or abs(cents) > 45 or rho < 0.90 or self.end < 200:
            return
        # 40 ms microphone frame plus approximately 2 ms actuator lag.
        t = (self.end - 22) * 0.001
        envelope = smooth((t - b.vibrato_in) / 0.15) * smooth(
            (b.duration - t - b.vibrato_out) / 0.13
        )
        vib = b.depth * sin(2 * pi * b.rate * t) * envelope
        scale = 1200 / log(2) * self.hz * self.slope
        residual = cents - vib * scale
        if not self.tracking and abs(residual) < 4:
            return
        # A window contains part of the previous correction. Ignoring it
        # can trigger an opposite correction just as the string settles.
        heard = self.commands[self.end - 22]
        desired = heard - residual / scale
        lo, hi = RANGES[b.finger - 1]
        goal = max(
            lo + b.depth - b.stop,
            -0.003,
            self.bias - 0.00155,
            min(hi - b.depth - b.stop, 0.003, self.bias + 0.00155, desired),
        )
        if abs(goal - self.bias) * scale < 1.65:
            return
        self.tracking = True
        self.previous, self.bias = self.bias, goal
        self.shift_ms = self.end
        self.events.append(
            dict(kind="pitch", ms=self.end, cents=residual, mm=1000 * goal, phase=True)
        )
