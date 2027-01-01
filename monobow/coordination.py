"""Multi-stroke pressure changes. Inputs are completed observations and score."""

from dataclasses import replace
from math import exp, isfinite

from .listener import GATES
from .phrase import HORIZON, Phrase, context, distances, safe, shape, signals, state

# Relative pressure, absolute target (N), early pressure multiplier.
# Lighter bite, firmer contact, level sustain, progressive attack.
RECIPES = (
    (0.42, 0.060, 1.14),
    (0.50, 0.216, 1.03),
    (0.10, 0.130, 0.80),
    (0.80, 0.155, 0.60),
)
MEMORY = 4
FORMAT = "monobow.coordination/1"


def reserve(history):
    return (
        bool(history)
        and all(map(safe, history))
        and history[-1][4] < 1.85
        and history[-1][5] >= 0.14
    )


def adjust(bow, nominal, code, history):
    """Blend an attack with its sustain, backing off near grip and force limits."""
    if not code or not reserve(history):
        return bow
    if type(code) is not int or not 1 <= code <= len(RECIPES):
        raise ValueError("Invalid coordination action")
    weight, target, accent = RECIPES[code - 1]
    load = nominal.stroke.load
    prev = history[-min(3, len(history)) :]
    drift = max(x[4] for x in prev)
    pad = min(x[5] for x in prev)
    peak = max(x[6] for x in prev)
    confidence = min(
        1.0, max(0, (1.90 - drift) / 0.32), pad / 0.32, (1.0 - peak) / 0.23
    )
    # A repeated weak sustain makes a stronger case for a fresh attack.
    weakness = sum(max(0, 0.5 - x[2]) + 0.4 * (1 - x[1]) for x in prev) / len(prev)
    mix = confidence * min(1.0, 0.88 + weakness)
    aim = weight * load + (1 - weight) * target
    pressure = min(0.235, max(0.05, bow.stroke.load + mix * (aim - bow.stroke.load)))
    attack = bow.stroke.accent + mix * (accent - bow.stroke.accent)
    return replace(bow, stroke=replace(bow.stroke, load=pressure, accent=attack))


SPAN = 5


def recent(history):
    # Same sound and touch channels as the original model, one more stroke.
    return [state([s])[0] for s in history[-MEMORY:]]


def matches(score, prev, examples, sound=True, touch=True):
    for e in examples:
        n = len(e["score"])
        if shape(score[:n]) != shape(e["score"]) or len(e["state"]) != len(prev):
            continue
        route, ear, hand = distances(prev, score[:n], e)
        if route <= 12:
            yield (route, ear * sound + hand * touch, e)


def choose_schedule(neighbors, width, minimum, penalty, *, immediate=False):
    """Require support across worlds and compare each suffix with the same parent."""
    items = [(exp(-0.5 * (r + d / width)), e) for r, d, e in neighbors]
    mass = sum(w for w, _ in items)
    if len(items) < 5 or mass < 0.10 or mass**2 < 3.0 * sum(w * w for w, _ in items):
        return 0, {}
    span = len(items[0][1]["score"])
    best, choice, scores = minimum, 0, {}
    for k in range(len(RECIPES)):
        curves = [(w / mass, e["effects"][k]) for w, e in items]
        if any(c is None for _, c in curves):
            continue
        # Reject training arms with isolated wins or net losses on the entry.
        use = 1 if immediate else span
        if sum(any(x[0] > 0 for x in c[:use]) for _, c in curves) < 2:
            continue
        delta = [sum(w * c[j][0] for w, c in curves) for j in range(use)]
        loss = sum(w * sum(x[0] < 0 for x in c[:use]) for w, c in curves)
        clear = sum(
            w * (all(x[1] for x in c[:use]) - all(x[1] - x[0] for x in c[:use]))
            for w, c in curves
        )
        stable = sum(w * sum(x[2] for x in c[:use]) for w, c in curves)
        merit = sum(delta) + 0.32 * clear - penalty * loss + 0.10 * stable
        scores[str(k + 1)] = dict(
            delta=[round(x, 5) for x in delta],
            lost=round(loss, 5),
            intact=round(clear, 5),
            gain=round(merit, 5),
        )
        if (
            merit > best
            and delta[0] >= -0.015
            and clear >= -0.01
            and stable >= -0.05
            and min(delta) >= -0.085
            and sum(delta) > 0
        ):
            best, choice = merit, k + 1
    return choice, scores


class Coordinator:
    """Prefer supported joint actions. Remeasure force and sound before each attack."""

    def __init__(self, phrase, model):
        if (
            model["format"] != FORMAT
            or model["gate"] != GATES
            or tuple(map(tuple, model["recipes"])) != RECIPES
            or model["memory"] != MEMORY
        ):
            raise ValueError("Wrong coordination policy")
        self.base = Phrase(phrase)
        self.replicated = bool(model.get("replicated"))
        self.params = model["params"]
        if not (
            0.25 <= self.params["width"] <= 32
            and 0 <= self.params["minimum"] <= 1
            and 0 <= self.params["penalty"] <= 2
        ):
            raise ValueError("Invalid coordination parameters")
        self.examples = {}
        for e in model["examples"]:
            offsets = e["offsets"]
            if (
                not offsets
                or offsets[0] != 0
                or offsets != sorted(set(offsets))
                or len(e["score"]) != offsets[-1] + 3
                or len(e["score"]) > SPAN
                or not 1 <= len(e["state"]) <= MEMORY
                or len(e["effects"]) != len(RECIPES)
            ):
                raise ValueError("Invalid pressure schedule")
            self.examples.setdefault(shape(e["score"][:3]), []).append(e)
        self.history = []
        self.pending = {}

    def choose(self, notes, plan, *, sound=True, touch=True, immediate=False):
        b, base = self.base.choose(notes[:HORIZON], plan[:HORIZON])
        log = dict(base=base, code=0, reason="unsupported")
        if not reserve(self.history):
            log.update(reason="grip")
            return b, log
        if 0 in self.pending:
            code = self.pending[0]
            log.update(reason="continue", code=code)
        elif self.pending:
            return b, dict(log, reason="interval")
        else:
            score = context(notes, plan)
            prev = recent(self.history)
            options = self.examples.get(shape(score[:3]), [])
            neighbors = list(matches(score, prev, options, sound, touch))
            if not neighbors:
                return b, log
            if any(e["offsets"] != neighbors[0][2]["offsets"] for _, _, e in neighbors):
                raise ValueError("Ambiguous pressure schedules")
            code, scores = choose_schedule(
                neighbors, **self.params, immediate=immediate
            )
            offsets = neighbors[0][2]["offsets"]
            log.update(
                reason="compare",
                code=code,
                scores=scores,
                offsets=offsets,
                support=len(neighbors),
            )
        result = adjust(b, plan[0], code, self.history)
        if result != b:
            log.update(
                original=b.stroke.load,
                load=result.stroke.load,
                accent=result.stroke.accent,
            )
        return result, log

    def observe(self, row):
        reading = signals(row)
        if not all(x is None or isfinite(x) for x in reading):
            raise ValueError("Non-finite observation")
        self.base.observe(row)
        self.history = (self.history + [reading])[-MEMORY:]
        d = row["phrase"]
        if not reserve(self.history) or d["reason"] == "grip":
            self.pending.clear()
            return
        if d["reason"] == "compare" and d["code"]:
            self.pending = {n: d["code"] for n in d["offsets"]}
        self.pending = {j - 1: code for j, code in self.pending.items() if j > 0}


class GuardedCoordinator(Coordinator):
    """Risk limits derived after the first two trials. No scene or score indices."""

    def choose(self, notes, plan, **kwargs):
        b, log = super().choose(notes, plan, **kwargs)
        if not reserve(self.history):
            return b, log
        nominal = plan[0]
        if log["reason"] == "compare" and log["code"]:
            result = log["scores"][str(log["code"])]
            if (
                len(self.history) < 2
                or result["lost"] > 0.25
                or (not self.replicated and min(result["delta"][1:], default=0) < -0.03)
            ):
                # Keep the existing phrase controller. No schedule is carried.
                b, _ = self.base.choose(notes[:HORIZON], plan[:HORIZON])
                log = {
                    k: v
                    for k, v in log.items()
                    if k not in ("original", "load", "accent")
                }
                log.update(vetoed=log["code"], code=0)
        if (
            not log["code"]
            and log["base"]["action"] == -1
            and nominal.finger
            and nominal.stroke.load >= 0.15
            and self.history[-1][2] < 0.60
            and len(self.history) >= 2
            and self.history[-1][2] < self.history[-2][2]
        ):
            log.update(
                restore=True,
                original=b.stroke.load,
                load=nominal.stroke.load,
                accent=nominal.stroke.accent,
            )
            b = nominal
        # A transient brace fades after 160 ms. Reserve sustained finger support
        # across the reversal when the prior pad reserve was already low.
        if (
            getattr(b, "brace", 0) > 0
            and b.duration >= 1.5
            and b.depth
            and b.direction < 0
            and self.history[-1][5] < 0.52
            and b.squeeze >= 5.5
        ):
            b = replace(b, squeeze=max(5.95, b.squeeze), balance=min(-0.05, b.balance))
            log.update(support_N=b.squeeze, balance=b.balance)
        return b, log
