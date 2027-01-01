"""Score-only player. The optimiser sees motor limits, its commands and sound.

No tuning table, string lengths, contact trace, reference performance or
note-to-finger chart. A route is (roll, transverse slide, digit, rail, palm).
"""

from dataclasses import dataclass, replace
from math import exp, log2

import numpy as np

from .hand import HOMES, RANGES
from .physics import Stroke
from .violin import PhraseGesture

PROBE = Stroke(0.136, 0.18, 0.057, 0.095, 1.0)


def clip(x, low, high):
    return float(min(high, max(low, x)))


@dataclass(frozen=True)
class Station:
    angle: float
    lateral: float
    hz: float
    slope: float

    def reach(self, hz):
        # A local affine model of measured period versus displacement.
        return (1 / self.hz - 1 / hz) / self.slope


class UnresolvedStops(ValueError):
    """The microphone sweep could not identify all four strings."""


def calibrate(hear, *, retry_stop=None):
    """Probe empty strings, then identify which transverse key stops each.
    hear accepts motor commands, returning a microphone frequency only.
    """
    groups = []
    for angle in np.linspace(-0.42, 0.42, 8):
        hz = hear(PhraseGesture(PROBE, 0.5, angle=float(angle)))
        if not hz:
            continue
        if not groups or abs(log2(hz / groups[-1][-1][1])) > 0.035:
            groups.append([])
        groups[-1].append((angle, hz))
    stations = []
    for group in groups:
        angle, hz = (float(x) for x in np.mean(group, axis=0))
        for pad in np.linspace(-0.015, 0.015, 4):
            g = PhraseGesture(PROBE, 0.5, HOMES[0], 1, 1, 2.6, angle, float(pad))
            hit = hear(g)
            # A strong second harmonic can mask the stopped fundamental.
            # Require a new observation at a different load, never halve it.
            if retry_stop and hit and 2.08 < hit / hz < 2.50:
                hit = retry_stop(g)
            if not hit or not 1.04 < hit / hz < 1.25:
                continue
            slope = (1 / hz - 1 / hit) / g.stop
            far = hear(replace(g, finger=4, stop=HOMES[-1]))
            if far:
                check = (1 / hz - 1 / far) / HOMES[-1]
                if abs(check / slope - 1) < 0.08:
                    slope = check
            stations.append(Station(angle, float(pad), hz, slope))
            break
    if len(stations) != 4 or len({s.lateral for s in stations}) != 4:
        raise UnresolvedStops(
            "Could not resolve four distinct stops from the microphone"
        )
    return stations


@dataclass(frozen=True)
class Route:
    station: Station
    finger: int
    stop: float
    shift: float


def routes(stations, hz):
    """Intersect every finger's workspace with every measured pitch curve."""
    for s in stations:
        goal = s.reach(hz)
        if abs(1200 * log2(hz / s.hz)) < 12:
            yield Route(s, 0, 0.0, 0.0)
        for j, (home, (lo, hi)) in enumerate(zip(HOMES, RANGES, strict=True), 1):
            # Residual travel for tuning and oscillation on either side.
            low = max(0.0, goal - hi + 0.0025)
            high = min(0.055, goal - lo - 0.0025)
            if low <= high:
                shift = clip(goal - home, low, high)
                yield Route(s, j, goal - shift, shift)


def length(g):
    """Integral of two disjoint smoothstep ramps in the bow slide."""
    return g.duration - g.onset - g.cutoff - 0.053 - g.stroke.attack / 2


def reward(a, expression=1.0):
    """A preference for coherent, audible modulation over many cycles.
    There is no duration switch or required technique in the policy.
    """
    beats_heard = a["hits"] * 0.02 * a["rate"]
    regular = a["fit"] * exp(
        -(((a["depth"] - 9.5) / 4.0) ** 2) - ((a["rate"] - 5.35) / 1.1) ** 2
    )
    colour = expression * regular * 5.8 * max(0.0, beats_heard - 2) ** 1.2
    rhythm = 0.12 * abs(a["attack_ms"]) + 0.085 * abs(a["release_ms"])
    pitch = 1200 if a["p95"] is None else a["p95"]
    return a["score"] - rhythm - 0.44 * pitch + colour - 120 * (1 - a["stable"])


def playable(g, x, travel=0.269):
    return abs(x + g.direction * g.stroke.speed * length(g)) < travel


def place(g, x, travel=0.269):
    # The same direction is allowed on successive notes. Reject only
    # commands which cannot fit on the remaining bow hair.
    if playable(g, x, travel):
        return g
    flip = replace(g, direction=-g.direction)
    if playable(flip, x, travel):
        return flip
    speed = (abs(x) + (travel - 0.002)) / length(g)
    return replace(
        g, direction=1 if x <= 0 else -1, stroke=replace(g.stroke, speed=speed)
    )


def timing(g, a):
    # Compare microphone edges with the note's beat. Advance a late
    # attack, start braking earlier on a late release.
    return replace(
        g,
        onset=clip(g.onset - a["attack_ms"] * 0.00078, 0.066, 0.144),
        cutoff=clip(g.cutoff + a["release_ms"] * 0.00072, 0.03, 0.10),
    )


class Player:
    def __init__(
        self,
        stations,
        seed=17,
        expression=1.0,
        *,
        travel=0.269,
        coupled_drives=False,
        soft_landing=False,
    ):
        self.coupled_drives = coupled_drives
        self.soft_landing = soft_landing
        self.travel = travel
        self.stations = stations
        self.rng = np.random.default_rng(seed)
        self.expression = expression
        self.x = 0.0
        self.last = None
        self.cache = {}
        self.visits = {}
        self.routes = {}
        self.articulation = {}
        self.modulation = []

    def movement(self, b):
        p = self.last
        if p is None:
            return 0.0
        return (
            abs(b.angle - p.angle) * 3
            + abs(b.shift - p.shift) * 28
            + 0.22 * (b.finger != p.finger)
        )

    def value(self, b, a):
        return reward(a, self.expression) - self.movement(b)

    def order(self, hz):
        def cost(r):
            key = (hz, r.station.angle, r.finger)
            history = self.routes.get(key)
            movement = self.movement(
                replace(
                    PhraseGesture(PROBE, 1),
                    angle=r.station.angle,
                    shift=r.shift,
                    finger=r.finger,
                )
            )
            return (
                movement
                + 25 * r.shift
                + (0.16 if r.finger else 0.0)
                - (history - 85) * 0.17
                if history is not None
                else movement + r.shift * 25
            )

        rs = sorted(routes(self.stations, hz), key=cost)
        # Compare both another string and another digit when available.
        if rs:
            for diff in (
                lambda r: r.station != rs[0].station,
                lambda r: r.station == rs[0].station and r.finger != rs[0].finger,
            ):
                other = next((r for r in rs[1:] if diff(r)), None)
                if other:
                    rs.remove(other)
                    rs.insert(1, other)
        return rs

    def propose(self, hz, duration, r):
        angle = r.station.angle
        # Reuse previously successful sounds, with a fresh travel check.
        examples = [
            b
            for (pitch, _), b in self.cache.items()
            if b.angle == angle and pitch == hz
        ]
        s = examples[-1].stroke if examples else PROBE
        start, stop = self.articulation.get((angle, bool(r.finger)), (0.126, 0.088))
        return place(
            PhraseGesture(
                s,
                duration,
                r.stop,
                1 if self.x <= 0 else -1,
                r.finger,
                2.6 if r.finger else 0.0,
                angle,
                r.station.lateral,
                r.shift,
                onset=start,
                cutoff=stop,
            ),
            self.x,
            self.travel,
        )

    def tune(self, g, a):
        cents = a["cents"]
        if not g.finger or cents is None or abs(cents) > 140 or abs(cents) < 2.2:
            return g
        # A transferred stroke may have been calibrated at a different
        # roll angle. The same transverse stop still identifies its string.
        station = next((s for s in self.stations if s.angle == g.angle), None)
        if station is None:
            station = next(
                (s for s in self.stations if abs(s.lateral - g.lateral) < 1e-7), None
            )
        if station is None:
            return g
        change = (1 / a["pitch"] - 2 ** (cents / 1200) / a["pitch"]) / station.slope
        lo, hi = RANGES[g.finger - 1]
        if g.shift:
            return replace(g, shift=clip(g.shift + change, 0.0, 0.055))
        return replace(g, stop=clip(g.stop + change, lo + 0.002, hi - 0.002))

    def adjust(self, g, a, hz, step):
        new = timing(self.tune(g, a), a)
        if (a["timing"] is False and a["stable"] >= 0.95) or abs(
            g.stop + g.shift - new.stop - new.shift
        ) > 0.0005:
            return place(new, self.x, self.travel)
        s = g.stroke
        if step % 3 == 0:
            dist = self.rng.uniform(0.027, 0.083)
            load = self.rng.uniform(0.09, 0.24)
            speed = self.rng.uniform(0.144, 0.226)
        else:
            distance, pressure, speed = self.rng.normal(
                [s.distance, s.load, s.speed], [0.009, 0.034, 0.021]
            )
            # Estimate register relative to the heard open strings.
            middle = np.median([r.hz for r in self.stations])
            dist = distance + (0.007 if hz < middle else -0.008)
            load = pressure + (0.035 if a["level"] < -29 else 0.0)
        s = replace(
            s,
            distance=clip(dist, 0.026, 0.084),
            load=clip(load, 0.078, 0.26),
            speed=clip(speed, 0.135, 0.231),
        )
        return place(replace(new, stroke=s), self.x, self.travel)

    def vibrate(self, g):
        base = self.rng.choice(self.modulation) if self.modulation else None
        width = base.depth if base else self.rng.uniform(0.00075, 0.00195)
        rate = base.rate if base else self.rng.uniform(3.4, 6.7)
        return replace(
            g,
            depth=clip(width, 0.0004, 0.00198),
            rate=clip(rate + self.rng.normal(0, 0.19), 2.0, 7.0),
            vibrato_in=float(self.rng.uniform(0.055, 0.265)),
            vibrato_out=float(self.rng.uniform(0.05, 0.145)),
        )

    def refine(self, g, a):
        base = timing(self.tune(g, a), a)
        if a["fit"] < 0.4 or a["depth"] < 0.3:
            return self.vibrate(base)
        return replace(
            base,
            depth=clip(g.depth * 9.5 / a["depth"], 0.0003, 0.00199),
            rate=clip(g.rate + 5.35 - a["rate"], 2.0, 7.0),
        )

    def choose(self, hz, duration, play, limit=32, *, admissible=None):
        """Audition competing gestures at the same musical boundary.

        play returns a report of the audio, never a MuJoCo state. The
        environment commits the checkpoint of the winner by trial index.
        A mechanical interlock may veto a nomination by index. It gives
        the search no force, geometry, pitch or string information.
        """
        key = (hz, duration)
        prior = self.cache.get(key)
        count = self.visits.get(key, 0)
        trials = []

        def attempt(b, label):
            b = place(b, self.x, self.travel)
            if len(trials) >= limit or any(x[0] == b for x in trials):
                return None
            a = play(b, label)
            item = (b, a, self.value(b, a), len(trials))
            trials.append(item)
            return item

        def best(pool):
            return max(pool, key=lambda x: (x[1]["passed"], x[2]))

        def improve(g, label, budget):
            entry = attempt(g, label)
            if not entry:
                return None
            local = [entry]
            for k in range(budget):
                parent, a, _, _ = best(local)
                if a["passed"]:
                    break
                entry = attempt(self.adjust(parent, a, hz, k + 1), "听音校准落点与运弓")
                if entry:
                    local.append(entry)
            return best(local)

        choices = self.order(hz)
        if not choices:
            raise ValueError("No reachable position for this pitch")
        if prior:
            improve(prior, "重用听过的动作", 3)
        # A cold start compares competing routes before settling on a stroke.
        # Re-open the search on a poor transfer or after a few repetitions.
        if not prior or not best(trials)[1]["passed"] or count == 3:
            for r in choices[: 3 if not prior else 2]:
                improve(
                    self.propose(hz, duration, r),
                    "试听另一种指法" if trials else "从测得的音域试奏",
                    3,
                )
        broadened = False
        while len(trials) < limit and not best(trials)[1]["passed"]:
            if self.coupled_drives and not broadened and len(trials) >= limit // 2:
                # When a cached route stops transferring, reserve time for
                # alternatives on a string not yet tried at this boundary.
                broadened = True
                tried = {b.angle for b, *_ in trials}
                for r in choices:
                    if r.station.angle not in tried:
                        improve(self.propose(hz, duration, r), "改试其他弦位", 3)
                        tried.add(r.station.angle)
                        if best(trials)[1]["passed"]:
                            break
                if best(trials)[1]["passed"]:
                    break
                # Search a neighbourhood of the most stable attack before
                # drawing another independent pressure/speed combination.
                b, a, *_ = max(trials, key=lambda item: item[1]["stable"])
                if a["stable"] > 0.5:
                    for gain in (0.94, 1.04, 0.87, 1.12):
                        stroke = replace(
                            b.stroke, load=clip(b.stroke.load * gain, 0.078, 0.26)
                        )
                        attempt(replace(b, stroke=stroke), "微调起弓压力")
                        if best(trials)[1]["passed"]:
                            break
                if best(trials)[1]["passed"]:
                    break
            before = len(trials)
            b, a, _, _ = best(trials)
            improve(self.adjust(b, a, hz, 3), "探索新的弓压与距桥", 1)
            if len(trials) == before and self.soft_landing:
                # A timing correction can saturate at either edge. Explore
                # new attacks near the most stable audible stroke instead
                # of returning the same candidate until the budget expires.
                anchor, heard, *_ = max(trials, key=lambda x: (x[1]["stable"], x[2]))
                # A strong preceding tail can mask the attack entirely.
                # Vary speed and bridge distance to gain audible contrast,
                # including when moving the onset later did not help.
                masked = heard["attack_ms"] <= -100
                for spread in (0.012, 0.025, 0.044):
                    stroke = replace(
                        anchor.stroke,
                        load=clip(
                            self.rng.normal(anchor.stroke.load, 0.036), 0.078, 0.26
                        ),
                        speed=clip(
                            self.rng.normal(
                                anchor.stroke.speed + (0.048 if masked else 0), 0.02
                            ),
                            0.135,
                            0.231,
                        ),
                        distance=clip(
                            self.rng.normal(anchor.stroke.distance, spread),
                            0.026,
                            0.084,
                        ),
                        attack=clip(
                            self.rng.normal(anchor.stroke.attack, spread), 0.044, 0.144
                        ),
                    )
                    probe = replace(
                        anchor,
                        stroke=stroke,
                        onset=float(self.rng.uniform(0.085, 0.142)),
                    )
                    if attempt(
                        probe,
                        "调整弓速，分离前音余响" if masked else "重试起弓时机与压力",
                    ):
                        break
            if len(trials) == before:
                break
        if not prior or count == 3:
            winner = best(trials)[0]
            edge = timing(winner, best(trials)[1])
            attack = clip(
                winner.stroke.attack + self.rng.normal(0, 0.023), 0.044, 0.144
            )
            attempt(
                replace(edge, stroke=replace(edge.stroke, attack=attack)),
                "按起收音偏差调整节奏",
            )
            flip = replace(edge, direction=-edge.direction)
            if playable(flip, self.x, self.travel):
                attempt(flip, "比较反向弓")
            # Give straight and modulated sound a chance at every duration.
            stopped = [x for x in trials if x[0].finger]
            if stopped:
                g = best(stopped)[0]
                if g.depth:
                    attempt(replace(g, depth=0.0, rate=0.0), "试听直音")
                else:
                    first = attempt(self.vibrate(g), "试探揉弦速度与起点")
                    if first:
                        b, a = first[:2]
                        improve(self.refine(b, a), "按实测周期与幅度调整揉弦", 3)
        if self.coupled_drives and self.expression > 0:
            # The drives share the same load. Simultaneously changing attack,
            # stop and modulation can spoil a good stroke. Reuse a successful
            # stroke and perturb only the oscillator, including on transfers.
            stopped = [x for x in trials if x[0].finger and x[1]["passed"]]
            if stopped:
                g, a, _, _ = best(stopped)
                cycles = a["hits"] * 0.02 * 5.35
                if cycles > 2 and (
                    not g.depth
                    or abs(a["depth"] - 9.5) > 1.0
                    or abs(a["rate"] - 5.35) > 0.4
                ):
                    source = (
                        g if g.depth else next((b for b, *_ in trials if b.depth), None)
                    )
                    if source is None and self.modulation:
                        source = self.modulation[-1]
                    if source:
                        for factor in (1.0, 0.85, 1.15):
                            width = source.depth
                            if g.depth and a["depth"] > 0.3 and a["fit"] > 0.4:
                                width *= 9.5 / a["depth"]
                            probe = replace(
                                g,
                                depth=clip(width * factor, 0.0003, 0.00199),
                                rate=5.35,
                                vibrato_in=source.vibrato_in,
                                vibrato_out=source.vibrato_out,
                            )
                            result = attempt(probe, "保留运弓，单独校准揉弦")
                            if result:
                                _, heard, *_ = result
                                if heard["passed"] and abs(heard["depth"] - 9.5) < 1:
                                    break
        # Spend spare trials on brief dropouts, even if a take is legal.
        for _ in range(4):
            g, a, _, _ = best(trials)
            if len(trials) >= limit or a["stable"] == 1:
                break
            attempt(self.adjust(g, a, hz, 1), "减少不稳定的音窗")
        g, a, _, idx = best(trials)
        if not a["passed"]:
            return None
        if admissible is not None and not admissible(idx):
            # Move the acceleration ramp relative to contact, keeping
            # signed travel fixed so the following note stays reachable.
            for delta in (-0.005, 0.005, -0.010, 0.010, -0.015, 0.015, -0.020, 0.020):
                onset = g.onset + delta
                if not 0.055 <= onset <= 0.15:
                    continue
                speed = g.stroke.speed * length(g) / (length(g) - delta)
                if not 0.08 <= speed <= 0.27:
                    continue
                probe = replace(g, onset=onset, stroke=replace(g.stroke, speed=speed))
                entry = attempt(probe, "错开触弦与加速")
                if entry and entry[1]["passed"] and admissible(entry[3]):
                    g, a, _, idx = entry
                    break
            else:
                safe = [x for x in trials if x[1]["passed"] and admissible(x[3])]
                if not safe:
                    return None
                g, a, _, idx = best(safe)
        for b, r, v, _ in trials:
            if r["passed"]:
                route = (hz, b.angle, b.finger)
                self.routes[route] = max(self.routes.get(route, -1e6), v)
        if g.depth:
            self.modulation.append(g)
        self.visits[key] = count + 1
        self.cache[key] = g
        self.last = g
        self.x += g.direction * g.stroke.speed * length(g)
        revised = timing(g, a)
        self.articulation[g.angle, bool(g.finger)] = revised.onset, revised.cutoff
        return idx
