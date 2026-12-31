"""Relearn the unmarked Ode score using the coupled shoulder, elbow and wrist drives."""

import argparse
from pathlib import Path

from .arms import DualViolin
from .build import page
from .melody import replay
from .solo import train

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--seed", type=int, default=17)
    args = cli.parse_args()
    result, media = train(args.out, seed=args.seed, factory=DualViolin)
    if not result["passed"]:
        raise SystemExit("Uncertified take. Review lesson.json.")
    print(result["safety"], flush=True)
    (args.out / "MonoBow-Dual.html").write_text(
        page(replay(result, media), melody=True), encoding="utf8"
    )
