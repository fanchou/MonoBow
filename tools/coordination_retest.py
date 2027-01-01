"""Verify a post-hoc retest without adding it to the independent evaluation."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.adapt import retrieve
from monobow.debut import propose
from monobow.memory import SkillBank
from monobow.resonance import load_rules
from monobow.selective import select
from monobow.stand import clearance
from monobow.string import SR
from monobow.traction import Policy, prepare_crossings
from tools.coordination_report import Verification
from tools.debut_report import BASE, NOTES, policies
from tools.selection_report import verify_take
from tools.traction_fit import FROZEN, POLICY
from tools.traction_report import command_check


def verify(initial, retest):
    paths = [initial / "control/64001.json", retest / "retest/64001.json"]
    control, data = [json.loads(p.read_bytes()) for p in paths]
    files, hashes = policies(True)
    verification = Verification(True)
    hashes["coordination_sha256"] = verification.digest
    for key, path in (("phrase", POLICY), ("traction", FROZEN)):
        hashes[key + "_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    if (
        not data.get("settle")
        or not data.get("protect")
        or not data.get("supplemental")
        or data["world"]["seed"] != 64001
        or any(data[k] != h for k, h in hashes.items())
        or any(
            data[k] != control[k]
            for k in (
                "world",
                "pickup",
                "scan",
                "postures",
                "probes",
                "decisions",
                "changes",
            )
        )
        or len(data["probes"]) != 4
        or "practice" in data
    ):
        raise ValueError("Protocol mismatch")
    bank = SkillBank.learn(json.loads((BASE / "recital.json").read_bytes()))
    shared = retrieve(files["profile"], NOTES, bank, 0.179)
    plan, _, decisions = select(
        files["policy"], shared, NOTES, data["probes"], bank.data["stations"]
    )
    plan, changes = propose(files["debut"], NOTES, plan)
    scan = data["scan"]
    plan, poses = clearance(np.array(scan["target"]), scan["yaw"], plan, 0.24)
    if (
        poses != data["postures"]
        or changes != data["changes"]
        or decisions != data["decisions"]
    ):
        raise ValueError("Planning mismatch")
    rows = data["rows"]
    rule = Policy(json.loads(FROZEN.read_bytes()), conservative=True)
    expected, history = verification.replay(
        rows, prepare_crossings(plan), json.loads(POLICY.read_bytes())
    )
    t = verify_take(data, paths[1], expected, [], bank)
    pcm = wavfile.read(paths[1].with_suffix(".wav"))[1]
    pos = 0
    for note, row in zip(NOTES, rows, strict=True):
        end = pos + round(note.duration * SR)
        command_check(pcm[pos:end], row, note, bank, load_rules(files["tone"]), rule)
        pos = end
    print(
        json.dumps(
            dict(
                source="supplemental_only",
                seed=64001,
                accepted=t["accepted"],
                unloaded=t["unloaded"],
                failed=t["failed"],
                links=history["links"],
                pcm=t["pcm"],
                note79_passed=rows[78]["passed"],
                note79_minimum_N=rows[78]["load_N"],
                pair=verification.check_pair(paths, [control, data]),
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    verify(*map(Path, sys.argv[1:]))
