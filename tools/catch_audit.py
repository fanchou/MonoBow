"""Independently reconstruct every eligible development start from historical audio."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from scipy.io import wavfile

from monobow.catch import eligible
from monobow.phrase import signals, state
from monobow.string import SR
from tools import continuation_report, response_report
from tools.fundamental_fit import NOTES, sha
from tools.qualification import examine

SOURCES = {"continuation": continuation_report, "response": response_report}


def audit(case, *, root, archive, mode):
    seed = case["seed"]
    item = json.loads((root / f"{seed}.json").read_bytes())
    reader = SOURCES[mode].Review(SOURCES[mode].MODEL)
    ref = case[mode]
    replay = examine(seed, archive, review=reader)
    if replay != ref or item["seed"] != seed:
        raise ValueError("Mismatched archived parent")
    if not ref["completed"]:
        if item != dict(seed=seed, rejection=ref["error"]):
            raise ValueError("Missing pickup rejection")
        return seed, 0
    if item["pcm"] != ref["pcm"] or item["policy"] != sha(SOURCES[mode].MODEL):
        raise ValueError("Incorrect parent controller or recording")
    observations = {c["note"]: c["request"] or c["cue"] for c in reader.checks}
    recorded = reader.rows
    rate, samples = wavfile.read(archive / f"{seed}.wav")
    if rate != SR:
        raise ValueError("Incorrect sample rate")
    cursor = 0
    count = 0
    for i, (src, trained, n) in enumerate(
        zip(recorded, item["rows"], NOTES, strict=True)
    ):
        history = [signals(r) for r in recorded[max(0, i - 3) : i]]
        cue = observations.get(i + 1)
        hit = bool(
            i + 3 <= len(NOTES)
            and eligible(cue, history)
            and not reader.controller.choose(cue, history)
        )
        if hit != ("cue" in trained) or trained["base"]["signals"] != signals(src):
            raise ValueError("Changed coverage or hand feedback")
        if hit:
            count += 1
            prefix = samples[cursor : cursor + SR // 5]
            if (
                trained["history"] != state(history)
                or trained["cue"] != cue
                or trained["entry"] != src["entry"]
                or trained["prefix"] != hashlib.sha256(prefix.tobytes()).hexdigest()
            ):
                raise ValueError("Different pre-action data")
        cursor += round(n.duration * SR)
    if cursor != len(samples):
        raise ValueError("Truncated recording")
    return seed, count


def check(root, archive, mode, jobs):
    source = SOURCES[mode]
    data = json.loads(source.REPORT.read_bytes())
    source.verify(data)
    task = partial(audit, root=root, archive=archive, mode=mode)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        total = 0
        for seed, n in pool.map(task, data["cases"]):
            total += n
            print("checked", seed, n, flush=True)
    print(mode, len(data["cases"]), "scenes", total, "matched starts", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--mode", choices=tuple(SOURCES), required=True)
    p.add_argument("--jobs", type=int, default=10)
    args = p.parse_args()
    check(args.root, args.archive, args.mode, args.jobs)
