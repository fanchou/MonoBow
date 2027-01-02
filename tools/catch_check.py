"""Check complete development trajectories predicted to depart from XVII."""

import argparse
import hashlib
import json
from pathlib import Path

from monobow.catch import Catch
from monobow.decay import Decay
from monobow.string import SR
from tools.catch_fit import MODEL, PARENT, TRAIN, fit
from tools.fundamental_fit import BASE, sha, store
from tools.response_check import check, recorded
from tools.response_report import REPORT as PRIOR

REPORT = BASE / "catch-development.json"


def expected(world, policy):
    """Only the first new intervention has the unchanged input history."""
    rows = world.get("rows", [])
    for i, r in enumerate(rows):
        if "cue" not in r:
            continue
        h = [s["base"]["signals"] for s in rows[i - 3 : i]]
        code = policy.choose(r["cue"], h)
        if code:
            return dict(note=i + 1, code=code, prefix=r["prefix"])
    return None


class Monitor:
    def __init__(self, policy):
        self.policy = policy
        self.parent = Decay(json.loads(PARENT.read_bytes())["decay"])

    def __call__(self, checks, history, row, wave):
        if not checks or self.parent.choose(checks[0], history):
            return None
        k = self.policy.choose(checks[0], history)
        if not k:
            return None
        if dict(kind="decay", ms=200, code=k) not in row["events"]:
            raise ValueError("Predicted pulse not executed")
        return dict(
            code=k, prefix=hashlib.sha256(wave[: SR // 5].tobytes()).hexdigest()
        )


def affected(model, worlds, cases):
    policy = Catch(model["decay"]["catch"])
    bank = {w["seed"]: w for w in worlds}
    selected = []
    starts = []
    for c in cases:
        action = expected(bank[c["seed"]], policy)
        if action:
            starts.append(action)
            selected.append(c)
    return policy, selected, starts


def build(root, jobs):
    data = fit()
    if data != json.loads(MODEL.read_bytes()):
        raise ValueError("Unmatched correction policy")
    policy, cases, starts = affected(
        data, json.loads(TRAIN.read_bytes()), json.loads(PRIOR.read_bytes())["cases"]
    )
    result = check(
        cases,
        root,
        jobs,
        model=MODEL,
        prior=PRIOR,
        parent="response",
        observe=Monitor(policy),
    )
    for c, pulse, saved in zip(cases, starts, result["cases"], strict=True):
        real = json.loads((root / f"{c['seed']}.json").read_bytes())["actions"]
        if (
            not real
            or real[0] != pulse
            or saved != recorded(c, root, sha(MODEL), parent="response")
        ):
            raise ValueError("Development replay disagrees with the matched start")
    result["first"] = starts
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=8)
    args = p.parse_args()
    result = build(args.root, args.jobs)
    store(REPORT, result)
    print(result["totals"])
