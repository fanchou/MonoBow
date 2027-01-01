"""Compare post-attack corrections on matching pre-stroke physics states."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from monobow.fundamental import Fundamental
from monobow.ode import verify_contacts
from monobow.phrase import signals
from monobow.rehearsal import measure
from monobow.string import SR
from monobow.sustain import OPTIONS, WHEN
from tools.field_audit import boundary
from tools.fundamental_fit import MODEL, NOTES, POLICY, SEEDS, sha, store
from tools.landing_train import setup


def collect(seed, root):
    rig, bank, plan, _ = setup(seed)
    controller = Fundamental(
        json.loads(POLICY.read_bytes()), json.loads(MODEL.read_bytes())
    )
    main, results = [], []
    for i, n in enumerate(NOTES):
        b, choice = controller.choose(NOTES[i : i + 3], plan[i : i + 3])
        rig.traction.recovery = lambda cue: 0
        backup = rig.fork() if b.duration >= 1 else None
        row, pcm, trace = measure(rig, b, n, bank, balanced=True)
        verify_contacts(trace, [b], all_strings=False)
        rig.flush_poses()
        cue = rig.monitor.candidate
        if cue:
            prefix = pcm[: WHEN * SR // 1000]
            item = dict(
                index=i,
                entry=boundary(backup),
                cue=cue,
                history=controller.history,
                original=signals(row),
                hash=hashlib.sha256(prefix.tobytes()).hexdigest(),
                effects=[],
            )
            for code in range(1, len(OPTIONS) + 1):
                arm = backup.fork()
                if boundary(arm) != item["entry"]:
                    raise ValueError("State reset")
                arm.traction.recovery = lambda cue, code=code: code
                try:
                    r, x, t = measure(arm, b, n, bank, balanced=True)
                    verify_contacts(t, [b], all_strings=False)
                    arm.flush_poses()
                except (ValueError, RuntimeError):
                    item["effects"].append(None)
                    continue
                if (
                    not np.array_equal(prefix, x[: len(prefix)])
                    or not np.array_equal(trace[:WHEN], t[:WHEN])
                    or arm.monitor.candidate != cue
                    or abs(arm.x - rig.x) > 1e-9
                ):
                    raise AssertionError("Changed prefix or bow travel")
                item["effects"].append(signals(r))
            results.append(item)
        controller.observe(row)
        main.append(dict(code=choice["code"], signals=signals(row)))
        if i % 24 == 23:
            print(seed, i + 1, len(results), flush=True)
    rig.joint_report()
    store(
        root / f"{seed}.json",
        dict(seed=seed, model=sha(MODEL), main=main, comparisons=results),
    )
    return seed, sum(q["signals"][0] for q in main), len(results)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=16)
    a = p.parse_args()
    a.root.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        for res in pool.map(partial(collect, root=a.root), SEEDS):
            print(res, flush=True)
