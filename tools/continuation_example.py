"""Certify the earliest new, physically changed, uninterrupted performance."""

import argparse
import json
import shutil
from pathlib import Path

from tools.continuation_fit import MODEL
from tools.continuation_report import REPORT, Review, verify
from tools.decay_trial import perform
from tools.fundamental_fit import BASE, sha
from tools.launch_example import certify

RECORD = BASE / "continuation-example.json"
WAV = Path("docs/media/continuation.wav")


def select(cases, name="continuation", control="control"):
    for case in cases:
        row = case[name]
        if row["passed"] and row["continued"] and not case[control]["passed"]:
            return case["seed"], row
    raise ValueError("No new whole pass with a changed continuation")


def demonstrate(
    seed, ref, model, record, wav, arm, *, export=None, repeat=None, review=Review
):
    if export and repeat:
        raise ValueError("Use distinct export and independent repeat commands")
    if not export and not repeat:
        return certify(record, wav, seed, ref, model, review)
    folder = repeat or (export / arm)
    if repeat:
        folder.mkdir(parents=True, exist_ok=False)
        perform((seed, folder, model, sha(model)))
    log, pcm = folder / f"{seed}.json", folder / f"{seed}.wav"
    result = certify(log, pcm, seed, ref, model, review)
    if export:
        shutil.copyfile(log, record)
        shutil.copyfile(pcm, wav)
    return result


def main():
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
        "continuation",
        export=args.export,
        repeat=args.repeat,
    )


if __name__ == "__main__":
    main()
