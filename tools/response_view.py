"""Make the latest parent comparison the default in the offline listening page."""

import argparse
import json
from pathlib import Path

from tools.continuation_view import groups
from tools.launch_view import viewer
from tools.response_report import REPORT, verify

NAMES = {
    "control": "延迟调压",
    "continuation": "连续三音保护",
    "response": "按反馈选弓法",
}


def comparison_groups(root, audio):
    data = json.loads(REPORT.read_bytes())
    verify(data)
    a, b, c = groups(root, data, tuple(NAMES), NAMES, audio, "XVII")
    b["proximity"] = data["proximity"]
    return [a, c, b]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--html", type=Path, required=True)
    args = p.parse_args()
    audio = {}
    viewer(args.html, comparison_groups(args.root, audio), audio)
