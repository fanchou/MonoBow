"""Transfer an attack across like gestures without altering note travel."""

from dataclasses import replace
from math import exp, isfinite

from .landing import contact, land
from .listener import GATES
from .phrase import Phrase, context, distances, safe, shape, signals, state


def technique(b, code):
    """Four families: two contacts and two acceleration profiles."""
    if not code:
        return b
    s = b.stroke
    if b.angle == 0.36:
        return replace(b, stroke=replace(s, load=0.136)) if not b.finger else b
    alt = code in (2, 4)
    if b.angle == -0.36:
        if b.finger != 4:
            return b
        if s.speed > 0.17:
            load, dist, attack = (0.078, 0.038, 3) if not alt else (0.096, 0.057, 9)
        else:
            load, dist, attack = (0.162, 0.056, 3) if not alt else (0.196, 0.056, 4)
    elif b.angle == 0.12:
        if s.distance < 0.04:
            load, dist, attack = (0.136, 0.030, 2) if not alt else (0.122, 0.026, 3)
        else:
            load, dist, attack = (0.072, 0.051, 4) if not alt else (0.098, 0.044, 1)
    elif b.finger == 0:
        load, dist, attack = (0.136, 0.057, 9) if not alt else (0.185, 0.057, 10)
    elif b.finger == 1:
        load, dist, attack = (
            (0.078, 0.06353338574681185, 9) if not alt else (0.094, 0.064, 3)
        )
    elif b.finger == 2:
        if b.duration < 1:
            return replace(b, stroke=replace(s, load=0.110))
        load, dist, attack = (0.098, 0.061, 2) if not alt else (0.136, 0.061, 9)
    elif s.distance < 0.045:
        load, dist, attack = (0.059, 0.034, 4) if not alt else (0.136, 0.042, 2)
    elif b.duration >= 1.5:
        load, dist, attack = (0.109, 0.05, 2) if not alt else (0.085, 0.05, 5)
    else:
        load, dist, attack = (0.05, 0.057, 4) if not alt else (0.095, 0.056, 8)
    if code <= 2:
        return replace(b, stroke=replace(s, load=load, distance=dist))
    if code <= 4:
        return land(b, attack)
    raise ValueError("Invalid approach")


def approach(b, code):
    if type(code) is not int or not 0 <= code <= 8:
        raise ValueError("Invalid approach")
    if code <= 4:
        return technique(b, code)
    # Negative ids indicate changes in contact point, positive ids new attacks.
    s = b.stroke
    if b.angle == -0.36:
        options = (-7, -5, -8, -4) if s.speed > 0.17 else (7, 14, 15, -7)
    elif b.angle == -0.12:
        if b.finger == 0:
            options = (2, 3, 5, -9)
        elif b.finger == 1:
            options = (-8, 4, 2, 5) if b.duration >= 1 else (-7, -8, 7, 4)
        elif b.finger == 2:
            options = (5, 4, -7, 1) if b.duration < 1 else (-10, -11, 1, 7)
        elif b.duration >= 1.5:
            options = (-9, -6, -10, 5)
        elif s.distance <= 0.052:
            options = (7, 15, -4, -1)
        else:
            options = (7, 11, 14, 15)
    elif b.angle == 0.12:
        options = (7, 15, -1, -2) if s.distance < 0.04 else (5, 7, 15, -3)
    else:
        options = (3, 4, 2, 5)
    k = options[code - 5]
    result = land(b, k) if k > 0 else contact(b, -k)
    if (
        b.duration >= 1.5
        and b.depth
        and b.direction < 0
        and getattr(b, "brace", 0) > 0
        and b.squeeze >= 5.5
    ):
        result = replace(
            result, squeeze=max(5.95, b.squeeze), balance=min(-0.05, b.balance)
        )
    return result


FORMAT = "monobow.fundamental/1"
MEMORY = 3


def choose_risk(prev, options, *, sound=True, touch=True):
    """Compare measured windows, reweighting by the last three sound/touch pairs."""
    values = {}
    for group in options:
        rows = group["samples"]
        mass = losses = weak = tail = clusters = 0.0
        strength = 0.0
        for saved, curve in rows:
            _, ear, hand = distances(prev, [], dict(score=[], state=saved))
            w = 0.32 + 0.68 * exp(-0.16 * (ear * sound + hand * touch))
            mass += w
            ok, f, stable, subsequent = curve
            losses += w * (1 - ok)
            weak += w * (f < 0.38)
            strength += w * (min(0.75, f) + stable)
            tail += w * subsequent
            clusters += w * (1 - ok) * bool(subsequent)
        code = group["code"]
        n = len(rows)
        risk = (
            losses + 0.35 * weak + 0.14 * tail + 0.16 * clusters - 0.09 * strength
        ) / mass
        risk += 0.13 / n + 0.20 * group["pooled"]
        values[code] = round(risk, 7)
    return min(values, key=values.get), {str(k): v for k, v in values.items()}


class Fundamental:
    """Use score context to restrict alternatives, then rank by real observations."""

    def __init__(self, phrase, model):
        if (
            model["format"] != FORMAT
            or model["gate"] != GATES
            or model["memory"] != MEMORY
        ):
            raise ValueError("Incompatible attack library")
        self.base = Phrase(phrase)
        self.library = {}
        for item in model["library"]:
            k = shape(item["score"])
            if k in self.library or not item["options"] or not 1 <= len(k) <= MEMORY:
                raise ValueError("Invalid gesture context")
            for o in item["options"]:
                if (
                    type(o["code"]) is not int
                    or not 1 <= o["code"] <= 8
                    or len(o["samples"]) < 3
                ):
                    raise ValueError("Invalid attack option")
            self.library[k] = item
        self.history = []

    def choose(self, notes, plan, *, sound=True, touch=True):
        b, base = self.base.choose(
            notes[:MEMORY], plan[:MEMORY], sound=sound, touch=touch
        )
        log = dict(code=0, base=base, reason="retain")
        recent = self.history
        if not recent or not all(safe(r) for r in recent) or recent[-1][4] >= 1.88:
            return b, dict(log, reason="grip")
        item = self.library.get(shape(context(notes[:MEMORY], plan[:MEMORY])))
        if not item:
            return b, log
        code, risks = choose_risk(
            state(recent), item["options"], sound=sound, touch=touch
        )
        result = approach(b, code)
        if result == b:
            return b, log
        log.update(
            reason="approach",
            code=code,
            risks=risks,
            original=b.stroke.load,
            load=result.stroke.load,
            distance_mm=result.stroke.distance * 1000,
            start_ms=result.onset * 1000,
            attack_ms=result.stroke.attack * 1000,
            support=next(
                len(g["samples"]) for g in item["options"] if g["code"] == code
            ),
        )
        return result, log

    def observe(self, row):
        feedback = signals(row)
        if any(v is not None and not isfinite(v) for v in feedback):
            raise ValueError("Invalid sensor sample")
        self.base.observe(row)
        self.history = (self.history + [feedback])[-MEMORY:]
