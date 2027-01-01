"""Compare bounded pressure changes from an identical already-heard prefix. Development only."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from monobow.ode import verify_contacts
from monobow.phrase import signals, state
from monobow.rehearsal import measure
from monobow.reserve import Secured, recovery
from monobow.sustain import PULSES
from tools.field_audit import boundary
from tools.fundamental_fit import NOTES, POLICY, sha, store
from tools.landing_train import setup
from tools.recovery_fit import REVISED

SEEDS = tuple(x + i for i in range(8) for x in (70000, 71000, 72000, 73000)) + tuple(
    range(73008, 73016)
)


def run(seed, root):
    path = root / f"{seed}.json"
    try:
        rig, bank, plan, _ = setup(seed)
    except (ValueError, RuntimeError) as e:
        store(path, dict(seed=seed, error=str(e), rows=[]))
        return seed, str(e)
    player = Secured(json.loads(POLICY.read_bytes()), json.loads(REVISED.read_bytes()))
    rig.traction.recovery = partial(recovery, player.rules)
    rig.traction.decay = lambda cue: 0
    rows = []
    pcm = hashlib.sha256()
    count = 0
    for i, note in enumerate(NOTES):
        b, info = player.choose(NOTES[i : i + 3], plan[i : i + 3])
        start = rig.fork()
        r, w, t = measure(rig, b, note, bank, balanced=True)
        verify_contacts(t, [b], all_strings=False)
        rig.flush_poses()
        pcm.update(w.tobytes())
        row = dict(signals=signals(r), code=info["code"])
        if rig.monitor.checks:
            (cue,) = rig.monitor.checks
            count += 1
            ms = cue["ms"]
            prefix = w[: ms * 24]
            row.update(
                cue=cue,
                history=state(player.history),
                entry=boundary(start),
                prefix=hashlib.sha256(prefix.tobytes()).hexdigest(),
                effects=[],
            )
            for code in range(1, len(PULSES) + 1):
                arm = start.fork()
                if boundary(arm) != row["entry"]:
                    raise ValueError("Changed initial state")
                arm.traction.decay = lambda cue, code=code: code
                try:
                    rr, x, tt = measure(arm, b, note, bank, balanced=True)
                    verify_contacts(tt, [b], all_strings=False)
                    arm.flush_poses()
                except (RuntimeError, ValueError):
                    row["effects"].append(None)
                    continue
                if (
                    arm.monitor.checks != [cue]
                    or not np.array_equal(prefix, x[: len(prefix)])
                    or not np.array_equal(t[:ms], tt[:ms])
                    or abs(arm.x - rig.x) > 1e-9
                ):
                    raise AssertionError("Unmatched observation or travel")
                row["effects"].append(signals(rr))
        player.observe(r)
        rows.append(row)
        if i in (13, 33, 59, 89):
            print(seed, i + 1, count, flush=True)
    rig.joint_report()
    store(path, dict(seed=seed, baseline=sha(REVISED), pcm=pcm.hexdigest(), rows=rows))
    return seed, sum(x["signals"][0] for x in rows), count


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=19)
    a = parser.parse_args()
    a.root.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        for result in pool.map(partial(run, root=a.root), SEEDS):
            print("done", result, flush=True)
