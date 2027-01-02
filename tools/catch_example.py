"""Publish and independently repeat the first new success with a new pulse."""

import argparse
import json
from pathlib import Path

from tools.catch_fit import MODEL
from tools.catch_report import REPORT, Review, verify
from tools.continuation_example import demonstrate
from tools.fundamental_fit import BASE
from tools.response_example import select

RECORD = BASE / "catch-example.json"
WAV = Path("docs/media/catch.wav")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    options = p.add_mutually_exclusive_group()
    options.add_argument("--export", type=Path)
    options.add_argument("--repeat", type=Path)
    args = p.parse_args()
    data = json.loads(REPORT.read_bytes())
    verify(data)
    seed, ref = select(data["cases"], "catch", "response", "catches")
    demonstrate(
        seed,
        ref,
        MODEL,
        RECORD,
        WAV,
        "catch",
        export=args.export,
        repeat=args.repeat,
        review=Review,
    )
