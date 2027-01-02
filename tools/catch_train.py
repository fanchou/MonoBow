"""Develop pressure responses from a causal 200 ms cue and its two successors."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from monobow.catch import eligible
from monobow.listener import GATES
from monobow.phrase import safe, state
from monobow.string import SR
from monobow.sustain import PULSES
from tools.field_audit import boundary
from tools.fundamental_fit import NOTES, sha, store
from tools.launch_followup import bind, branch, prepare
from tools.launch_train import play


def simulate(i, rig, player, observer, bank, b, plan, code, reference, wave, cue):
    arm, actor = branch(rig, player, observer)
    seen = []

    def decision(record):
        seen.append(record)
        return code

    arm.traction.decay = decision
    results = []
    for j in range(i, i + 3):
        if j > i:
            actor.path(b, arm.x)
            b, _ = actor.choose(NOTES[j : j + 3], plan[j : j + 3])
        try:
            row, sound, q = play(arm, b, NOTES[j], bank)
        except (ValueError, RuntimeError) as e:
            return dict(error=str(e), results=results)
        if j == i:
            stop = 200 * SR // 1000
            if seen != [cue] or not np.array_equal(wave[:stop], sound[:stop]):
                raise ValueError("Changed observation before the action")
            if not any(
                e["kind"] == "decay" and e["ms"] == 200 and e["code"] == code
                for e in row["events"]
            ):
                raise ValueError("No recorded intervention")
            bind(arm, actor, observer)
        q["end"] = arm.x
        results.append(q)
        if not safe(q["signals"]) or (
            str(j + 1) not in reference["failed"] and not row["passed"]
        ):
            return dict(error="regression", results=results)
        actor.observe(row)
    return dict(results=results)


def collect(case, *, root, model, mode):
    ref = case[mode]
    seed = case["seed"]
    dest = root / f"{seed}.json"
    if not ref["completed"]:
        store(dest, dict(seed=seed, rejection=ref["error"]))
        return seed, 0
    rig, bank, plan, agent, observer = prepare(seed, model)
    last = None
    data = []
    targets = []
    pcm = hashlib.sha256()
    checks = 0
    for i, n in enumerate(NOTES):
        agent.path(last, rig.x)
        b, _ = agent.choose(NOTES[i : i + 3], plan[i : i + 3])
        start = (
            rig.fork()
            if 3 <= i <= len(NOTES) - 3 and n.duration >= 1 and b.angle != 0.36
            else None
        )
        row, wave, base = play(rig, b, n, bank)
        pcm.update(wave.tobytes())
        item = dict(base=base)
        if (
            row["passed"] != (str(i + 1) not in ref["failed"])
            or ref["early"][i]["low"] != base["low"]
        ):
            raise ValueError("Parent outcomes changed")
        cues = rig.monitor.checks
        cue = cues[0] if cues else None
        if (
            start is not None
            and eligible(cue, agent.history)
            and not observer.choose(cue, agent.history)
        ):
            incoming = boundary(start)
            prefix = hashlib.sha256(wave[: 200 * SR // 1000].tobytes()).hexdigest()
            item.update(
                cue=cue,
                history=state(agent.history),
                entry=incoming,
                prefix=prefix,
                trials=[],
            )
            checks += 1
            for code in range(1, len(PULSES) + 1):
                t = simulate(
                    i, start, agent, observer, bank, b, plan, code, ref, wave, cue
                )
                item["trials"].append(dict(code=code, **t))
            if incoming != boundary(start):
                raise ValueError("Changed starting point")
            print(seed, i + 1, len(item["trials"]), flush=True)
        data.append(item)
        targets.append(rig.x)
        agent.observe(row)
        last = b
    rig.joint_report()
    if pcm.hexdigest() != ref["pcm"]:
        raise ValueError("Parent audio changed")
    for i, item in enumerate(data):
        for trial in item.get("trials", []):
            for j, q in enumerate(trial["results"], i):
                if abs(q.pop("end") - targets[j]) > 1e-9:
                    raise ValueError("Changed integrated travel")
    store(dest, dict(seed=seed, policy=sha(model), pcm=pcm.hexdigest(), rows=data))
    return seed, checks


def run(root, jobs, report, model, mode):
    root.mkdir(parents=True, exist_ok=False)
    data = json.loads(report.read_bytes())
    if data["gate"] != GATES or data["frozen"][mode]["policy"] != sha(model):
        raise ValueError("Incorrect prior policy")
    task = partial(collect, root=root, model=model, mode=mode)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for result in pool.map(task, data["cases"]):
            print("complete", result, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument(
        "--mode", choices=["continuation", "response"], default="continuation"
    )
    args = p.parse_args()
    prefix = Path("evidence") / args.mode
    run(
        args.root,
        args.jobs,
        Path(str(prefix) + "-evaluation.json"),
        Path(str(prefix) + "-policy.json"),
        args.mode,
    )
