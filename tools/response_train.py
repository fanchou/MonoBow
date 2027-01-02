"""Compare measured three-stroke responses under the full stage XVI controller."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from monobow.response import alternatives
from tools.continuation_fit import MODEL as PARENT
from tools.continuation_report import REPORT, verify
from tools.continuation_train import collect
from tools.fundamental_fit import NOTES


def starting_points(cases):
    scenes = [c for c in cases if c["continuation"]["completed"]]
    offered = set()
    for i in range(2, len(NOTES) - 2):
        j = i + 1
        if any(
            j in c["continuation"][k] for c in scenes for k in ("altered", "continued")
        ):
            continue
        failed = sum(str(j) in c["continuation"]["failed"] for c in scenes)
        prior = sum(
            str(j) in c[m]["failed"] for c in scenes for m in ("control", "launch")
        )
        low = sum(c["continuation"]["early"][i]["low"] for c in scenes)
        if failed and (failed >= 2 or low or prior >= 3):
            offered.add(i)
    return offered


def run(root, jobs):
    data = json.loads(REPORT.read_bytes())
    verify(data)
    cases = data["cases"]
    offered = starting_points(cases)
    root.mkdir(parents=True, exist_ok=False)
    print(
        "develop", len(cases), len(offered), sorted(i + 1 for i in offered), flush=True
    )
    task = partial(
        collect,
        root=root,
        offered=offered,
        exposed=set(),
        parent=PARENT,
        arm="continuation",
        choices=alternatives,
    )
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for result in pool.map(task, cases):
            print("done", result, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=16)
    a = p.parse_args()
    run(a.root, a.jobs)
