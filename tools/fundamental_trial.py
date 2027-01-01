"""Run both policies on identical, independent first-take rigs."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from tools.field_audit import run
from tools.fundamental_fit import BASE, FROZEN, MODEL, POLICY, sha, store
from tools.recovery_fit import reconstruct


def take(item):
    root, seed, mode, model = item
    return mode, run(
        seed,
        lesson=BASE / "recital.json",
        mode="debut",
        out=root / mode,
        profile=BASE / "adaptation-profile.json",
        policy=BASE / "selection-policy.json",
        tone=BASE / "resonance-policy.json",
        debut=BASE / "debut-revised.json",
        clear_rack=True,
        phrase=POLICY,
        traction=FROZEN,
        settle=True,
        coordination=model if mode == "coordination" else None,
    )


def trial(root, first, count, jobs, model):
    policy = json.loads(model.read_bytes())
    if (
        policy != reconstruct(policy)
        or count < 1
        or any(s in policy["development"] for s in range(first, first + count))
    ):
        raise ValueError("Unexpected model or development seed")
    items = []
    for mode in ("control", "coordination"):
        (root / mode).mkdir(parents=True, exist_ok=False)
        items.extend((root, seed, mode, model) for seed in range(first, first + count))
    sources = [
        Path("monobow") / x
        for x in (
            "landing.py",
            "fundamental.py",
            "listener.py",
            "ode.py",
            "violin.py",
            "reserve.py",
            "sustain.py",
            "rehearsal.py",
        )
    ]
    store(
        root / "frozen.json",
        dict(
            first=first,
            count=count,
            policy=sha(model),
            sources={p.name: sha(p) for p in sources},
        ),
    )
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for result in pool.map(take, items):
            print("complete", result, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--first", type=int, required=True)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--count", type=int, default=8)
    p.add_argument("--jobs", type=int, default=16)
    p.add_argument("--model", type=Path, default=MODEL)
    a = p.parse_args()
    trial(a.root, a.first, a.count, a.jobs, a.model)
