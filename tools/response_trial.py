"""Fresh qualification for response selection, paired with XIV and XVI."""

import argparse
import json
from pathlib import Path

from tools import continuation_trial
from tools.decay_trial import CONFIRM
from tools.fundamental_fit import sha
from tools.launch_trial import freeze
from tools.launch_trial import roster as distinct
from tools.response_fit import MODEL, PARENT, fit

BLOCK = tuple(range(80000, 80032))
MODELS = {"control": CONFIRM, "continuation": PARENT, "response": MODEL}
MODES = tuple(MODELS)


def roster(development):
    return distinct(development, BLOCK)


def snapshot(model):
    manifest = freeze(model, BLOCK)
    manifest["runner"] = sha(Path(__file__))
    manifest["sources"]["tools/continuation_trial.py"] = sha(
        Path(continuation_trial.__file__)
    )
    return manifest


def trial(root, mode, jobs):
    model = MODELS[mode]
    data = json.loads(model.read_bytes())
    if mode == "response" and fit() != data:
        raise ValueError("Controller does not match the selected responses")
    roster(data["development"])
    continuation_trial.run_frozen(root, mode, jobs, model, BLOCK, snapshot)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--mode", choices=MODES, required=True)
    p.add_argument("--jobs", type=int, default=16)
    a = p.parse_args()
    trial(a.root, a.mode, a.jobs)
