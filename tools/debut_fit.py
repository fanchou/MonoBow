"""Search attacks offline using randomized stick-slip transients, then validate on full rigs."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from numba import njit

from monobow.adapt import retrieve
from monobow.debut import FORMAT, propose, signature
from monobow.listener import GATES, features
from monobow.memory import SkillBank
from monobow.resonance import load_rules
from monobow.selective import select
from monobow.string import RATE, junction
from monobow.train import write
from monobow.violin import DENSITIES, TUNING, Body
from tools.field_report import NOTES
from tools.resonance_report import interventions, verify_phase
from tools.selection_report import verify_take

BASE = Path("evidence")
TRIALS = 16


@njit(cache=True)
def smooth(x):
    u = max(0.0, min(1.0, x))
    return u * u * (3 - 2 * u)


@njit(cache=True)
def render(
    wave_speed,
    hz,
    grip,
    den,
    mu,
    dist,
    speed,
    force,
    onset,
    attack,
    late,
    lead,
    wander,
    noise,
    drift,
):
    """Reduced string model for ranking only. Approximate first contact and
    motor settling, keep the final 84 ms of a 111–330 ms attack. No arm model
    or carry-over here. The full rig can reject even the highest-ranked choice.
    """
    v = wave_speed
    a = 2 * RATE / v
    period = RATE / hz
    z = 2 * den * v
    N = 220
    left, right = np.zeros(1024), np.zeros(1024)
    sig = np.zeros(N * 96)
    last_load = last_velocity = 0.0
    for k in range(N):
        t = k + 111
        load = (
            force
            * smooth((t - 128.0 - late) / 21)
            * (1 - 0.095 * (1 - smooth((t - 148 - late) / 67)))
            * (1 + (lead - 1) * (1 - smooth((t - 155.0) / 48.0)))
        )
        vel = (
            speed * smooth((t - onset + 1.0) / attack)
            + wander * (1 - smooth((t - 142) / 65))
            + 0.00072 * np.sin(0.084 * t + noise)
        )
        d = dist + drift * (t - 160) / 180 + 0.000047 * np.cos(0.06 * t + noise)
        junction(
            left,
            right,
            k * 96,
            sig,
            96,
            a * d,
            period - a * d,
            z,
            mu,
            last_load,
            load,
            last_velocity,
            vel,
            grip,
            (1 - grip) * 0.36,
            a * (0.33 - d),
        )
        last_load, last_velocity = load, vel
    return sig[-96 * 84 :]


def simulate(key):
    hz, angle, finger, duration, distance, speed, base, onset, attack, accent = key
    lane = round(angle / 0.24 + 1.5)
    # Common random numbers make candidate comparisons paired.
    rng = np.random.default_rng(30)
    params = []
    for _ in range(TRIALS):
        c = 2 ** (rng.uniform(-5, 5) / 1200)
        params.append(
            (
                TUNING[lane] * 0.66 * c,
                hz * c,
                1.0 if not finger else 0.997,
                DENSITIES[lane],
                rng.uniform(0.745, 0.795),
                rng.uniform(-0.00026, 0.00026),
                rng.uniform(0, 5),
                rng.uniform(-0.004, 0.004),
                rng.uniform(0, 6.28),
                rng.uniform(-0.0003, 0.0003),
            )
        )
    options = []
    for off in (0.0, -6.0, 6.0):
        if not 25 <= distance + off <= 85:
            continue
        for pressure in [base, *[i * 0.001 for i in range(50, 246, 15)]]:
            body = Body()
            samples = []
            for a, h, g, d, m, j, dt, dd, nn, df in params:
                sig = render(
                    a,
                    h,
                    g,
                    d,
                    m,
                    (distance + off) * 0.001 + j,
                    speed * 0.001,
                    pressure,
                    1000 * onset,
                    1000 * attack,
                    dt,
                    accent,
                    dd,
                    nn,
                    df,
                )
                samples.append(body_response(body, sig))
            f, level, r, u = features(np.stack(samples), 24000, hz)
            y = (
                (abs(f - hz) < 0.0085 * hz)
                & (level > -29)
                & (level < -19.5)
                & (r > 0.92)
                & (u > 0.41)
            )
            merit = (
                int(y.sum()) + float(u.mean()) - abs(off) / 5 - abs(pressure - base) * 4
            )
            options.append(
                dict(
                    pressure_N=pressure,
                    offset_mm=off,
                    hits=int(y.sum()),
                    merit=round(merit, 4),
                )
            )
    best = max(options, key=lambda o: o["merit"])
    return dict(gesture=list(key), original=options[0]["hits"], **best)


def body_response(body, sig):
    """Reset each impulse response so candidates never hear one another."""
    for _, _, z in body.modes:
        z.fill(0)
    body.state.fill(0)
    return body.emit(sig)[-1440:]


def development():
    source = (BASE / "resonance.json").read_bytes()
    results = json.loads(source)
    tone = (BASE / "resonance-policy.json").read_bytes()
    sha = hashlib.sha256(tone).hexdigest()
    if results["tone_sha256"] != sha or results["gate"] != GATES:
        raise ValueError("Wrong development recordings")
    bank = SkillBank.learn(json.loads((BASE / "recital.json").read_bytes()))
    recalled = retrieve(
        json.loads((BASE / "adaptation-profile.json").read_bytes()), NOTES, bank, 0.179
    )
    selector = json.loads((BASE / "selection-policy.json").read_bytes())
    plans = {}
    risks = set()
    crossings = set()
    for c in results["cases"]:
        seed = c["world"]["seed"]
        plan, _, decisions = select(
            selector, recalled, NOTES, c["probes"], bank.data["stations"]
        )
        if decisions != c["decisions"]:
            raise ValueError("Development planner changed")
        plans[seed] = plan
        for idx, reason in c["guard"]["failed"].items():
            i = int(idx) - 1
            if reason == "grip" and i:
                crossings.add((plan[i - 1].angle, plan[i].angle))
            elif reason in ("tone", "fundamental", "timing"):
                risks.add(signature(NOTES[i], plan[i]))
    info = dict(
        format=FORMAT,
        gate=GATES,
        development=sorted(set(json.loads(tone)["development"]) | set(plans)),
        tone_sha256=sha,
        source_sha256=hashlib.sha256(source).hexdigest(),
        crossings=[list(x) for x in sorted(crossings)],
        trials=TRIALS,
    )
    return info, results, plans, sorted(risks)


def search(jobs):
    info, _, _, risks = development()
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        info["attacks"] = [
            r for r in pool.map(simulate, risks) if r["hits"] > r["original"]
        ]
    return info


def archive(directory, candidate):
    """Verify development PCM, planned movements and every feedback command."""
    proposed = json.loads(candidate)
    info, results, plans, _ = development()
    if {k: proposed[k] for k in info} != info:
        raise ValueError("Wrong development partition")
    bank = SkillBank.learn(json.loads((BASE / "recital.json").read_bytes()))
    rules = load_rules(json.loads((BASE / "resonance-policy.json").read_bytes()))
    cases = []
    for case in results["cases"]:
        seed = case["world"]["seed"]
        expected, changes = propose(proposed, NOTES, plans[seed])
        path = directory / f"{seed}.json"
        data = json.loads(path.read_bytes())
        if (
            data["mode"] != "debut-train"
            or not data["guard_tone"]
            or not data["track_vibrato"]
            or data["debut_sha256"] != hashlib.sha256(candidate).hexdigest()
            or data.get("changes") != changes
            or any(
                data[key] != case[key]
                for key in ("world", "pickup", "probes", "decisions")
            )
        ):
            raise ValueError("Inconsistent development take")
        take = verify_take(data, path, expected, [], bank)
        # A completed performance rejected for a dropped contact is valuable
        # negative evidence. Do not discard it or certify it as a success.
        if not take["completed"] or (
            take["error"]
            and (
                "grip" not in take["failed"].values()
                or take["error"]
                not in (
                    "Lost the grip or exceeded a grip limit",
                    "Missing grip samples or unsafe grip",
                )
            )
        ):
            raise ValueError("Development run failed outside the audited grip check")
        interventions(path, data, rules)
        verify_phase(path, data, rules, bank)
        cases.append(
            dict(
                seed=seed,
                **{
                    k: take[k]
                    for k in (
                        "pcm",
                        "accepted",
                        "failed",
                        "unloaded",
                        "joints",
                        "error",
                    )
                },
            )
        )
    return dict(search=proposed, cases=cases)


def fit(raw):
    """Require net gains at matching gestures without introducing grip failures.

    This measures performance in context, not isolated treatment effects:
    earlier movements can change later outcomes even on an identical gesture.
    """
    training = json.loads(raw)
    info, results, plans, risks = development()
    proposed = training["search"]
    if {k: proposed[k] for k in info} != info:
        raise ValueError("Unrecognized search history")
    scores = {tuple(row["gesture"]): [] for row in proposed["attacks"]}
    if not scores.keys() <= set(risks):
        raise ValueError("Unknown attack")
    leads = {}
    unsafe = set()
    for case, pilot in zip(results["cases"], training["cases"], strict=True):
        seed = case["world"]["seed"]
        if seed != pilot["seed"] or pilot["accepted"] + len(pilot["failed"]) != len(
            NOTES
        ):
            raise ValueError("Missing development results")
        plan = plans[seed]
        _, changes = propose(proposed, NOTES, plan)
        for i, (n, b) in enumerate(zip(NOTES, plan, strict=True)):
            idx = str(i + 1)
            before = case["guard"]["failed"].get(idx)
            after = pilot["failed"].get(idx)
            key = signature(n, b)
            # Include both sides of the handover in the contact veto.
            if after == "grip":
                unsafe.add(key)
                if i:
                    unsafe.add(signature(NOTES[i - 1], plan[i - 1]))
            if key in scores:
                scores[key].append((seed, before, after))
            if i and "release" in changes.get(str(i), {}):
                # Carry the grip change over only on the duration of approach
                # for which there is evidence of lost support.
                prev = plan[i - 1]
                leads.setdefault((prev.angle, b.angle, prev.duration), []).append(
                    (seed, before, after)
                )
    info["training_sha256"] = hashlib.sha256(raw).hexdigest()
    info["crossings"] = [
        list(k)
        for k, s in leads.items()
        if any(old == "grip" for _, old, _ in s)
        and all(new != "grip" for _, _, new in s)
    ]
    info["attacks"] = []

    # Count independent recoveries by destination. Two starting pressures
    # may converge to one identical stroke. Never promote one that regressed.
    def destination(row):
        hz, angle, digit, duration, dist, speed, _, onset, attack, accent = row[
            "gesture"
        ]
        return (
            hz,
            angle,
            digit,
            duration,
            dist + row["offset_mm"],
            speed,
            row["pressure_N"],
            onset,
            attack,
            accent,
        )

    gains = {}
    for row in proposed["attacks"]:
        s = scores[tuple(row["gesture"])]
        if tuple(row["gesture"]) not in unsafe:
            gains.setdefault(destination(row), set()).update(
                seed for seed, old, new in s if old and not new
            )
    for row in proposed["attacks"]:
        s = scores[tuple(row["gesture"])]
        recovered = sum(old is not None and new is None for _, old, new in s)
        regressed = sum(old is None and new is not None for _, old, new in s)
        worlds = len({seed for seed, _, _ in s})
        if (
            worlds >= 3
            and recovered > 0
            and regressed == 0
            and len(gains.get(destination(row), ())) >= 2
            and tuple(row["gesture"]) not in unsafe
        ):
            info["attacks"].append(
                dict(
                    row,
                    worlds=worlds,
                    paired=len(s),
                    recovered=recovered,
                    recovered_worlds=len(gains[destination(row)]),
                    regressed=regressed,
                )
            )
    return info


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--pilot", type=Path, help="Directory of debut-train recordings")
    p.add_argument("--candidate", type=Path, help="Search used in the pilot")
    p.add_argument(
        "--training",
        type=Path,
        help="Write verified pilot history, or read it to refit",
    )
    args = p.parse_args()
    if args.pilot or args.candidate:
        if not (args.candidate and args.pilot and args.training):
            p.error("Supply --pilot, --candidate, and --training together")
        write(args.training, archive(args.pilot, args.candidate.read_bytes()))
    write(
        args.out,
        fit(args.training.read_bytes()) if args.training else search(args.jobs),
    )


if __name__ == "__main__":
    main()
