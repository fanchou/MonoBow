"""Transfer individual strokes, never an ordered score or simulation state."""

import argparse
import json
from dataclasses import asdict, replace
from functools import partial
from pathlib import Path

from .dexterous import UnreachableTarget
from .dual import export
from .explore import Player, calibrate, length, place, timing
from .freebow import FreeBow
from .grip import GripGesture, GripViolin
from .listener import listen
from .melody import pcm
from .ode import recorder, vibrato_passed
from .physics import Stroke
from .pickup import PickupBow
from .recoil import attach
from .solo import listen_trial, train
from .steady import SteadyBow, SupportedStroke, recover
from .train import write


def gesture(d):
    kind = SupportedStroke if "brace" in d else GripGesture
    return kind(**{**d, "stroke": Stroke(**d["stroke"])})


def skills(lesson):
    if not lesson["passed"]:
        raise ValueError("Only a certified recital can supply skills")
    actions = {}
    covered = set()
    for r in lesson["rows"]:
        if not r["run"]:
            continue
        if not r["audio"]["passed"] or r.get("grip_ok") is False:
            raise ValueError("Failed recital note")
        covered.add(r["index"])
        n = lesson["notes"][r["index"]]
        b = gesture(r["bow"])
        if n["duration"] != b.duration:
            raise ValueError("Mismatched skill duration")
        key = n["hz"], b
        actions[key] = max(actions.get(key, -1), r["audio"]["score"])
    if not covered or covered != set(range(len(lesson["notes"]))):
        raise ValueError("Incomplete recital")
    return [
        dict(hz=f, score=rating, bow=asdict(b))
        for (f, b), rating in sorted(
            actions.items(), key=lambda item: (item[0][0], -item[1], repr(item[0][1]))
        )
    ]


def feedback(samples, n):
    a, ear = listen_trial(samples, n)
    if n.beats == 2:
        a["vibrato"] = vibrato_passed(a["rate"], a["depth"], a["fit"])
        a["passed"] = a["passed"] and a["vibrato"]
    return a, ear


class Apprentice(Player):
    """Try the current lesson cache first, then transferred examples and
    ear-calibrated routes. Only audio and a binary mechanical veto are
    exposed to the search. Every proposed gesture starts on the same fork.
    """

    def __init__(self, stations, seed, expression, library):
        super().__init__(
            stations,
            seed,
            expression,
            travel=GripViolin.travel_limit,
            coupled_drives=True,
            soft_landing=True,
        )
        self.memory = {}
        for example in library:
            b = gesture(example["bow"])
            self.memory.setdefault((example["hz"], b.duration), []).append(b)

    require_pads = False
    arm_shift = False

    def select(self, n, attempt, limit):
        key = n.hz, n.duration
        heard = []
        seen = set()

        def probe(b, label):
            b = place(b, self.x, self.travel)
            if b in seen or len(seen) >= limit:
                return False
            seen.add(b)
            # No sound or punishment for a rejected IK proposal. The fork
            # is discarded. Never catch an actual collision or limit error.
            try:
                a, ok = attempt(b, label)
            except UnreachableTarget:
                return False
            heard.append((b, a, ok, len(heard)))
            if self.require_pads and not ok and not getattr(b, "brace", 0):
                for retry in recover(b, self.last):
                    if probe(retry, "调整换弦握力和落弓位置"):
                        return True
            return ok and a["passed"] and a["stable"] == 1

        def merit(x):
            b, a, ok, _ = x
            return (ok and a["passed"], ok, a["stable"], self.value(b, a))

        prior = self.memory.get(key, [])
        starts = ([self.cache[key]] if key in self.cache else []) + prior[:3]
        choices = self.order(n.hz)
        if not choices:
            raise ValueError("No playable route")
        for route in choices[:3]:
            g = self.propose(*key, route)
            b = gesture(asdict(g))
            if n.beats == 2:
                if not b.finger:
                    continue
                b = self.vibrate(b)
            starts.append(b)
        for j, b in enumerate(starts):
            if probe(
                b,
                "复用本轮动作"
                if j == 0 and key in self.cache
                else "迁移已验证的握弓动作"
                if b in prior
                else "按耳测音域试奏",
            ):
                break
            alternate = replace(
                b,
                squeeze=5.55 if b.squeeze < 5 else 4.35,
                balance=-0.035 if b.balance >= 0 else 0.035,
            )
            if probe(alternate, "比较握力与指间分配"):
                break
            # A wider crossing can make the old grip unusable. When the
            # alternate restores contact but the sound is still unstable,
            # keep that grip and vary the normal bow force independently.
            if (
                self.arm_shift
                and self.last
                and abs(b.angle - self.last.angle) > 0.36
                and heard
                and heard[-1][2]
                and heard[-1][1]["stable"] < 0.95
            ):
                parent, audio, _, _ = heard[-1]
                gain = (1.4, 0.8, 1.7) if audio["level"] < -26 else (0.8, 1.4, 1.7)
                if any(
                    probe(
                        replace(
                            parent,
                            stroke=replace(
                                parent.stroke,
                                load=min(0.26, max(0.078, parent.stroke.load * factor)),
                            ),
                        ),
                        "保持换弦握力，按听音调整弓压",
                    )
                    for factor in gain
                ):
                    break
            if len(seen) >= limit:
                break
            if not heard:
                continue
            parent, a, ok, _ = max(heard, key=merit)
            if not ok:
                continue
            if not a["timing"] and a["stable"] >= 0.95:
                if probe(timing(parent, a), "按耳测偏差调整节奏"):
                    break
            if n.beats == 2 and a["tone_passed"] and not a["passed"]:
                if probe(self.refine(parent, a), "按实测周期调整揉弦"):
                    break
        if not heard:
            return None
        for k in range(limit):
            if len(seen) >= limit:
                break
            b, a, ok, _ = max(heard, key=merit)
            if ok and a["passed"] and a["stable"] == 1:
                break
            if n.beats == 2 and a["tone_passed"] and not a["passed"] and k % 3 != 2:
                g = self.refine(b, a)
                if g in seen:
                    g = self.vibrate(b)
                label = "根据听到的揉弦重新试奏"
            else:
                g = self.adjust(b, a, n.hz, k + 1)
                label = "按声音调整弓压和弓速"
            if g in seen or k % 4 == 3 or not ok:
                g = replace(
                    g,
                    squeeze=float(self.rng.uniform(4.2, 5.8)),
                    balance=float(self.rng.uniform(-0.05, 0.05)),
                    onset=float(self.rng.uniform(0.078, 0.14)),
                    stroke=replace(
                        g.stroke,
                        load=float(self.rng.uniform(0.08, 0.21)),
                        distance=float(self.rng.uniform(0.027, 0.082)),
                    ),
                )
                label = "联合探索握力和触弦位置"
            probe(g, label)
        b, a, ok, index = max(heard, key=merit)
        if not ok or not a["passed"]:
            return None
        self.cache[key] = self.last = b
        self.x += b.direction * b.stroke.speed * length(b)
        if b.depth:
            self.modulation.append(b)
        return index


def practice(notes, seed, limit, expression, *, factory, library):
    rig = factory()
    probes = []

    def hear(b):
        w, _ = rig.fork().play(b)
        a, _ = listen(pcm(w).astype(float) / 32767, eighth=True)
        probes.append(dict(bow=asdict(b), pitch=a["pitch"]))
        return a["pitch"]

    stations = calibrate(hear)
    player = Apprentice(stations, seed, expression, library)
    player.travel = factory.travel_limit
    player.require_pads = getattr(factory, "require_pads", False)
    player.arm_shift = getattr(factory, "arm_shift", False)
    rows, media, record = recorder(notes, seed, feedback)
    plan = []
    for i, note in enumerate(notes):
        states = []
        base = len(rows)

        def attempt(g, label, rig=rig, i=i, states=states):
            candidate = rig.fork()
            wave, tr = candidate.play(g)
            a = record(i, g, 0, label, wave, tr)
            ok = (
                candidate.valid_grip() and candidate.stroke_peak <= candidate.peak_limit
            )
            rows[-1].update(
                selected=False,
                review_peak_N=candidate.stroke_peak,
                grip_ok=candidate.valid_grip(),
                opposition_N=float(candidate.min_opposition),
                drift_mm=float(candidate.max_drift * 1000),
            )
            if player.require_pads:
                rows[-1].update(
                    unloaded_steps=candidate.unloaded,
                    min_pad_N=float(min(candidate.lowest)),
                    peak_slip_mm=candidate.drift_peak * 1000,
                )
            states.append((candidate, g))
            return a, ok

        index = player.select(note, attempt, limit)
        if index is None:
            print("No admissible gesture for note", i + 1, flush=True)
            break
        rows[base + index]["selected"] = True
        rig, g = states[index]
        plan.append(g)
        print(
            f"Note {i + 1}: selected {index + 1}/{len(states)}, opposing force ≥ {rig.min_opposition:.3f} N, bow peak {rig.stroke_peak:.3f} N",
            flush=True,
        )
    return (
        plan,
        rows,
        media,
        record,
        dict(
            probes=probes,
            stations=[asdict(s) for s in stations],
            transfer_size=len(library),
        ),
    )


def study(out, sheet, library, seed=17, limit=32, *, factory=GripViolin):
    # Old plants have no transient grip command. Transfer the basic stroke
    # without advertising a grip adjustment the receiving hand cannot execute.
    if not getattr(factory, "require_pads", False):
        library = [
            {**entry, "bow": {k: v for k, v in entry["bow"].items() if k != "brace"}}
            if "brace" in entry["bow"]
            else entry
            for entry in library
        ]
    result, media = train(
        out,
        seed,
        limit,
        sheet,
        factory=factory,
        learner=partial(practice, library=library),
    )
    attach(result)
    write(out / "lesson.json", result)
    if result["passed"]:
        write(out / "skills.json", skills(result))
    return result, media


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument(
        "--score",
        type=Path,
        help="Unannotated D-major exercise at 60 bpm (default: Ode)",
    )
    cli.add_argument(
        "--memory",
        type=Path,
        help="Certified lesson.json or skills.json. Omit for cold start.",
    )
    cli.add_argument("--seed", type=int, default=17)
    cli.add_argument("--limit", type=int, default=32)
    cli.set_defaults(factory=GripViolin)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument(
        "--free",
        dest="factory",
        action="store_const",
        const=FreeBow,
        help="Play a free rigid bow with no guide or drive on it",
    )
    mode.add_argument(
        "--steady",
        dest="factory",
        action="store_const",
        const=SteadyBow,
        help="Use a free bow and require all five pads to stay loaded at 4 kHz",
    )
    mode.add_argument(
        "--pickup",
        dest="factory",
        action="store_const",
        const=PickupBow,
        help="Take the bow from a rack and shift using the left arm alone",
    )
    args = cli.parse_args()
    library = []
    if args.memory:
        prior = json.loads(args.memory.read_text(encoding="utf8"))
        library = skills(prior) if isinstance(prior, dict) else prior
    sheet = json.loads(args.score.read_text(encoding="utf8")) if args.score else None

    result, media = study(
        args.out,
        sheet,
        library,
        args.seed,
        args.limit,
        factory=args.factory,
    )
    if not result["passed"]:
        raise SystemExit("Uncertified take. Review lesson.json.")
    export(args.out, result, media)
    print(result["grip_safety"])


if __name__ == "__main__":
    main()
