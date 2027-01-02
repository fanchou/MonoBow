"""Contrast retaining single recoveries with requiring independent replications."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from monobow.launch import route
from monobow.listener import GATES
from tools.continuation_report import REPORT as PRIOR
from tools.continuation_report import verify
from tools.fundamental_fit import NOTES, sha, store
from tools.fundamental_report import runs
from tools.response_check import REPORT, check, recorded, summary

FORMAT = "monobow.response-selection/1"


def replicated(draft, groups):
    """Count distinct worlds, even when one physical gesture occurs more than once."""
    ledger = {route(r[0]["previous"], r[0]["score"]): r for r in groups}
    response = draft["response"]
    keep = []
    for g in response["groups"]:
        rows = ledger[route(g["previous"], g["score"])]
        support = []
        for spec in g["options"]:
            counts = Counter(r["seed"] for r in rows if r["labels"][tuple(spec)][0])
            if sum(counts.values()) != g["wins"]:
                raise ValueError("Different number of direct recoveries")
            support.append(len(counts))
        if min(support) >= 2:
            keep.append(g)
    return dict(draft, response=dict(response, groups=keep))


def priority(name, totals):
    """Order full development replays without letting net wins hide losses."""
    return (
        len(totals["lost_perfect"]),
        totals["regressed"],
        totals["new_isolated"],
        -totals["perfect"][1],
        -totals["accepted"][1],
        totals["low"][1],
        name != "replicated",
    )


def validate(data, model, cases):
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "policy.json"
        store(path, model)
        digest = sha(path)
    if (
        data["format"] != "monobow.development-replay/1"
        or data["prior"] != sha(PRIOR)
        or data["gate"] != GATES
        or data["policy"] != digest
        or data["totals"] != summary(data["cases"])
    ):
        raise ValueError("Unmatched development replay")
    for item, case in zip(data["cases"], cases, strict=True):
        ref = case["continuation"]
        if item["seed"] != case["seed"] or item["seed"] not in model["development"]:
            raise ValueError("Incorrect development partition")
        if not ref["completed"]:
            if item != dict(seed=case["seed"], rejection=ref["error"]):
                raise ValueError("Missing acquisition failure")
            continue
        old = set(map(int, ref["failed"]))
        failed = set(item["failed"])
        isolated = set(
            runs([i not in failed for i in range(1, len(NOTES) + 1)])["isolated"]
        )
        if (
            item["parent_pcm"] != ref["pcm"]
            or len(bytes.fromhex(item["pcm"])) != 32
            or item["before"] != ref["accepted"]
            or item["after"] != len(NOTES) - len(failed)
            or item["failed"] != sorted(failed)
            or not failed.issubset(range(1, len(NOTES) + 1))
            or item["change"]["recovered"] != sorted(old - failed)
            or item["change"]["regressed"] != sorted(failed - old)
            or item["change"]["new_isolated"] != sorted(isolated - old)
            or item["change"]["separated"]
            != sorted((isolated & old) - set(ref["runs"]["isolated"]))
            or any(
                item[k][0] != sum(q[k] for q in ref["early"]) for k in ("low", "drop")
            )
        ):
            raise ValueError("Altered development comparison")


def choose(variants, experiments):
    if set(variants) != set(experiments) or set(variants) != {"all", "replicated"}:
        raise ValueError("Incomplete development pair")
    prior = json.loads(PRIOR.read_bytes())
    verify(prior)
    for name, model in variants.items():
        validate(experiments[name], model, prior["cases"])
    return min(variants, key=lambda k: priority(k, experiments[k]["totals"]))


def select(variants, data):
    name = choose(variants, data["experiments"])
    if data["format"] != FORMAT or name != data["selected"]:
        raise ValueError("Inconsistent development selection")
    return variants[name]


def build(root, jobs, *, reuse=False):
    from tools.response_fit import MODEL, candidates

    variants = candidates()
    cases = json.loads(PRIOR.read_bytes())["cases"]
    experiments = {}
    for name, model in variants.items():
        folder = root / name
        policy = folder / "policy.json"
        replay = folder / "replay.json"
        if reuse:
            if json.loads(policy.read_bytes()) != model:
                raise ValueError("Changed candidate")
            result = json.loads(replay.read_bytes())
            digest = sha(policy)
            rebuilt = [recorded(c, folder / "rows", digest) for c in cases]
            if result["cases"] != rebuilt:
                raise ValueError("Different saved development outcomes")
        else:
            folder.mkdir(parents=True, exist_ok=False)
            store(policy, model)
            result = check(cases, folder / "rows", jobs, model=policy)
            store(replay, result)
        print(name, result["totals"], flush=True)
        experiments[name] = result
    selected = choose(variants, experiments)
    ledger = dict(format=FORMAT, selected=selected, experiments=experiments)
    store(REPORT, ledger)
    store(MODEL, variants[selected])
    print("selected", selected, flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=16)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--train", type=Path)
    args = p.parse_args()
    if args.train:
        from tools.response_fit import BLOCK, TRAIN, save

        save(
            TRAIN, [json.loads((args.train / f"{s}.json").read_bytes()) for s in BLOCK]
        )
    build(args.root, args.jobs, reuse=args.reuse)


if __name__ == "__main__":
    main()
