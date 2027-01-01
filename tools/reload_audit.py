"""Check independent reloads against the certified take and archived microphone data."""

import argparse
import hashlib
import json
from pathlib import Path

from monobow.memory import SkillBank
from monobow.train import write
from monobow.transfer import gesture
from tools.adaptation_report import verified_wav
from tools.field_report import NOTES, STEPS, digest


def verify(original, replay, bank):
    if (
        original["mode"] not in ("refine", "selective-refine", "resonant-refine")
        or replay["mode"] != "retained"
    ):
        raise ValueError("Expected a rehearsed take and an independent memory run")
    if (
        any(
            key in replay
            for key in ("practice", "probes", "decisions", "policy_sha256")
        )
        or not bank.balanced
    ):
        raise ValueError("Unexpected practice, calibration or controller")
    for key in ("world", "pickup", "pcm", "rows", "joints", "peak_overlap_m"):
        if original[key] != replay[key]:
            raise ValueError(f"Replay differs at {key}")
    if not digest(original)["passed"] or not digest(replay)["passed"]:
        raise ValueError("Both takes need certification")
    joints = replay["joints"]
    if (
        joints["hinges"] != 44
        or joints["steps"] != STEPS + replay["pickup"]["steps"]
        or joints["min_limit_margin_deg"] <= 0
    ):
        raise ValueError("Incomplete joint verification")
    x, previous = 0.0, None
    for note, row in zip(NOTES, replay["rows"], strict=True):
        b = bank.rank(note, x, previous, 0.179)[0]
        if b != gesture(row["bow"]):
            raise ValueError("Reloaded action differs from the saved policy")
        x, previous = row["x_end"], b
    return dict(
        seed=replay["world"]["seed"],
        pcm=replay["pcm"],
        joints=joints,
        notes=len(replay["rows"]),
    )


def collect(root, first, count, reference="refine"):
    if count < 1:
        raise ValueError("Expected at least one scene")
    result = []
    for seed in range(first, first + count):
        memory = (root / reference / f"{seed}-skills.json").read_bytes()
        pair = []
        for mode in (reference, "retained"):
            path = root / mode / f"{seed}.json"
            data = json.loads(path.read_text())
            if data["world"]["seed"] != seed or data["mode"] != mode:
                raise ValueError("Mislabelled scene")
            verified_wav(path.with_suffix(".wav"), data["pcm"])
            pair.append(data)
        item = verify(*pair, SkillBank(json.loads(memory)))
        result.append(dict(item, memory_sha256=hashlib.sha256(memory).hexdigest()))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--first", type=int, default=54000)
    cli.add_argument("--count", type=int, default=6)
    cli.add_argument(
        "--reference",
        choices=("refine", "selective-refine", "resonant-refine"),
        default="refine",
    )
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    write(args.out, collect(args.root, args.first, args.count, args.reference))
