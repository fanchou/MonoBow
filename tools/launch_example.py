"""Publish one complete newly successful take, then verify it independently."""

import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from scipy.io import wavfile

from monobow.listener import GATES
from monobow.ode import audit
from tools.decay_trial import perform
from tools.field_report import STEPS, digest
from tools.fundamental_fit import BASE, NOTES, sha
from tools.launch_fit import MODEL
from tools.launch_report import REPORT, Replay, totals
from tools.launch_trial import MODES, roster
from tools.phrase_report import continuity
from tools.qualification import examine

RECORD = BASE / "launch-example.json"
WAV = Path("docs/media/launch.wav")


def select(data, modes=MODES):
    """Use a declared rule, never replace an unsuccessful scene."""
    name = modes[1]
    for c in data["cases"]:
        if c[name]["passed"] and not c[modes[0]]["passed"] and c[name]["altered"]:
            return c["seed"], c[name]
    raise ValueError("No new full pass with a recorded intervention")


def example():
    d = json.loads(REPORT.read_bytes())
    if (
        d["gate"] != GATES
        or d["policy"] != sha(MODEL)
        or d["totals"] != totals(d["cases"])
        or tuple(c["seed"] for c in d["cases"])
        != roster(json.loads(MODEL.read_bytes())["development"])
    ):
        raise ValueError("Unmatched qualification")
    return select(d)


def certify(log, wav, seed, ref, model=MODEL, review=Replay):
    data = json.loads(log.read_bytes())
    d = digest(data)
    if (
        not d["passed"]
        or not ref["passed"]
        or d["pcm"] != ref["pcm"]
        or data["world"]["seed"] != seed
        or data["coordination_sha256"] != sha(model)
        or len(data["probes"]) != 4
        or "practice" in data
        or data["joints"]["steps"] != STEPS + data["pickup"]["steps"]
        or data["joints"]["hinges"] != 44
        or data["joints"]["min_limit_margin_deg"] <= 0
        or continuity(data["rows"]) != len(NOTES) - 1
    ):
        raise ValueError("Unmatched performance record")
    samples = wavfile.read(wav)[1]
    if hashlib.sha256(samples.tobytes()).hexdigest() != d["pcm"]:
        raise ValueError("Unmatched PCM")
    grades = audit(wav, NOTES)
    if (
        not all(g["passed"] for g in grades)
        or sum(g["hits"] for g in grades) != ref["stable"]
    ):
        raise ValueError("Recording failed the original gates")
    # Run the same strict command-by-command verifier used for the whole
    # cohort. This also compares the archived measurement fields exactly.
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        shutil.copyfile(log, folder / f"{seed}.json")
        shutil.copyfile(wav, folder / f"{seed}.wav")
        replay = examine(seed, folder, review=review(model))
    if replay != ref:
        raise ValueError("Replayed take does not match the campaign")
    print(seed, d["accepted"], d["stable"], d["windows"], d["pcm"])
    return d


def main():
    p = argparse.ArgumentParser()
    actions = p.add_mutually_exclusive_group()
    actions.add_argument("--export", type=Path)
    actions.add_argument("--repeat", type=Path)
    a = p.parse_args()
    seed, ref = example()
    if a.export or a.repeat:
        root = a.repeat or a.export / MODES[1]
        if a.repeat:
            root.mkdir(parents=True, exist_ok=False)
            perform((seed, root, MODEL, sha(MODEL)))
        log, wav = root / f"{seed}.json", root / f"{seed}.wav"
        certify(log, wav, seed, ref)
        if a.export:
            shutil.copyfile(log, RECORD)
            shutil.copyfile(wav, WAV)
    else:
        certify(RECORD, WAV, seed, ref)


if __name__ == "__main__":
    main()
