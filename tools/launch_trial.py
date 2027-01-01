"""Run an entire frozen block before inspecting paired qualification outcomes."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from tools.decay_trial import CONFIRM, perform
from tools.fundamental_fit import sha, store
from tools.launch_fit import MODEL, fit

MODES = ("control", "launch")
BLOCK = tuple(range(78000, 78032))


def roster(development, block=BLOCK):
    if (
        set(development).intersection(block)
        or not block
        or len(set(block)) != len(block)
    ):
        raise ValueError("Unknown or overlapping qualification worlds")
    return tuple(block)


def sources():
    """Track controller, simulator, scoring and runner code across the block."""
    result = {}
    for f in (
        *sorted(Path("monobow").glob("*.py")),
        Path("tools/field_audit.py"),
        Path("tools/decay_trial.py"),
        Path("tools/launch_trial.py"),
        Path("tools/pad_audit.py"),
    ):
        result[f.as_posix()] = hashlib.sha256(
            f.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
    return result


def freeze(model, block=BLOCK):
    data = json.loads(model.read_bytes())
    return dict(
        policy=sha(model),
        seeds=list(roster(data["development"], block)),
        sources=sources(),
    )


def execute(root, mode, jobs, model, block):
    folder = root / mode
    snapshot = freeze(model, block)
    folder.mkdir(parents=True, exist_ok=False)
    store(folder / "frozen.json", snapshot)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for result in pool.map(
            perform, [(s, folder, model, snapshot["policy"]) for s in block]
        ):
            print("complete", result, flush=True)
    if snapshot != freeze(model, block):
        raise ValueError("Controller changed during qualification")


def trial(root, mode, jobs):
    if mode not in MODES:
        raise ValueError("Unknown arm")
    model = CONFIRM if mode == "control" else MODEL
    if mode == "launch" and json.loads(model.read_bytes()) != fit():
        raise ValueError("Launch fit no longer matches")
    execute(root, mode, jobs, model, BLOCK)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--mode", choices=MODES, required=True)
    p.add_argument("--jobs", type=int, default=16)
    a = p.parse_args()
    trial(a.root, a.mode, a.jobs)
