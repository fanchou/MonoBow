"""Select a second, stress-trained policy without reading evaluation scores."""

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from .listener import GATES, listen
from .physics import ARM, TENSION, Rig, Stroke, play
from .string import SR
from .train import blind_set, held_out, record, write


def selection_grid():
    """Training only. Cross the extremes and the centre; vary ripple sign."""
    return [
        Rig(h * 1e-6, m, TENSION * (1 + t), (-1) ** (i + j + k) * 0.045)
        for i, h in enumerate((-65, 0, 65))
        for j, m in enumerate((0.685, 0.77, 0.855))
        for k, t in enumerate((-0.0055, 0.0055))
    ] + sample_rigs(103506, 64)


def sample_rigs(seed, count):
    rng = np.random.default_rng(seed)
    return [
        Rig(
            rng.uniform(-60e-6, 60e-6),
            rng.uniform(0.69, 0.85),
            TENSION * rng.uniform(0.994, 1.006),
            rng.uniform(-0.04, 0.04),
        )
        for _ in range(count)
    ]


def select(trials, regulate, grid):
    ranked = []
    for t in trials:
        if not t["passed"]:
            continue
        audio = [
            listen(play(Stroke(**t["stroke"]), rig, regulate=regulate)[0], SR)[0]
            for rig in grid
        ]
        scores = [a["score"] for a in audio]
        rank = [
            sum(a["passed"] for a in audio),
            min(scores),
            round(float(np.mean(scores)), 4),
        ]
        ranked.append(dict(id=t["id"], rank=rank, stroke=t["stroke"]))
        print(t["id"], rank, flush=True)
    if not ranked:
        raise ValueError("no trial passed the original training conditions")
    return sorted(ranked, key=lambda trial: trial["rank"], reverse=True)


def refine(folder):
    data = json.loads((folder / "training.json").read_text("utf8"))
    if (
        data["gate"] != GATES
        or data["version"]["model_sha256"]
        != hashlib.sha256(ARM.read_bytes()).hexdigest()
    ):
        raise ValueError("retrain with the current gates and model")
    regulate = data["force_regulation"]
    grid = selection_grid()
    ranked = select(data["trials"], regulate, grid)
    out = folder / "robust"
    out.mkdir()
    write(
        out / "frozen.json",
        dict(
            champion=ranked[0]["id"],
            stroke=ranked[0]["stroke"],
            max_bows=3,
            candidates=ranked,
            grid=list(map(asdict, grid)),
            gate=GATES,
            force_regulation=regulate,
            version=data["version"],
        ),
    )
    # The evaluator has no path back to the selector.
    evaluate(out)


def panels():
    return dict(
        test=held_out(),
        blind=blind_set(),
        reserve=sample_rigs(291831, 32),
        fresh=sample_rigs(3472251, 64),
        confirmation=sample_rigs(807217, 64),
    )


def perform(out, key, rig, frozen):
    """Only an audio failure may unlock the next frozen action on this rig."""
    takes = []
    candidates = frozen["candidates"][: frozen["max_bows"]]
    for n, choice in enumerate(candidates, 1):
        row = record(
            out,
            f"{key}_{n}",
            Stroke(**choice["stroke"]),
            rig,
            frozen["force_regulation"],
        )
        row["trial"] = choice["id"]
        takes.append(row)
        if row["audio"]["passed"]:
            break
    return takes


def evaluate(out):
    frozen = json.loads((out / "frozen.json").read_text("utf8"))
    if (
        frozen["gate"] != GATES
        or frozen["version"]["model_sha256"]
        != hashlib.sha256(ARM.read_bytes()).hexdigest()
    ):
        raise ValueError("incompatible frozen policy")
    summary = dict(
        champion=frozen["champion"],
        order=[c["id"] for c in frozen["candidates"][: frozen["max_bows"]]],
        panels={},
    )
    for group, rigs in panels().items():
        sequences = [
            perform(out, f"{group}{i:02d}", rig, frozen)
            for i, rig in enumerate(rigs, 1)
        ]
        write(out / (group + ".json"), sequences)
        rows = [seq[0] for seq in sequences]
        missed = {
            seq[0]["key"]: [
                dict(
                    trial=r["trial"],
                    hits=r["audio"]["hits"],
                    sigma=r["audio"]["sigma"],
                    passed=r["audio"]["passed"],
                )
                for r in seq
            ]
            for seq in sequences
            if not seq[0]["audio"]["passed"]
        }
        passed = len(rows) - len(missed)
        within_budget = sum(seq[-1]["audio"]["passed"] for seq in sequences)
        summary["panels"][group] = dict(
            passed=passed,
            total=len(rows),
            within_budget=within_budget,
            bows=sum(map(len, sequences)),
            worst_stable=min(r["audio"]["stable"] for r in rows),
            max_sigma=max(r["audio"]["sigma"] for r in rows),
            max_p95=max(
                r["audio"]["p95"] if r["audio"]["p95"] is not None else 12000
                for r in rows
            ),
            missed=missed,
        )
        print(group, passed, within_budget, "/", len(rows), flush=True)
    write(out / "summary.json", summary)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    refine(ap.parse_args().folder)
