"""Paired diagnostic replays. Do not use these for the independent trial."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import partial
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.fundamental import Fundamental
from monobow.ode import verify_contacts
from monobow.phrase import context, signals
from monobow.rehearsal import measure
from monobow.reserve import PROFILES, supported
from tools.field_audit import boundary
from tools.fundamental_fit import MODEL, NOTES, POLICY, sha, store
from tools.landing_train import setup


def probe(seed, root):
    path = root / "coordination" / f"{seed}.json"
    data = json.loads(path.read_bytes())
    pcm = wavfile.read(path.with_suffix(".wav"))[1]
    rig, bank, plan, _ = setup(seed)
    player = Fundamental(
        json.loads(POLICY.read_bytes()), json.loads(MODEL.read_bytes())
    )
    rows = []
    pos = 0
    for i, n in enumerate(NOTES):
        b, choice = player.choose(NOTES[i : i + 3], plan[i : i + 3])
        expected = data["rows"][i]
        if (
            choice != expected["phrase"]
            or asdict(b) != expected["bow"]
            or boundary(rig) != expected["entry"]
        ):
            raise ValueError("Unmatched entry")
        if i + 1 in (47, 50, 56, 71, 80):
            trial = dict(
                index=i,
                gesture=context(NOTES[i : i + 3], plan[i : i + 3]),
                entry=expected["entry"],
                original=signals(expected),
                arms=[],
            )
            for code in range(1, len(PROFILES) + 1):
                arm = rig.fork()
                if boundary(arm) != expected["entry"]:
                    raise ValueError("Changed physics state")
                bow = supported(b, code)
                try:
                    row, _, trace = measure(arm, bow, n, bank, balanced=True)
                    arm.flush_poses()
                    verify_contacts(trace, [bow], all_strings=False)
                except (ValueError, RuntimeError):
                    trial["arms"].append(None)
                    continue
                trial["arms"].append(signals(row))
            rows.append(trial)
        row, wave, trace = measure(rig, b, n, bank, balanced=True)
        rig.flush_poses()
        verify_contacts(trace, [b], all_strings=False)
        if (
            signals(row) != signals(expected)
            or boundary(rig) != expected["exit"]
            or not np.array_equal(wave, pcm[pos : pos + len(wave)])
        ):
            raise ValueError("Divergent replay")
        player.observe(row)
        pos += len(wave)
        if i % 30 == 29:
            print(seed, i + 1, flush=True)
    rig.joint_report()
    return dict(seed=seed, pcm=data["pcm"], samples=pos, trials=rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    with ProcessPoolExecutor(max_workers=8) as pool:
        scenes = list(pool.map(partial(probe, root=a.root), range(69000, 69008)))
    store(a.out, dict(scenes=scenes, policy=sha(MODEL)))
