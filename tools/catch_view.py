"""Listen to the before and after tracks at the first new pressure correction."""

import argparse
import json
from pathlib import Path

from monobow.catch import recovering
from monobow.sustain import PULSES
from tools.catch_report import REPORT, verify
from tools.continuation_view import groups
from tools.launch_view import viewer

NAMES = {"response": "反馈选弓", "catch": "提前纠偏"}


def comparison_groups(root, audio):
    data = json.loads(REPORT.read_bytes())
    verify(data)
    result = groups(root, data, tuple(NAMES), NAMES, audio, "XVIII")
    result[0].update(
        proximity=data["pulse_proximity"],
        pulses=list(PULSES),
        pulse_effects=data["catch_effects"],
    )
    for c in result[0]["cases"]:
        for mode in NAMES:
            for r in c[mode].get("probes_200", []):
                r["rising"] = recovering(r["cue"])
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--html", type=Path, required=True)
    args = p.parse_args()
    audio = {}
    viewer(args.html, comparison_groups(args.root, audio), audio)
