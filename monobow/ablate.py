"""Compare regulation on/off while holding the learned stroke fixed."""

import argparse
import json
from pathlib import Path

from .listener import GATES, listen
from .physics import Stroke, play
from .train import blind_set, held_out, write


def ablate(policy, out):
    frozen = json.loads(policy.read_text(encoding="utf8"))
    if frozen["gate"] != GATES:
        raise ValueError("different audio gate")
    s = Stroke(**frozen["stroke"])
    rows = []
    for name, rigs in [("test", held_out()), ("blind", blind_set())]:
        for regulate in [False, True]:
            scores = [listen(play(s, r, regulate=regulate)[0])[0] for r in rigs]
            passes = sum(m["passed"] for m in scores)
            print(name, regulate, passes, len(scores), flush=True)
            rows.append(
                {"set": name, "regulate": regulate, "passes": passes, "audio": scores}
            )
    write(out, {"stroke": frozen["stroke"], "results": rows})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("policy", type=Path)
    p.add_argument("--out", type=Path, default=Path("ablation.json"))
    ablate(**vars(p.parse_args()))
