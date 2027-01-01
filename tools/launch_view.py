"""Pack offline A/B listening copies after verifying each original recording."""

import argparse
import base64
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from monobow.listener import GATES
from tools.adaptation_report import render, verified_wav
from tools.decay_trial import CONFIRM
from tools.fundamental_fit import sha
from tools.launch_fit import MODEL
from tools.launch_report import REPORT, totals
from tools.launch_trial import BLOCK, MODES


def encode(item):
    digest, path = item
    with tempfile.TemporaryDirectory() as temp:
        # Keep the encoder's delay metadata to align short A/B excerpts.
        target = Path(temp) / "listen.mp3"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(path),
                "-map_metadata",
                "-1",
                "-codec:a",
                "libmp3lame",
                "-b:a",
                "64k",
                str(target),
            ],
            check=True,
        )
        return digest, base64.b64encode(target.read_bytes()).decode("ascii")


def pack(root, report, models, block, modes, audio):
    data = json.loads(report.read_bytes())
    if (
        data["gate"] != GATES
        or data["policy"] != sha(models[1])
        or data["control"] != sha(models[0])
        or tuple(c["seed"] for c in data["cases"]) != block
        or data["totals"] != totals(data["cases"], modes)
    ):
        raise ValueError("Report mismatch")
    for case in data["cases"]:
        for mode in modes:
            row = case[mode]
            if row["completed"]:
                path = root / mode / f"{case['seed']}.wav"
                verified_wav(path, row["pcm"])
                audio[row["pcm"]] = path
    return dict(
        cases=data["cases"], totals=data["totals"], notes=data["notes"], modes=modes
    )


def viewer(html, groups, audio):
    with ThreadPoolExecutor(max_workers=4) as pool:
        clips = dict(pool.map(encode, audio.items()))
    render(groups, html, page="launch.html", extra=clips)
    print(len(groups), len(clips), html.stat().st_size)


def batch(root, audio):
    data = pack(root, REPORT, (CONFIRM, MODEL), BLOCK, MODES, audio)
    return dict(data, label="XV · 起弓与换弦", names=["延迟调压", "自适应起弓"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--html", type=Path, required=True)
    a = p.parse_args()
    clips = {}
    viewer(a.html, [batch(a.root, clips)], clips)
