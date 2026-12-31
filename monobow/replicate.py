"""Fixed-budget comparison. Same first action, constraints, and number of replays."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

import numpy as np

from .learner import FIRST, Player, aggregate, decode
from .listener import listen
from .physics import play
from .train import TRAIN, blind_set, write


def run(task):
    mode, seed, n = task
    rng = np.random.default_rng(seed)
    agent = Player(seed)
    first = None
    best = None
    for i in range(1, n + 1):
        if mode == "random":
            s = FIRST if i == 1 else decode(rng.random(5))
        else:
            s, _ = agent.ask()
        reports = [listen(play(s, e)[0])[0] for e in TRAIN]
        if mode != "random":
            agent.tell(reports)
        rank = (all(row["passed"] for row in reports), aggregate(reports))
        if rank[0] and first is None:
            first = i
        if best is None or rank > best:
            best = rank
            win = s
            index = i
    checks = [listen(play(win, e)[0])[0] for e in blind_set()]
    return dict(
        mode=mode,
        seed=seed,
        n=n,
        first=first,
        champion=index,
        stroke=asdict(win),
        score=best[1],
        passed=best[0],
        stress_pass=sum(c["passed"] for c in checks),
        stress_count=len(checks),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="comparison.json", type=Path)
    p.add_argument("--workers", default=4, type=int)
    args = p.parse_args()
    jobs = [
        (mode, seed, 40)
        for seed in [17, 18, 19, 20, 21, 22, 23, 24]
        for mode in ["heuristic", "random"]
    ]
    rows = []
    with ProcessPoolExecutor(args.workers) as pool:
        for row in pool.map(run, jobs):
            print(
                row["mode"],
                row["seed"],
                row["score"],
                row["first"],
                row["stress_pass"],
                flush=True,
            )
            rows.append(row)
    write(args.out, rows)
