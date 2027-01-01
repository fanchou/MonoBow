"""Predeclared first takes, with the previous revision as the paired baseline."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from tools.field_audit import run
from tools.fundamental_fit import BASE, FROZEN, POLICY, sha, store
from tools.recovery_fit import REVISED

MODEL = BASE / "decay-policy.json"
CONFIRM = BASE / "decay-confirm.json"
BLOCKS = (74000, 75000)


def roster(development=()):
    seeds = tuple(s + i for s in BLOCKS for i in range(32))
    if set(seeds).intersection(development):
        raise ValueError("Development leakage")
    return seeds


def confirmation(development=()):
    seeds = tuple(range(76000, 76024))
    if set(seeds).intersection(development):
        raise ValueError("Development leakage")
    return seeds


def confirmed(data):
    return dict(
        data,
        confirmation=True,
        development=sorted(set(data["development"]) | set(roster())),
    )


def perform(args):
    seed, folder, model, expected = args
    if sha(model) != expected:
        raise ValueError("Policy changed during qualification")
    return run(
        seed,
        lesson=BASE / "recital.json",
        mode="debut",
        out=folder,
        profile=BASE / "adaptation-profile.json",
        policy=BASE / "selection-policy.json",
        tone=BASE / "resonance-policy.json",
        debut=BASE / "debut-revised.json",
        clear_rack=True,
        phrase=POLICY,
        traction=FROZEN,
        settle=True,
        coordination=model,
    )


def trial(root, mode, jobs, *, confirm=False):
    folder = root / mode
    model = REVISED if mode == "control" else (CONFIRM if confirm else MODEL)
    data = json.loads(model.read_bytes())
    if mode == "decay":
        from tools.decay_fit import fit

        initial = fit()
        if (confirmed(initial) if confirm else initial) != data:
            raise ValueError("Policy could not be reconstructed")
    seeds = (confirmation if confirm else roster)(data["development"])
    folder.mkdir(parents=True, exist_ok=False)
    digest = sha(model)
    sources = [
        Path("monobow") / (name + ".py")
        for name in (
            "fundamental",
            "sustain",
            "reserve",
            "listener",
            "ode",
            "violin",
            "rehearsal",
            "phrase",
            "traction",
        )
    ]
    if mode == "decay":
        sources.append(Path("monobow/decay.py"))
    store(
        folder / "frozen.json",
        dict(policy=digest, seeds=seeds, sources={p.name: sha(p) for p in sources}),
    )
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for result in pool.map(perform, [(s, folder, model, digest) for s in seeds]):
            print("complete", result, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--mode", choices=("control", "decay"), required=True)
    p.add_argument("--jobs", type=int, default=16)
    p.add_argument("--confirm", action="store_true")
    a = p.parse_args()
    trial(a.root, a.mode, a.jobs, confirm=a.confirm)
