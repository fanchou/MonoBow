"""Fit a conditional transfer policy exclusively from archived paired performances."""

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from monobow.adapt import retrieve
from monobow.explore import length
from monobow.listener import GATES
from monobow.memory import SkillBank, context
from monobow.selective import FORMAT, measurements, retrieve_policy
from monobow.train import write
from tools.field_report import NOTES


def trial(c, i, b):
    raw, regular, final = (c[m] for m in ("uncalibrated", "adapt", "refine"))
    if not final["passed"] or any(not t["completed"] for t in (regular, raw)):
        raise ValueError("Expected paired observations and a certified teacher")
    key = str(i + 1)
    ref = regular["motions"][i]
    learned = final["motions"][i]
    lane = ref[4]
    probe = c["probes"][lane]
    if (
        ref[1:] != raw["motions"][i][1:]
        or round(b.stroke.load, 4) != ref[1]
        or b.angle != probe["angle"]
        or b.finger != ref[5]
    ):
        raise ValueError("Gesture and observation differ")
    same = learned[4:] == ref[4:]
    changed = learned[1] != ref[1]
    pressure = same and changed and learned[2:4] == ref[2:4]
    reason = final["strategies"][i]
    bridge = same and reason == "reduce roll acceleration" and learned[3] != ref[3]
    return dict(
        raw=raw["failed"].get(key, "ok"),
        cal=regular["failed"].get(key, "ok"),
        probe=measurements(probe),
        moved=raw["motions"][i][0] != ref[0],
        repair=learned[1] if pressure else None,
        bridge=learned[3] / 1000 if bridge else None,
    )


def fit(original, pairs, source):
    template = json.loads(original)
    history = json.loads(pairs)
    cases = history["cases"]
    development = set(template["development"])
    seeds = {c["world"]["seed"] for c in cases}
    if (
        not cases
        or len(seeds) != len(cases)
        or seeds & development
        or history["profile_sha256"] != hashlib.sha256(original).hexdigest()
        or history["gate"] != GATES
        or history["scheduled"] != len(cases)
    ):
        raise ValueError("Inconsistent paired training evidence")
    bank = SkillBank.learn(source)
    shared = retrieve(template, NOTES, bank, 0.179)
    x = 0.0
    previous = None
    entries = []
    for i, (n, b) in enumerate(zip(NOTES, shared, strict=True)):
        observations = [trial(c, i, b) for c in cases]
        entries.append(
            dict(
                hz=n.hz,
                bow=asdict(b),
                mm=round(x * 1000),
                incoming=context(x, previous),
                observations=observations,
            )
        )
        previous = b
        x += b.direction * b.stroke.speed * length(b)
    result = dict(
        format=FORMAT,
        gate=GATES,
        development=sorted(seeds | development),
        profile_sha256=history["profile_sha256"],
        pairs_sha256=hashlib.sha256(pairs).hexdigest(),
        entries=sorted(entries, key=lambda r: json.dumps(r, sort_keys=True)),
    )
    retrieve_policy(result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    base = Path("evidence")
    write(
        a.out,
        fit(
            (base / "adaptation-profile.json").read_bytes(),
            (base / "adaptation.json").read_bytes(),
            json.loads((base / "recital.json").read_text()),
        ),
    )
