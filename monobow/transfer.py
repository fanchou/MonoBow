"""Transfer individual strokes, never an ordered score or simulation state."""

import argparse
import json
from dataclasses import asdict, replace
from functools import partial
from pathlib import Path

from .dexterous import UnreachableTarget
from .dual import export
from .explore import Player, UnresolvedStops, calibrate, length, place, timing
from .freebow import FreeBow
from .grip import GripGesture, GripViolin
from .listener import GATES, listen
from .melody import pcm
from .ode import recorder, vibrato_passed
from .physics import Stroke
from .pickup import PickupBow
from .recoil import attach
from .solo import listen_trial, train
from .steady import ReleaseStroke, SteadyBow, SupportedStroke, recover
from .train import write


def gesture(d):
    kind = SupportedStroke if "brace" in d else GripGesture
    if "release_force" in d:
        kind = ReleaseStroke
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
    ear-calibrated routes. Search uses audio, a mechanical veto and tactile
    feedback (slip and timing of load loss). Every trial uses the same fork.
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
        self.bank = library if hasattr(library, "rank") else None
        if self.bank is None:
            for example in library:
                b = gesture(example["bow"])
                self.memory.setdefault((example["hz"], b.duration), []).append(b)

    require_pads = False
    arm_shift = False
    learned_pickup = False
    prior_slip = 0.0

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
                a, ok, *touch = attempt(b, label)
            except UnreachableTarget:
                return False
            heard.append((b, a, ok, len(heard)))
            # Wide, periodic modulation can itself violate the pitch
            # gate. Correct it before resampling bow loads, even if the
            # pitch failure prevented a passing tone score.
            if (
                self.learned_pickup
                and ok
                and n.beats == 2
                and a["fit"] >= 0.8
                and a["depth"] > GATES["pitch_p95_max"]
                and not a["passed"]
            ):
                if probe(self.refine(b, a), "按实测音偏收窄揉弦并校正节奏"):
                    return True
            # A crossing can unload a pad before the normal grip pulse
            # has even peaked. Try reaching peak grip just before the
            # measured loss. Never change the peak load or the veto.
            if self.learned_pickup and not ok and getattr(b, "brace", 0) and touch:
                lost_ms = touch[0]
                if lost_ms is not None and lost_ms < b.brace_rise_ms:
                    rise = max(2, int(lost_ms - 0.25))
                    if probe(replace(b, brace_rise_ms=rise), "按指腹卸力时刻提前增握"):
                        return True
                elif (
                    lost_ms is not None
                    and lost_ms <= 65
                    and b.brace == 1.7
                    and b.roll_scale == 1
                    and a["passed"]
                ):
                    # Already at maximum extra grip during the roll. Preserve
                    # the sound, reducing acceleration instead of squeezing.
                    if probe(
                        replace(b, roll_scale=1.12), "换弦时卸力，放缓转腕并推迟落弓"
                    ):
                        return True
                elif (
                    len(touch) > 1
                    and touch[1] >= 0.002
                    and b.roll_scale == 1
                    and a["stable"] >= 0.95
                ):
                    if probe(
                        replace(timing(b, a), roll_scale=1.2),
                        "按弓根滑移放慢换弦，校正收弓",
                    ):
                        return True
            if self.require_pads and not ok and not getattr(b, "brace", 0):
                for retry in recover(b, self.last):
                    if probe(retry, "调整换弦握力和落弓位置"):
                        return True
            return ok and a["passed"] and a["stable"] == 1

        def merit(x):
            b, a, ok, _ = x
            return (ok and a["passed"], ok, a["stable"], self.value(b, a))

        prior = (
            self.bank.rank(n, self.x, self.last, self.travel)
            if self.bank is not None
            else self.memory.get(key, [])
        )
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
        # Crossing consumes grip reserve. Once 80% of the displacement
        # budget has been used, first try a different stop on the current
        # string. Carry over the last audible stroke, never its pitch.
        if self.learned_pickup and self.last and self.prior_slip >= 0.0016:
            nearby = [b for b in starts if b.angle == self.last.angle]
            if nearby and starts[0].angle != self.last.angle:
                for same in nearby:
                    if probe(
                        replace(
                            same,
                            stroke=self.last.stroke,
                            onset=self.last.onset,
                            cutoff=self.last.cutoff,
                        ),
                        "减少滑移，优先在原弦试奏",
                    ):
                        break
                starts.sort(key=lambda g: abs(g.angle - self.last.angle))
        for b in starts:
            if (
                heard
                and heard[-1][2]
                and heard[-1][1]["passed"]
                and heard[-1][1]["stable"] == 1
            ):
                break
            if probe(
                b,
                "复用本轮动作"
                if b == self.cache.get(key)
                else "迁移已验证的握弓动作"
                if b in prior
                else "按耳测音域试奏",
            ):
                break
            # A new grasp changes the effective stroke even for a familiar
            # articulation. Refine a nearly stable, safe crossing before
            # trying a new grip that may lose opposition.
            if (
                self.learned_pickup
                and self.last
                and abs(b.angle - self.last.angle) > 0.36
                and heard
                and heard[-1][2]
                and 0.75 <= heard[-1][1]["stable"] < 0.95
            ):
                candidate = heard[-1][0]
                if any(
                    probe(
                        replace(
                            candidate,
                            stroke=replace(
                                candidate.stroke,
                                speed=min(
                                    0.21, max(0.13, candidate.stroke.speed * speed)
                                ),
                                load=min(
                                    0.26, max(0.078, candidate.stroke.load * force)
                                ),
                            ),
                        ),
                        "保留稳定握法，微调弓速与弓压",
                    )
                    for speed, force in (
                        (1.0, 1.08),
                        (1.0, 0.92),
                        (0.94, 1.0),
                        (1.05, 1.0),
                        (0.95, 1.14),
                        (1.04, 0.86),
                    )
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
                # A quiet crossing can stay below the audible range even
                # under higher load. Retain the stable grip while bringing
                # the contact closer to the bridge and increasing bow speed.
                if self.learned_pickup and audio["level"] < -29:
                    stroke = parent.stroke
                    if any(
                        probe(
                            replace(
                                timing(parent, audio),
                                stroke=replace(
                                    stroke,
                                    speed=min(0.23, stroke.speed + faster),
                                    distance=max(0.026, stroke.distance - closer),
                                    load=min(0.26, stroke.load * factor),
                                ),
                            ),
                            "弱音换弦，提速并靠近琴桥",
                        )
                        for faster, closer, factor in (
                            (0.04, 0.010, 1.4),
                            (0.02, 0.005, 1.0),
                            (0.04, 0.015, 1.15),
                        )
                    ):
                        break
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


def identify_strings(hear):
    """A new contact equilibrium can hide a string. Repeat the blind sweep
    with different bow loads. Never infer missing pitches from the score."""

    def under_load(gain):
        def probe(b):
            return hear(replace(b, stroke=replace(b.stroke, load=b.stroke.load * gain)))

        return probe

    for gain, alternate in ((1.0, 0.87), (0.87, 1.13)):
        try:
            return calibrate(under_load(gain), retry_stop=under_load(alternate))
        except UnresolvedStops:
            continue
    return calibrate(under_load(1.13), retry_stop=hear)


def practice(notes, seed, limit, expression, *, factory, library):
    rig = factory()
    probes = []

    def hear(b):
        w, _ = rig.fork().play(b)
        a, _ = listen(pcm(w).astype(float) / 32767, eighth=True)
        probes.append(dict(bow=asdict(b), pitch=a["pitch"]))
        return a["pitch"]

    stations = (
        identify_strings(hear)
        if getattr(factory, "learned_pickup", False)
        else calibrate(hear)
    )
    player = Apprentice(stations, seed, expression, library)
    player.travel = factory.travel_limit
    player.require_pads = getattr(factory, "require_pads", False)
    player.arm_shift = getattr(factory, "arm_shift", False)
    player.learned_pickup = getattr(factory, "learned_pickup", False)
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
            if player.learned_pickup:
                step = candidate.first_unload
                rows[-1]["first_unload_step"] = step
                return (
                    a,
                    ok,
                    step * 1000 * candidate.m.opt.timestep if step else None,
                    candidate.drift_peak,
                )
            return a, ok

        index = player.select(note, attempt, limit)
        if index is None:
            print("No admissible gesture for note", i + 1, flush=True)
            break
        rows[base + index]["selected"] = True
        rig, g = states[index]
        if player.learned_pickup:
            player.prior_slip = rig.drift_peak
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
        if hasattr(library, "rank"):
            library = [e for e in library.data["entries"] if e["wins"]]
        library = [
            {
                **entry,
                "bow": {
                    k: v
                    for k, v in entry["bow"].items()
                    if k not in {"brace", "brace_rise_ms", "roll_scale"}
                },
            }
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
        help="Certified lesson, stroke list or contextual skill bank. Omit for cold start.",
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
        "--fixed-pickup",
        dest="factory",
        action="store_const",
        const=PickupBow,
        help="Reproduce the archived, known-rack baseline",
    )
    mode.add_argument(
        "--pickup",
        nargs="?",
        const=True,
        type=Path,
        metavar="SKILL",
        help="Learn to find and lift the bow, or load a frozen policy from monobow.acquire",
    )
    cli.add_argument(
        "--rack-offset-mm",
        type=float,
        nargs=3,
        metavar=("X", "Y", "Z"),
        help="Set a test scene displacement in mm. Only the simulator receives it.",
    )
    cli.add_argument(
        "--rack-yaw-deg",
        type=float,
        help="Rotate the rack in the instrument plane and enable blind heading estimation.",
    )
    cli.add_argument(
        "--random-rack",
        nargs="?",
        const="auto",
        metavar="SEED",
        help="Randomize both position and heading. Supply a seed to repeat a layout.",
    )
    args = cli.parse_args()
    if args.pickup:
        import numpy as np

        from .acquire import SPAN, fit, random_rack
        from .seek import seeking_factory

        scene_seed = None
        if args.random_rack is not None:
            if args.rack_offset_mm is not None or args.rack_yaw_deg is not None:
                cli.error("Choose --random-rack or explicit rack coordinates")
            if args.random_rack == "auto":
                from secrets import randbits

                scene_seed = randbits(32)
            else:
                try:
                    scene_seed = int(args.random_rack)
                except ValueError:
                    cli.error("Expected an integer scene seed")
                if not 0 <= scene_seed < 2**32:
                    cli.error("Scene seed must be an unsigned 32-bit integer")
            print("Rack seed", scene_seed, flush=True)
            offset, yaw = random_rack(scene_seed)
        else:
            offset = (
                np.asarray(args.rack_offset_mm) / 1000
                if args.rack_offset_mm
                else np.random.default_rng(args.seed + 2).uniform(-SPAN, SPAN)
            )
            yaw = (
                np.deg2rad(args.rack_yaw_deg) if args.rack_yaw_deg is not None else None
            )
        if not np.all(np.abs(offset) <= SPAN):
            cli.error("Rack offset outside the calibrated workspace (+/-30, 40, 20 mm)")
        if args.out.exists():
            cli.error("Choose a new output directory")
        profile = (
            fit(args.seed)
            if args.pickup is True
            else json.loads(args.pickup.read_text(encoding="utf8"))
        )
        if scene_seed is not None:
            profile["rack_seed"] = scene_seed
        if yaw is not None:
            from .orient import rehearse
            from .seek import Skill

            rig, failures = rehearse(offset, Skill(**profile["skill"]), yaw)
            profile.update(skill=asdict(rig.skill), failed_trials=failures)
        args.factory = seeking_factory(profile, offset, rack_yaw=yaw)
    elif (
        args.rack_offset_mm
        or args.rack_yaw_deg is not None
        or args.random_rack is not None
    ):
        cli.error("Rack options require --pickup")
    library = []
    if args.memory:
        prior = json.loads(args.memory.read_text(encoding="utf8"))
        if isinstance(prior, dict) and "format" in prior:
            from .memory import SkillBank

            library = SkillBank(prior)
        else:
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
