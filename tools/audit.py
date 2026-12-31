"""Verify a local run without replaying physics. Fails closed on altered evidence."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile


def check(ok, why):
    if not ok:
        raise ValueError(why)


def audit(folder):
    d = json.loads((folder / "training.json").read_text("utf8"))
    frozen = json.loads((folder / "frozen.json").read_text("utf8"))
    seen = set()

    def check_row(row, key):
        check(row["key"] == key and key not in seen, key)
        seen.add(key)
        hz, x = wavfile.read(folder / (key + ".wav"))
        check(x.shape == (60000,) and hz == 24000 and x.dtype == np.int16, key)
        check(
            hashlib.sha256(x.astype("<i2").tobytes()).hexdigest() == row["pcm_hash"],
            key,
        )
        with np.load(folder / (key + ".npz"), allow_pickle=False) as z:
            tr, ear = z["trace"], z["listener"]
            check(tr.shape == (2500, 10) and ear.shape == (123, 6), key)
            check(np.isfinite(tr).all() and np.isfinite(ear).all(), key)
            check(np.isclose(tr[300:-200, 4].mean(), row["observed"]["load"]), key)
            sustain = ear[(ear[:, 0] >= 0.3) & (ear[:, 0] <= 2.30)]
            check(
                len(sustain) == 100
                and int(sustain[:, -1].sum()) == row["audio"]["hits"],
                key,
            )
            check(np.isclose(sustain[:, 2].std(), row["audio"]["sigma"]), key)

    best = None
    for i, t in enumerate(d["trials"], 1):
        check(i == t["id"] and len(t["rows"]) == 3, "wrong trial")
        for j, r in enumerate(t["rows"]):
            check_row(r, f"t{i:03d}_{j}")
        scores = [r["audio"]["score"] for r in t["rows"]]
        rank = (
            all(r["audio"]["passed"] for r in t["rows"]),
            round(0.6 * min(scores) + 0.4 * float(np.mean(scores)), 4),
        )
        check((t["passed"], t["score"]) == rank, "rank")
        if best is None or rank > best:
            best, leader = rank, i
        check(t["best"] == leader, "selection")
    check(frozen["id"] == d["champion"] == leader, "champion")
    check(frozen["stroke"] == d["trials"][leader - 1]["stroke"], "stroke")
    check(frozen["force_regulation"] == d["force_regulation"], "control")
    check(frozen["gate"] == d["gate"], "gate")
    for group, prefix, n in [("test", "v", 12), ("blind", "b", 24)]:
        check(len(d[group]) == n, group)
        for i, r in enumerate(d[group], 1):
            check_row(r, f"{prefix}{i:02d}")
        check(
            sum(r["audio"]["passed"] for r in d[group]) == d[group + "_passes"], group
        )
    print(f"{len(seen)} recordings and traces OK. Frozen trial {leader}.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    audit(p.parse_args().folder)
