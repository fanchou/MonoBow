"""Verify a local run without replaying physics. Fails closed on altered evidence."""

import argparse
import hashlib
import json
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np
from scipy.io import wavfile


def check(ok, why):
    if not ok:
        raise ValueError(why)


def audit(folder, robust=False):
    d = json.loads((folder / "training.json").read_text("utf8"))
    frozen = json.loads((folder / "frozen.json").read_text("utf8"))
    seen = set()

    def check_row(row, key, root=folder):
        check(row["key"] == key and key not in seen, key)
        seen.add(key)
        hz, x = wavfile.read(root / (key + ".wav"))
        check(x.shape == (60000,) and hz == 24000 and x.dtype == np.int16, key)
        check(
            hashlib.sha256(x.astype("<i2").tobytes()).hexdigest() == row["pcm_hash"],
            key,
        )
        with np.load(root / (key + ".npz"), allow_pickle=False) as z:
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
    if robust:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from monobow.listener import GATES
        from monobow.robust import panels, selection_grid

        root = folder / "robust"

        def read(name):
            return json.loads((root / (name + ".json")).read_text("utf8"))

        fixed = read("frozen")
        results = read("summary")
        check(
            fixed["gate"] == GATES == d["gate"] and fixed["version"] == d["version"],
            "version or gates",
        )
        check(fixed["force_regulation"] == d["force_regulation"], "wrong control")
        grid = selection_grid()
        check(fixed["grid"] == list(map(asdict, grid)), "wrong selection conditions")
        candidates = fixed["candidates"]
        valid = {t["id"]: t["stroke"] for t in d["trials"] if t["passed"]}
        check(
            len(valid) == len(candidates)
            and valid == {c["id"]: c["stroke"] for c in candidates},
            "candidate pool",
        )
        check(
            candidates == sorted(candidates, key=lambda c: c["rank"], reverse=True),
            "candidate rank",
        )
        order = [c["id"] for c in candidates[:3]]
        check(results["order"] == order and fixed["max_bows"] == 3, "retry order")
        check(
            results["champion"] == fixed["champion"] == order[0]
            and valid[order[0]] == fixed["stroke"],
            "policy",
        )
        for group, rigs in panels().items():
            seqs = read(group)
            check(len(seqs) == len(rigs), group)
            for i, (seq, rig) in enumerate(zip(seqs, rigs, strict=True), 1):
                check(0 < len(seq) <= len(order), group)
                for k, row in enumerate(seq):
                    key = f"{group}{i:02d}_{k + 1}"
                    check_row(row, key, root)
                    check(row["trial"] == order[k] and row["rig"] == asdict(rig), key)
                    check(
                        (row["audio"]["passed"] or k + 1 == len(order))
                        == (k + 1 == len(seq)),
                        key,
                    )
            stats = results["panels"][group]
            check(
                stats["total"] == len(seqs) and stats["bows"] == sum(map(len, seqs)),
                group,
            )
            check(stats["passed"] == sum(s[0]["audio"]["passed"] for s in seqs), group)
            check(
                stats["within_budget"] == sum(s[-1]["audio"]["passed"] for s in seqs),
                group,
            )
    print(f"{len(seen)} recordings and traces OK. Frozen trial {leader}.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--robust", action="store_true")
    audit(**vars(p.parse_args()))
