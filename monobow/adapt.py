"""Learn transportable bowing corrections. Policies see sound and hand state only."""

from dataclasses import asdict, replace
from math import log2
from statistics import median

from .explore import length
from .grip import GripGesture
from .hand import RANGES
from .listener import GATES, listen
from .melody import pcm
from .memory import context, distance
from .ode import verify_contacts
from .physics import Stroke
from .steady import SupportedStroke
from .transfer import gesture

FORMAT = "monobow.adaptation/1"


def probe(station, recipe=None):
    load, dist, onset = recipe if recipe is not None else (0.136, 0.057, 0.095)
    return GripGesture(
        stroke=Stroke(load, 0.18, dist, 0.095, 1.0),
        duration=0.5,
        direction=1,
        angle=station["angle"],
        finger=0,
        lateral=station["lateral"],
        stop=0.0,
        force=0.0,
        shift=0.0,
        depth=0.0,
        rate=0.0,
        onset=onset,
        cutoff=0.056,
        squeeze=5.55,
        balance=-0.035,
    )


def calibrate(rig, bank, recipes=None):
    """One 500 ms open-string trial per learned station, before the performance.

    Isolated trials share the measured post-pickup state, not future positions.
    Reject octave errors instead of interpreting them as large pitch offsets.
    """
    rows = []
    stations = bank.data["stations"]
    if recipes is not None and len(recipes) != len(stations):
        raise ValueError("Expected one probe per string")
    for i, station in enumerate(stations):
        test = rig.fork()
        b = probe(station, recipes[i] if recipes is not None else None)
        wave, trace = test.play(b)
        verify_contacts(trace, [b], all_strings=False)
        if hasattr(test, "flush_poses"):
            test.flush_poses()
        a, _ = listen(
            pcm(wave).astype(float) / 32767, target=station["hz"], eighth=True
        )
        cents = 1200 * log2(a["pitch"] / station["hz"]) if a["pitch"] else None
        safe = test.valid_grip() and test.stroke_peak <= test.peak_limit
        usable = bool(
            safe and cents is not None and abs(cents) <= 10 and a["stable"] >= 0.75
        )
        rows.append(
            dict(
                angle=b.angle,
                measured_hz=a["pitch"],
                reference_hz=station["hz"],
                cents=cents,
                used=usable,
                stable=a["stable"],
                fundamental=a["fundamental"],
                peak_N=test.stroke_peak,
                slip_mm=float(test.drift_peak * 1000),
                safe=bool(safe),
            )
        )
    return rows


def tune(action, note, tuning, stations):
    """Convert a heard fractional frequency shift to a left-hand correction."""
    if not action.finger:
        return action
    lookup = next((q for q in tuning if q["angle"] == action.angle and q["used"]), None)
    if lookup is None:
        return action
    station = next(s for s in stations if s["angle"] == action.angle)
    # The reciprocal-frequency slope was measured in the original lesson.
    delta = (1 - 2 ** (lookup["cents"] / 1200)) / (note.hz * station["slope"])
    lo, hi = RANGES[action.finger - 1]
    goal = min(hi - action.depth, max(lo + action.depth, action.stop + delta))
    return replace(action, stop=goal)


def span_match(b, reference):
    """Keep direction and the integral of velocity fixed across timing variants."""
    speed = reference.stroke.speed * length(reference) / length(b)
    if not 0.08 <= speed <= 0.27:
        return reference
    return replace(b, stroke=replace(b.stroke, speed=speed))


def preload(b, force):
    return replace(b, stroke=replace(b.stroke, load=max(0.05, min(0.285, force))))


def sustained(b):
    return replace(b, squeeze=5.55, balance=-0.035)


def secure_roll(b):
    params = asdict(sustained(b))
    params.update(stroke=b.stroke, brace=1.7, brace_rise_ms=2)
    return SupportedStroke(**params)


def proposal(b, base, heard, following):
    """Use independent earlier trials to prioritize timing, pitch and grip."""
    n = len(heard)
    failed = [v[0] for v in heard]
    label = []
    if base.get("depth") and base["depth"] > 11:
        b = replace(b, depth=b.depth * 9.8 / base["depth"])
        label.append("vibrato")
    if failed.count("timing") >= n / 3:
        release = median(v[1][5] for v in heard)
        b = span_match(
            replace(b, cutoff=min(0.1, max(0.03, b.cutoff + release * 0.0008))), b
        )
        label.append("release")
    if following and any(v[0] == "grip" for v in following):
        b = sustained(b)
        label.append("prepare")
    if "grip" in failed:
        b = secure_roll(b)
        label.append("support")
    if sum(k in ("tone", "fundamental") for k in failed) >= n / 4:
        b = preload(b, min(0.11, b.stroke.load * 0.72))
        label.append("pressure")
    return b, "+".join(label) or "recall"


def retune(b, row, slope, hz):
    """Use signed deviations from online listening when revisiting a stopped note."""
    if not b.finger or (row["audio"]["p95"] or 0) <= GATES["pitch_p95_max"]:
        return
    events = [
        e["cents"]
        for e in row.get("events", ())
        if e["kind"] == "pitch" and abs(e["cents"]) >= 8
    ]
    if not events:
        return
    error = max(events, key=abs)
    lo, hi = RANGES[b.finger - 1]
    for offset in (4, 7):
        delta = (2 ** ((-offset if error > 0 else offset) / 1200) - 1) / (hz * slope)
        target = min(hi - b.depth, max(lo + b.depth, b.stop + delta))
        yield replace(b, stop=target), "center measured pitch"


def alternatives(b, root, outcomes):
    """Generate alternative gestures from the failed sensor readings."""
    if any(not r["grip"] or r["peak_N"] > 1 for r in outcomes):
        yield secure_roll(b), "grip"
        yield replace(secure_roll(b), roll_scale=1.10), "roll"
    failed = [r["audio"] for r in outcomes if not r["audio"]["passed"]]
    if any(not a["timing"] and a["stable"] >= 0.85 for a in failed):
        late = max(failed, key=lambda a: abs(a["release_ms"]) + abs(a["attack_ms"]))
        yield (
            span_match(
                replace(
                    b,
                    onset=min(0.144, max(0.075, b.onset - late["attack_ms"] * 0.0006)),
                    cutoff=min(0.1, max(0.03, b.cutoff + late["release_ms"] * 0.00075)),
                ),
                root,
            ),
            "timing",
        )
    if failed:
        for gain in (0.53, 0.82, 1.2, 0.66, 1.4):
            yield preload(b, root.stroke.load * gain), "pressure"
        for delta in (-0.006, 0.007):
            yield (
                replace(
                    b,
                    stroke=replace(
                        b.stroke,
                        distance=max(0.026, min(0.081, b.stroke.distance + delta)),
                    ),
                ),
                "bridge",
            )
        yield replace(b, stroke=replace(b.stroke, accent=0.7)), "attack"
    yield root, "original"


def merit(rows):
    return (
        sum(r["grip"] and r["peak_N"] <= 1 for r in rows),
        sum(r["passed"] for r in rows),
        min(r["audio"]["stable"] for r in rows),
        sum(r["audio"]["score"] for r in rows),
    )


def candidates(nominal, first, label, ask, limit):
    """All worlds receive the same proposal. Advance all with the same winner."""
    queue = [(first, label)]
    seen = set()
    trials = []
    best = 0
    while queue and len(trials) < limit:
        b, rule = queue.pop(0)
        if b in seen:
            continue
        seen.add(b)
        rows = ask(b)
        trials.append(dict(bow=asdict(b), rule=rule, rows=rows))
        if merit(rows) > merit(trials[best]["rows"]):
            best = len(trials) - 1
        if all(r["passed"] for r in rows):
            break
        options = list(alternatives(b, nominal, rows))
        if (
            len(trials) > 1
            and options
            and options[0][1] in ("timing", "grip", "roll")
            and options[0][0] not in seen
        ):
            queue.insert(0, options.pop(0))
        queue.extend(options)
    return trials, best


def retrieve(profile, notes, bank, travel):
    """Look up *individual* skills. No bar offsets or scene identifiers."""
    if profile.get("format") != FORMAT or profile["gate"] != GATES:
        raise ValueError("Incompatible adaptation profile")
    defaults = bank.plan(notes, travel)
    previous = None
    x = 0.0
    plan = []
    for n, b in zip(notes, defaults, strict=True):
        key = context(x, previous)
        pool = [
            item
            for item in profile["entries"]
            if item["hz"] == n.hz and gesture(item["reference"]) == b
        ]
        hit = min(
            pool,
            key=lambda e: (distance(e["incoming"], key), -e["passed"], str(e["bow"])),
            default=None,
        )
        selected = gesture(hit["bow"]) if hit and hit["incoming"] == key else b
        if (
            selected.duration != n.duration
            or selected.angle != b.angle
            or selected.direction != b.direction
            or abs(
                length(selected) * selected.stroke.speed - length(b) * b.stroke.speed
            )
            > 1e-10
        ):
            raise ValueError("Incompatible gesture or travel")
        plan.append(selected)
        previous = b
        x += b.direction * b.stroke.speed * length(b)
    return plan
