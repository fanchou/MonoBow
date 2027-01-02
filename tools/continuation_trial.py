"""Freeze three independent first takes in each previously unseen scene."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from tools.continuation_fit import MODEL, PARENT, fit
from tools.decay_trial import CONFIRM, perform
from tools.fundamental_fit import sha, store
from tools.launch_trial import freeze
from tools.launch_trial import roster as distinct

BLOCK = tuple(range(79000, 79032))
MODELS = {"control": CONFIRM, "launch": PARENT, "continuation": MODEL}
MODES = tuple(MODELS)


def roster(development):
    return distinct(development, BLOCK)


def snapshot(model):
    manifest = freeze(model, BLOCK)
    manifest["runner"] = sha(Path(__file__))
    return manifest


def trial(root, mode, jobs):
    model = MODELS[mode]
    data = json.loads(model.read_bytes())
    if mode == "continuation" and fit() != data:
        raise ValueError("Continuation fit does not match")
    roster(data["development"])
    run_frozen(root, mode, jobs, model, BLOCK, snapshot)


def run_frozen(root, mode, jobs, model, block, stamp):
    folder = root / mode
    frozen = stamp(model)
    folder.mkdir(parents=True, exist_ok=False)
    store(folder / "frozen.json", frozen)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for result in pool.map(
            perform, [(s, folder, model, frozen["policy"]) for s in block]
        ):
            print("complete", result, flush=True)
    if stamp(model) != frozen:
        raise ValueError("Controller or model changed during qualification")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--mode", choices=MODES, required=True)
    p.add_argument("--jobs", type=int, default=16)
    a = p.parse_args()
    trial(a.root, a.mode, a.jobs)
