"""Rehearse from feedback on isolated physics forks. Certify on a fresh world."""

from dataclasses import asdict, replace

import numpy as np

from .dexterous import UnreachableTarget
from .explore import place, timing
from .hand import SUBSTEPS
from .intonation import VibratoMonitor
from .melody import pcm
from .memory import diagnosis
from .ode import grade, verify_contacts
from .online import Monitor
from .physics import HZ
from .resonance import ToneMonitor
from .steady import prepare_release, recover
from .transfer import gesture


def measure(rig, action, note, bank=None, *, recatch=False, balanced=False):
    rig.monitor = None
    if bank is not None:
        station = min(
            bank.data["stations"], key=lambda s: abs(s["angle"] - action.angle)
        )
        rules = getattr(rig, "tone_rules", None)
        if rules is not None:
            if not balanced or recatch:
                raise ValueError("Tone recovery requires balanced feedback")
            monitor = (
                VibratoMonitor if getattr(rig, "track_vibrato", False) else ToneMonitor
            )
            if getattr(rig, "traction", None) is not None:
                from functools import partial

                from .traction import TractionMonitor

                monitor = partial(TractionMonitor, policy=rig.traction)
                if hasattr(rig.traction, "recovery"):
                    from .sustain import SustainMonitor

                    monitor = partial(SustainMonitor, policy=rig.traction)
                    if hasattr(rig.traction, "decay"):
                        from .sustain import DecayMonitor

                        monitor = partial(DecayMonitor, policy=rig.traction)
            rig.monitor = monitor(
                note.hz,
                station["slope"],
                rules,
                guard=getattr(rig, "guard_tone", False),
            )
        else:
            rig.monitor = Monitor(
                note.hz, station["slope"], recatch=recatch, balanced=balanced
            )
    wave, trace = rig.play(action)
    if not np.isfinite(wave).all() or abs(wave).max() >= 1:
        raise RuntimeError("Saturated recording")
    audio = pcm(wave)
    a, _ = grade(audio, note)
    ok = rig.valid_grip() and rig.stroke_peak <= rig.peak_limit
    row = dict(
        audio=a,
        grip=rig.valid_grip(),
        peak_N=rig.stroke_peak,
        slip_mm=rig.drift_peak * 1000,
        load_N=float(min(rig.lowest)),
        unloaded=rig.unloaded,
        first_unload_step=rig.first_unload,
        passed=bool(ok and a["passed"]),
    )
    if rig.monitor:
        row.update(events=rig.monitor.events)
        if hasattr(rig.monitor, "checks"):
            row["decay_drift_mm"] = [c["drift"] for c in rig.monitor.checks]
        if getattr(rig.monitor, "profile", None) is not None:
            row["capture_slip_mm"] = rig.monitor.grip_trace
        if getattr(rig.monitor, "guard", False):
            row["prefix_slip_mm"] = rig.monitor.slip_mm
    return row, audio, trace


def repairs(b, row, previous):
    a = row["audio"]
    # After the transient brace has ended, changing its rise time cannot
    # maintain contact. Try a sustained grip and move load to the pinky.
    if row["slip_mm"] >= 2 or (
        row["slip_mm"] > 1.9 and (row["first_unload_step"] or 0) > 0.16 * HZ * SUBSTEPS
    ):
        for force, balance in ((5.55, -0.035), (5.95, -0.05), (4.8, -0.035)):
            if (force, balance) != (b.squeeze, b.balance):
                yield replace(b, squeeze=force, balance=balance), "sustain grip"
    if row["unloaded"] or row["peak_N"] > 1:
        for g in recover(b, previous):
            yield (
                replace(g, brace_rise_ms=2, roll_scale=1.12),
                "reduce roll acceleration",
            )
            yield replace(g, brace_rise_ms=2), "earlier grip"
    if not a["timing"] and a["stable"] >= 0.85:
        yield timing(b, a), "correct timing"
    if b.depth and a.get("depth") and (not a.get("vibrato") or (a["p95"] or 0) > 15):
        yield (
            replace(b, depth=min(b.depth * 1.1, b.depth * 9.5 / a["depth"], 0.003)),
            "recenter vibrato",
        )
    # Frequent changes in the double-slip regime are most responsive to
    # different attack and contact conditions. Preserve speed and bow travel.
    if not a["passed"]:
        for gain, delta in (
            (0.82, 0),
            (1.2, 0),
            (1.0, 0.007),
            (1.0, -0.006),
            (0.88, 0.011),
            (1.12, -0.009),
        ):
            yield (
                replace(
                    b,
                    stroke=replace(
                        b.stroke,
                        load=max(0.06, min(0.28, b.stroke.load * gain)),
                        distance=max(0.026, min(0.084, b.stroke.distance + delta)),
                    ),
                ),
                "change attack contact",
            )
        yield (
            replace(
                b,
                squeeze=4.35 if b.squeeze >= 5 else 5.55,
                balance=-0.035 if b.balance >= 0 else 0.035,
            ),
            "rebalance grip",
        )


def audio_summary(row):
    audio = row["audio"]
    return (
        audio["hits"],
        audio["frames"],
        audio["attack_ms"],
        audio["release_ms"],
        round(row["slip_mm"], 3),
    )


def pregrip(
    start,
    previous,
    b,
    notes,
    bank,
    earlier,
    current,
    limit,
    *,
    balanced=False,
    reserves=None,
):
    """Respond to early pad loss by changing the grip *before* crossing.

    Both notes must pass on the same continuous fork. Keep the old winner
    until a whole pair is certified. Charge each trial to its own note.
    """
    controls = ((5.55, -0.035), (5.95, -0.05), (4.8, 0.0), (5.1, -0.065))
    leads = [
        (replace(previous, squeeze=f, balance=p), "prepare grip before crossing")
        for f, p in controls
    ]
    if getattr(start, "prepare_release", False):
        leads.extend(
            (prepare_release(previous, f, p), "prepare grip at release")
            for f, p in controls
        )
    for lead, preparation in leads:
        if len(earlier) >= limit or len(current) >= limit:
            break
        if any(gesture(r["bow"]) == lead for r in earlier):
            continue
        mid = start.fork()
        a, _, trace = measure(
            mid, lead, notes[0], bank, recatch=False, balanced=balanced
        )
        verify_contacts(trace, [lead], all_strings=False)
        trial = dict(x=start.x, rule=preparation, bow=asdict(lead), **a)
        if a["passed"]:
            tails = [(b, "cross after pregrip")]
            tested = set()
            while tails and len(current) < limit:
                candidate, rule = tails.pop(0)
                tail = place(candidate, mid.x, mid.travel_limit)
                if tail in tested:
                    continue
                tested.add(tail)
                end = mid.fork()
                z, _, trace = measure(
                    end, tail, notes[1], bank, recatch=False, balanced=balanced
                )
                verify_contacts(trace, [tail], all_strings=False)
                current.append(dict(x=mid.x, rule=rule, bow=asdict(tail), **z))
                if z["passed"]:
                    earlier.append(trial)
                    return mid, end, lead, tail
                if reserves is None:
                    break
                if len(tested) == 1:
                    # Keep the new lead intact when grip is safe but the sound
                    # fails. Search from this exact state, never splice audio.
                    from .adapt import alternatives

                    tails.extend((q, "reserve after pregrip") for q in reserves)
                    if z["grip"] and z["peak_N"] <= 1:
                        tails.extend(
                            (q, "retune after pregrip")
                            for q, label in alternatives(tail, b, [z])
                            if label in ("pressure", "timing", "bridge")
                        )
                    else:
                        tails.append(
                            (
                                replace(
                                    tail,
                                    squeeze=getattr(
                                        lead, "release_force", lead.squeeze
                                    ),
                                    balance=getattr(
                                        lead, "release_balance", lead.balance
                                    ),
                                ),
                                "match grip across notes",
                            )
                        )
                    # Leave space for other preparations if this one fails.
                    tails = tails[:6]
        # No new pair was selected. Leave the retained action at the end.
        earlier.insert(-1, trial)
    return None


def rehearse(rig, notes, bank, limit, log, *, guide=None, reserves=None):
    """One successful fork advances the practice state. Never reset a played note in a take."""
    plan = []
    prior_start = None
    balanced = guide is not None
    if reserves is not None and (not balanced or len(reserves) != len(notes)):
        raise ValueError("Expected one reserve set per guided stroke")
    for i, note in enumerate(notes):
        previous = plan[-1] if plan else None
        x = rig.x
        matches = bank.rank(note, x, previous, rig.travel_limit)
        queue = [(b, "recall") for b in matches]
        if balanced:
            queue.insert(0, (place(guide[i], x, rig.travel_limit), "ensemble"))
        seen = set()
        history = []
        log.append(history)
        paired = False
        while queue and len(seen) < limit and len(history) < limit:
            b, rule = queue.pop(0)
            b = place(b, x, rig.travel_limit)
            if b in seen:
                continue
            seen.add(b)
            candidate = rig.fork()
            try:
                row, _, trace = measure(
                    candidate, b, note, bank, recatch=False, balanced=balanced
                )
            except UnreachableTarget:
                continue
            verify_contacts(trace, [b], all_strings=False)
            history.append(dict(x=x, rule=rule, bow=asdict(b), **row))
            if row["passed"]:
                prior_start, rig = rig, candidate
                plan.append(b)
                print("learn", rig.world.seed, i + 1, len(history), rule, flush=True)
                break
            # In the selective mode include the full initial grip ramp (up
            # to 12 ms). Early unloading may originate on the previous note.
            early_limit = 0.012 if reserves is not None else 0.002
            if (
                not paired
                and prior_start is not None
                and row["first_unload_step"]
                and row["first_unload_step"] * rig.m.opt.timestep <= early_limit
            ):
                paired = True
                pair = pregrip(
                    prior_start,
                    previous,
                    b,
                    notes[i - 1 : i + 1],
                    bank,
                    log[-2],
                    history,
                    limit,
                    balanced=balanced,
                    reserves=reserves[i] if reserves is not None else None,
                )
                if pair:
                    prior_start, rig, lead, tail = pair
                    plan[-1:] = [lead, tail]
                    print(
                        "learn",
                        rig.world.seed,
                        i + 1,
                        len(history),
                        "pregrip",
                        flush=True,
                    )
                    break
            failure = diagnosis(row["audio"], row["grip"] and row["peak_N"] <= 1)
            stats = bank.data["strategies"].get(failure, {})

            def strength(item, stats=stats):
                record = stats.get(item[1], {})
                return (record.get("passed", 0) + 1) / (record.get("trials", 0) + 2)

            # Prioritize a direct response to the observed failure. Do not
            # let an endless chain of variations starve alternative gestures.
            fixes = sorted(repairs(b, row, previous), key=strength, reverse=True)
            if balanced:
                from .adapt import alternatives, retune

                station = min(
                    bank.data["stations"], key=lambda s: abs(s["angle"] - b.angle)
                )
                fixes = (
                    list(retune(b, row, station["slope"], note.hz))
                    + list(alternatives(b, guide[i], [row]))
                    + fixes
                )
                if reserves is not None and len(history) == 1:
                    # Prefer same-posture recoveries over blind pressure sweeps.
                    # A mechanical failure still gets the grip response first.
                    slot = 1 if failure == "grip" else 0
                    fixes[slot:slot] = [(q, "transfer repair") for q in reserves[i]]
                if (
                    reserves is not None
                    and failure == "grip"
                    and previous is not None
                    and row["first_unload_step"]
                    and row["first_unload_step"] * rig.m.opt.timestep < 0.065
                ):
                    # The hair is still airborne. Acoustic pressure cannot fix
                    # unloading before landing. Reduce transverse acceleration
                    # by keeping the last bridge distance during the roll.
                    support = next(iter(recover(b, previous)))
                    hold = replace(
                        support,
                        stroke=replace(b.stroke, distance=previous.stroke.distance),
                        brace_rise_ms=2,
                        roll_scale=1.12,
                    )
                    fixes = [
                        (hold, "hold bridge during roll"),
                        (replace(hold, roll_scale=1.16), "slower supported roll"),
                        (replace(hold, roll_scale=1.06), "shorter supported roll"),
                    ] + fixes
                # Drop duplicates before reserving places at the head of the queue.
                keep = seen.copy()
                distinct = []
                for choice, reason in fixes:
                    if choice not in keep:
                        distinct.append((choice, reason))
                        keep.add(choice)
                fixes = distinct
            print("retry", i + 1, len(history), failure, audio_summary(row), flush=True)
            if len(history) == 1:
                # Explore distinct repairs and at least one alternative
                # before recursing on a poor attack or an infeasible grip.
                queue = fixes[:3] + queue[:1] + fixes[3:] + queue[1:]
            elif (
                failure in ("timing", "grip", "vibrato")
                and fixes
                and rule != fixes[0][1]
            ):
                queue[:0] = fixes[:1]
                queue.extend(fixes[1:])
            else:
                queue.extend(fixes)
        else:
            raise RuntimeError(f"Practice budget exhausted on note {i + 1}")
    return plan


def consolidate(bank, notes, log, final, *, balanced=False):
    """Update durable memory only after an independent certified take."""
    if not len(notes) == len(log) == len(final) or any(
        not trials
        or not checked["passed"]
        or not trials[-1]["passed"]
        or checked["audio"] != trials[-1]["audio"]
        for trials, checked in zip(log, final, strict=True)
    ):
        raise ValueError("Practice and certification disagree")
    if balanced:
        bank.data["controller"] = "balanced"
    bank.data["generation"] = 1 + bank.data.get("generation", 0)
    previous = None
    for note, attempts in zip(notes, log, strict=True):
        after = None
        for r in attempts:
            b = gesture(r["bow"])
            selected = r is attempts[-1]
            after = bank.observe(
                note,
                r["x"],
                previous,
                b,
                r["audio"],
                r["grip"] and r["peak_N"] <= 1,
                r["rule"],
                certified=selected,
                after=after,
            )
        previous = b
