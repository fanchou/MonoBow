"""Create one offline listening page for two or three matching controllers."""

import argparse
import json
from pathlib import Path

from tools.adaptation_report import verified_wav
from tools.continuation_report import REPORT, comparison, verify
from tools.launch_view import batch, viewer

NAMES = {"control": "延迟调压", "launch": "自适应起弓", "continuation": "连续三音保护"}


def groups(root, data, modes, names, audio, label):
    if len(modes) not in (2, 3) or len(set(modes)) != len(modes):
        raise ValueError("A listening trial requires two or three distinct policies")
    for c in data["cases"]:
        for mode in modes:
            row = c[mode]
            if row["completed"]:
                wav = root / mode / f"{c['seed']}.wav"
                verified_wav(wav, row["pcm"])
                audio[row["pcm"]] = wav
    result = []
    pairs = [(modes[0], modes[1])]
    if len(modes) == 3:
        pairs.extend([(modes[1], modes[2]), (modes[0], modes[2])])
    for a, b in pairs:
        pair = (a, b)
        result.append(
            dict(
                label=f"{label} · {names[a]} → {names[b]}",
                names=[names[a], names[b]],
                modes=pair,
                cases=comparison(data["cases"], pair),
                notes=data["notes"],
                totals=data["totals"]["-".join(pair)],
            )
        )
    return result


def comparison_groups(root, audio):
    data = json.loads(REPORT.read_bytes())
    verify(data)
    return groups(root, data, tuple(NAMES), NAMES, audio, "XVI")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--html", type=Path, required=True)
    p.add_argument("--prior", type=Path)
    a = p.parse_args()
    audio = {}
    earlier = [batch(a.prior, audio)] if a.prior else []
    viewer(a.html, earlier + comparison_groups(a.root, audio), audio)
