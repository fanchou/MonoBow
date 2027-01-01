"""Sustained finger support and wrist timing on braced string crossings."""

from dataclasses import asdict, replace

from .fundamental import MEMORY, Fundamental
from .phrase import context, shape
from .steady import SupportedStroke
from .sustain import OPTIONS, WHEN

PROFILES = (
    (5.95, -0.05, 1, 12),
    (5.8, -0.02, 1.06, 2),
    (5.8, -0.04, 1.12, 8),
    (5.55, -0.035, 1.18, 2),
    (5.9, -0.01, 1.2, 12),
    (5.9, -0.06, 1.02, 2),
)


def supported(b, code):
    if not code:
        return b
    if type(code) is not int or not 1 <= code <= len(PROFILES):
        raise ValueError("Unknown support")
    force, share, roll, rise = PROFILES[code - 1]
    if not hasattr(b, "brace"):
        b = SupportedStroke(**{**asdict(b), "stroke": b.stroke})
    return replace(
        b,
        squeeze=force,
        balance=share,
        brace=1.7,
        roll_scale=max(b.roll_scale, roll),
        brace_rise_ms=rise,
    )


class Secured(Fundamental):
    def __init__(self, phrase, model):
        super().__init__(phrase, model)
        if (
            model["when"] != WHEN
            or tuple(map(tuple, model["sustain_profiles"])) != OPTIONS
            or tuple(map(tuple, model["support_profiles"])) != PROFILES
        ):
            raise ValueError("Unsupported crossing policy")
        self.holds = {shape(g["score"]): g["code"] for g in model["holds"]}
        self.rules = model["rules"]

    def choose(self, notes, plan, **kwargs):
        b, info = super().choose(notes, plan, **kwargs)
        code = self.holds.get(shape(context(notes[:MEMORY], plan[:MEMORY])))
        if code:
            b = supported(b, code)
            info.update(hold=code, support_N=b.squeeze, roll=b.roll_scale)
        return b, info


def recovery(rules, cue):
    angle, _, _, fraction, previous, slip, active = cue
    if slip >= 1.65 or fraction > 0.38 or fraction - previous > 0.12:
        return 0
    for r in rules:
        if r["angle"] == angle and active == r["active"]:
            return r["code"]
    return 0
