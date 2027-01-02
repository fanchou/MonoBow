"""Publish and independently repeat the first new success relative to stage XVI."""

import argparse
import json
from pathlib import Path

from tools.continuation_example import demonstrate
from tools.fundamental_fit import BASE
from tools.response_fit import MODEL
from tools.response_report import REPORT, Review, verify

RECORD = BASE / "response-example.json"
WAV = Path("docs/media/response.wav")


def select(cases, name="response", parent="continuation", field="responses"):
    for case in cases:
        row = case[name]
        if row["passed"] and row[field] and not case[parent]["passed"]:
            return case["seed"], row
    raise ValueError("No newly successful performance with this intervention")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    options = p.add_mutually_exclusive_group()
    options.add_argument("--export", type=Path)
    options.add_argument("--repeat", type=Path)
    args = p.parse_args()
    data = json.loads(REPORT.read_bytes())
    verify(data)
    seed, ref = select(data["cases"])
    demonstrate(
        seed,
        ref,
        MODEL,
        RECORD,
        WAV,
        "response",
        export=args.export,
        repeat=args.repeat,
        review=Review,
    )
