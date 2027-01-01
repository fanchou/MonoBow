"""Development only. Compare approaches from a common continuous performance."""

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from monobow.decay import Decay
from monobow.launch import clear, launch, recipes
from monobow.ode import grade, verify_contacts
from monobow.phrase import context, signals
from monobow.rehearsal import measure
from monobow.reserve import Secured, recovery
from tools.decay_report import REPORT, SECOND, early
from tools.decay_trial import CONFIRM, confirmation
from tools.field_audit import boundary
from tools.fundamental_fit import NOTES, POLICY, sha, store
from tools.landing_train import setup


def risk():
    counts = Counter()
    for file in (REPORT, SECOND):
        for case in json.loads(file.read_bytes())["cases"]:
            counts.update(int(k) - 1 for k in case["decay"]["failed"])
    return {i: n for i, n in counts.items() if n >= 4 and i >= 2}


def prepare(seed):
    rig, bank, plan, _ = setup(seed)
    model = json.loads(CONFIRM.read_bytes())
    player = Secured(json.loads(POLICY.read_bytes()), model)
    observer = Decay(model["decay"])
    rig.traction.recovery = partial(recovery, player.rules)
    rig.traction.confirm = True
    rig.traction.decay = lambda cue: observer.choose(cue, player.history)
    return rig, bank, plan, player


def play(rig, b, n, bank):
    row, wave, trace = measure(rig, b, n, bank, balanced=True)
    verify_contacts(trace, [b], all_strings=False)
    rig.flush_poses()
    _, track = grade(wave, n)
    result = early(track, n.duration)
    begin, end = (0.22, 0.38) if n.duration < 1 else (0.30, n.duration - 0.20)
    sustained = track[(track[:, 0] >= begin) & (track[:, 0] <= end)]
    return (
        row,
        wave,
        dict(
            signals=signals(row),
            low=result["low"],
            drop=result["drop"],
            minimum=float(sustained[:, 4].min()),
            corrections=sum(
                e["kind"] in ("capture", "tone", "decay", "sustain")
                for e in row["events"]
            ),
        ),
    )


def collect(seed, root):
    path = root / f"{seed}.json"
    rig, bank, plan, player = prepare(seed)
    old = next(
        c["decay"]
        for c in json.loads(SECOND.read_bytes())["cases"]
        if c["seed"] == seed
    )
    scan = dict(target=rig.target.tolist(), yaw=rig.yaw)
    digest = hashlib.sha256()
    watch = risk()
    rows = []
    previous = None
    for i, note in enumerate(NOTES):
        args = NOTES[i : i + 3], plan[i : i + 3]
        b, _ = player.choose(*args)
        start = rig.fork() if i in watch else None
        row, wave, ref = play(rig, b, note, bank)
        digest.update(wave.tobytes())
        if bool(row["passed"]) != (str(i + 1) not in old["failed"]):
            raise ValueError("Baseline trajectory changed")
        item = dict(base=ref, score=context(*args)[0])
        if start:
            entry = boundary(start)
            following = plan[i + 1] if i + 1 < len(plan) else None
            item.update(entry=entry, attempts=[])
            for spec in recipes(b):
                bow = launch(b, spec)
                trial = dict(spec=spec)
                item["attempts"].append(trial)
                if bow == b or not clear(
                    scan, rig.score_swivel, previous, bow, following, start.x
                ):
                    trial["error"] = "unavailable"
                    continue
                arm = start.fork()
                if boundary(arm) != entry:
                    raise ValueError("Unequal starts")
                try:
                    _, _, result = play(arm, bow, note, bank)
                except (ValueError, RuntimeError) as error:
                    trial["error"] = str(error)
                    continue
                if abs(arm.x - rig.x) > 1e-9:
                    raise ValueError("Travel changed")
                trial.update(result)
            if boundary(start) != entry:
                raise ValueError("Mutated start")
            print(
                seed,
                i + 1,
                ref["signals"][0],
                "".join(
                    str(t["signals"][0]) if "signals" in t else "-"
                    for t in item["attempts"]
                ),
                flush=True,
            )
        player.observe(row)
        previous = b
        rows.append(item)
    rig.joint_report()
    if digest.hexdigest() != old["pcm"]:
        raise ValueError("Baseline microphone mismatch")
    store(path, dict(seed=seed, pcm=digest.hexdigest(), policy=sha(CONFIRM), rows=rows))
    return seed, len(watch)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=16)
    a = p.parse_args()
    a.root.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        for result in pool.map(partial(collect, root=a.root), confirmation()):
            print("done", result, flush=True)
