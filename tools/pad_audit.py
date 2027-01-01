"""Re-measure fingertip loads from a frozen score, checking every audio sample."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.freebow import FreeBow
from monobow.hand import SUBSTEPS
from monobow.melody import pcm
from monobow.physics import HZ
from monobow.pickup import PickupBow
from monobow.steady import SteadyBow
from monobow.string import SR
from monobow.train import write
from monobow.transfer import gesture


def check(path, recording):
    lesson = json.loads(path.read_text(encoding="utf8"))
    rate, samples = wavfile.read(recording)
    if not (lesson["passed"] and "free_safety" in lesson and rate == SR):
        raise ValueError("Expected a certified free bow and its WAV")
    factory = (
        PickupBow
        if "pickup" in lesson
        else SteadyBow
        if "pad_safety" in lesson
        else FreeBow
    )

    if "search" in lesson.get("pickup", {}):
        from monobow.seek import seeking_factory

        pickup = lesson["pickup"]
        factory = seeking_factory(
            pickup, pickup["scene_offset"], rack_yaw=pickup.get("rack_yaw")
        )

    class Measured(factory):
        def inspect(self, row, wrench):
            support = super().inspect(row, wrench)
            if not self.preparing:
                self.loads.append(self.pressures.copy())
            return support

    rig = Measured()
    events, offset = [], 0
    minimum = np.full(5, np.inf)
    rows = [r for r in lesson["rows"] if r["run"]]
    if [r["index"] for r in rows] != list(range(len(lesson["notes"]))):
        raise ValueError("Incomplete or reordered performance")
    for r in rows:
        rig.loads = []
        signal, trace = rig.play(gesture(r["bow"]))
        if not np.array_equal(pcm(signal), samples[offset : offset + len(signal)]):
            raise ValueError(f"Recording mismatch at note {r['index'] + 1}")
        offset += len(signal)
        loads = np.asarray(rig.loads)
        if loads.shape != (len(trace) * SUBSTEPS, 5) or not np.isfinite(loads).all():
            raise ValueError("Missing grip samples")
        minimum = np.minimum(minimum, loads.min(axis=0))
        for index in np.flatnonzero(np.any(loads <= 0, axis=1)):
            events.append(
                dict(
                    note=r["index"] + 1,
                    step_in_note=int(index),
                    unloaded_digits=(np.flatnonzero(loads[index] <= 0) + 1).tolist(),
                )
            )
    if offset != len(samples) or rig.count != lesson["safety"]["substeps"]:
        raise ValueError("Incomplete replay")
    return dict(
        hz=HZ * SUBSTEPS,
        steps=rig.count,
        matched_pcm=offset,
        min_digit_N=minimum.tolist(),
        unloaded_steps=len(events),
        events=events,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("lesson", type=Path)
    cli.add_argument("wav", type=Path)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    data = check(args.lesson, args.wav)
    if args.out:
        write(args.out, data)
    print(json.dumps(data, indent=2))
