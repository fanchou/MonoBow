"""Transfer only corrections supported by paired experience and the current microphone.

Training sees earlier recordings. At inference the inputs are a score gesture,
incoming posture and the four pre-performance measurements. No simulation forks,
future notes, world parameters or scene identifiers are consumed by the selector.
"""

from collections import Counter
from dataclasses import replace
from math import isfinite

from .adapt import preload, secure_roll, tune
from .explore import length
from .listener import GATES
from .memory import context
from .transfer import gesture

FORMAT = "monobow.selective/1"


def signature(note, b, x, previous):
    return (note.hz, b, round(x * 1000), *context(x, previous).values())


def measurements(row):
    """A rejected measurement must not influence even the similarity weights."""
    if not row["used"]:
        return None
    values = (row["cents"], row["fundamental"], row["stable"])
    if not (
        row["safe"]
        and all(isfinite(v) for v in values)
        and abs(values[0]) <= 10
        and 0 <= values[1] <= 1
        and 0.75 <= values[2] <= 1
    ):
        raise ValueError("Inconsistent probe acceptance")
    return values


def distance_weight(current, reference):
    if current is None or reference is None:
        return 1.0
    c, f, s = current
    dc, df, ds = reference
    # Bound the influence of one neighbour. Similar open-string readings
    # do not guarantee identical stopped-string behaviour.
    return 1 + 1 / (
        1 + ((c - dc) / 3) ** 2 + ((f - df) / 0.12) ** 2 + ((s - ds) / 0.125) ** 2
    )


def key_from_row(r):
    return (
        r["hz"],
        gesture(r["bow"]),
        r["mm"],
        *(r["incoming"][n] for n in ("travel_cm", "roll", "direction", "digit")),
    )


def retrieve_policy(profile):
    if profile.get("format") != FORMAT or profile["gate"] != GATES:
        raise ValueError("Incompatible selection policy")
    index = {}
    for r in profile["entries"]:
        key = key_from_row(r)
        if key in index or not r["observations"]:
            raise ValueError("Ambiguous or empty selection history")
        index[key] = r
    return index


def choose(b, n, probe, stations, history):
    """Paired votes decide whether to trust pitch compensation. Estimate bow load
    separately using successful repairs across instruments, with no note lookup."""
    reading = measurements(probe)
    if probe["angle"] != b.angle:
        raise ValueError("Probe on wrong string")
    corrected = tune(b, n, [probe], stations) if reading is not None else b
    if not history:
        return corrected, [], dict(pitch="unseen", stroke="shared", support=0)
    obs = history["observations"]
    weight = [distance_weight(reading, o["probe"]) for o in obs]
    total = sum(weight)
    # Count only matched experiments where tuning actually changed this action.
    votes = sum(
        w * ((o["cal"] == "ok") - (o["raw"] == "ok"))
        for w, o in zip(weight, obs, strict=True)
        if o["moved"]
    )
    pitch = "open" if not b.finger else "rejected" if reading is None else "apply"
    if b.finger and reading is not None and votes < -total / 6 and not b.depth:
        pitch = "retain"
    use = pitch == "apply"
    initial = corrected if use else b
    other = b if use else corrected
    key = "cal" if use else "raw"
    bad = sum(w for w, o in zip(weight, obs, strict=True) if o[key] != "ok") / total
    grip = sum(o["cal"] == "grip" or o["raw"] == "grip" for o in obs)
    # Transfer motor deltas only within the same contact geometry. Keep
    # calibration, vibrato and the exact integrated travel of this instrument.
    support = Counter()
    evidence = Counter()
    for w, o in zip(weight, obs, strict=True):
        if o["repair"] is not None:
            load = o["repair"]
            support[load] += 1
            evidence[load] += w
    ranked = sorted(
        support, key=lambda v: (-evidence[v], -support[v], abs(v - b.stroke.load))
    )
    repairs = [preload(initial, load) for load in ranked]
    selected = initial
    rule = "shared"
    if ranked and support[ranked[0]] >= 2 and bad >= 0.26:
        selected = repairs[0]
        rule = "pressure"
    if grip:
        # Slower transition and additional support are coupled in SteadyBow.
        # Prefer a successful bridge distance observed during grip recovery.
        safe = secure_roll(selected)
        recovered = [o["bridge"] for o in obs if o["bridge"] is not None]
        dist = (
            sum(recovered) / len(recovered) if recovered else selected.stroke.distance
        )
        selected = replace(
            safe,
            roll_scale=max(1.10, getattr(selected, "roll_scale", 1)),
            stroke=replace(safe.stroke, distance=dist),
        )
        rule = "crossing"
    seen = {selected}
    options = []
    for candidate in [*repairs, initial, other]:
        if candidate not in seen:
            options.append(candidate)
            seen.add(candidate)
    return (
        selected,
        options,
        dict(
            pitch=pitch,
            stroke=rule,
            support=len(obs),
            risk=round(bad, 4),
            votes=round(votes, 3),
            pressure_votes=support[ranked[0]] if ranked else 0,
            grip=grip,
        ),
    )


def select(profile, plan, notes, probes, stations):
    index = retrieve_policy(profile)
    if len(probes) != 4 or {p["angle"] for p in probes} != {
        s["angle"] for s in stations
    }:
        raise ValueError("Expected one probe on each string")
    microphones = {p["angle"]: p for p in probes}
    x = 0.0
    previous = None
    actions, choices, decisions = [], [], []
    for n, b in zip(notes, plan, strict=True):
        entry = index.get(signature(n, b, x, previous))
        a, options, d = choose(b, n, microphones[b.angle], stations, entry)
        for q in (a, *options):
            if (
                q.angle != b.angle
                or q.direction != b.direction
                or q.duration != b.duration
                or abs(length(q) * q.stroke.speed - length(b) * b.stroke.speed) > 1e-10
                or not 0.025 <= q.stroke.distance <= 0.085
            ):
                raise ValueError("Selection changed travel or violated contact limits")
        actions.append(a)
        choices.append(options)
        decisions.append(d)
        x += b.direction * b.stroke.speed * length(b)
        previous = b
    return actions, choices, decisions
