"""Run a frozen stroke in a new environment without invoking the learner."""

import argparse
import json
from pathlib import Path

from .listener import GATES
from .physics import TENSION, Rig, Stroke
from .train import record, write


def evaluate(policy, out, height_um=0, mu=0.77, tension=TENSION, ripple=0):
    frozen = json.loads(policy.read_text(encoding="utf8"))
    if frozen["gate"] != GATES:
        raise ValueError("Listener thresholds do not match the frozen experiment")
    stroke = Stroke(**frozen["stroke"])
    rig = Rig(height_um / 1e6, mu, tension, ripple)
    out.mkdir(parents=True, exist_ok=False)
    row = record(
        out, "replay", stroke, rig, regulate=frozen.get("force_regulation", True)
    )
    write(out / "result.json", row)
    print(json.dumps(row["audio"], indent=2))
    return row


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("policy", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--height-um", type=float, default=0)
    p.add_argument("--mu", type=float, default=0.77)
    p.add_argument("--tension", type=float, default=TENSION)
    p.add_argument("--ripple", type=float, default=0)
    evaluate(**vars(p.parse_args()))
