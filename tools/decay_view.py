"""Offline viewer: validate each original recording before compressing a playback copy."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from monobow.listener import GATES
from tools.adaptation_report import preview, render
from tools.decay_report import MODES, REPORT, SECOND
from tools.decay_trial import CONFIRM, MODEL, confirmation, roster
from tools.fundamental_fit import sha
from tools.recovery_fit import REVISED


def encode(item):
    key, path, digest = item
    return key, preview(path, digest)


def prepare(root, confirm, items, lookup):
    data = json.loads((SECOND if confirm else REPORT).read_bytes())
    if (
        data["gate"] != GATES
        or data["policy"] != sha(CONFIRM if confirm else MODEL)
        or data["control"] != sha(REVISED)
        or tuple(c["seed"] for c in data["cases"])
        != (confirmation if confirm else roster)()
    ):
        raise ValueError("Unmatched report")
    for c in data["cases"]:
        for mode in MODES:
            t = c[mode]
            if not t["completed"]:
                continue
            for k in (
                "decisions",
                "motions",
                "pressure",
                "diagnostics",
                "corrected_notes",
            ):
                t.pop(k)
            seed = c["seed"]
            path = root / mode / f"{seed}.wav"
            from tools.selection_report import verified_wav

            verified_wav(path, t["pcm"])
            lookup[f"{seed}/{mode}"] = t["pcm"]
            items[t["pcm"]] = path
    return data


def viewer(root, html, confirm=None):
    items, lookup = {}, {}
    data = prepare(root, False, items, lookup)
    if confirm:
        data["confirmation"] = prepare(confirm, True, items, lookup)
    data["lookup"] = lookup
    with ThreadPoolExecutor(max_workers=5) as pool:
        audio = dict(
            pool.map(encode, [(digest, path, digest) for digest, path in items.items()])
        )
    render(data, html, page="decay.html", extra=audio)
    print(len(lookup), len(audio), html.stat().st_size)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--html", type=Path, required=True)
    p.add_argument("--confirm", type=Path)
    a = p.parse_args()
    viewer(a.root, a.html, a.confirm)
