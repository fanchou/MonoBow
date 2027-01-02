"""Full rolling development replay. Never enters any qualification counts."""

import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial

from monobow.listener import GATES
from monobow.phrase import safe
from tools.continuation_report import REPORT as PRIOR
from tools.decay_report import changes
from tools.fundamental_fit import BASE, NOTES, sha, store
from tools.fundamental_report import runs
from tools.launch_followup import prepare
from tools.launch_train import play

REPORT = BASE / "response-development.json"


def replay(
    case, root, *, model, parent="continuation", reason="response", observe=None
):
    seed = case["seed"]
    ref = case[parent]
    if not ref["completed"]:
        return dict(seed=seed, rejection=ref["error"])
    rig, bank, plan, player, _ = prepare(seed, model)
    previous = None
    audio = hashlib.sha256()
    notes = []
    actions = []
    for i, n in enumerate(NOTES):
        player.path(previous, rig.x)
        b, info = player.choose(NOTES[i : i + 3], plan[i : i + 3])
        launch = info.get("launch", {})
        if observe is None and launch.get("reason") == reason:
            actions.append(dict(note=i + 1, **launch))
        row, wave, result = play(rig, b, n, bank)
        if observe is not None:
            action = observe(rig.monitor.checks, player.history, row, wave)
            if action:
                actions.append(dict(note=i + 1, **action))
        if not safe(result["signals"]):
            raise ValueError(f"Unsafe development replay in {seed}, stroke {i + 1}")
        audio.update(wave.tobytes())
        player.observe(row)
        notes.append(result)
        previous = b
    joints = rig.joint_report()
    if joints["hinges"] != 44 or joints["min_limit_margin_deg"] <= 0:
        raise ValueError("Unsafe development replay")
    digest = audio.hexdigest()
    if not actions and digest != ref["pcm"]:
        raise ValueError("Unannounced development change")
    if root is not None:
        store(
            root / f"{seed}.json",
            dict(
                seed=seed,
                policy=sha(model),
                rows=notes,
                actions=actions,
                joints=joints,
                pcm=digest,
            ),
        )
    return metrics(seed, ref, notes, actions, digest)


def metrics(seed, ref, notes, actions, digest):
    good = [q["signals"][0] for q in notes]
    failures = [str(i + 1) for i, flag in enumerate(good) if not flag]
    result = dict(played=len(good), failed=failures, runs=runs(good))
    return dict(
        seed=seed,
        parent_pcm=ref["pcm"],
        pcm=digest,
        before=ref["accepted"],
        after=sum(good),
        actions=[q["note"] for q in actions],
        change=changes(ref, result),
        failed=list(map(int, failures)),
        **{
            k: [sum(q[k] for q in part) for part in (ref["early"], notes)]
            for k in ("low", "drop")
        },
    )


def recorded(case, root, digest, *, parent="continuation"):
    ref = case[parent]
    seed = case["seed"]
    if not ref["completed"]:
        return dict(seed=seed, rejection=ref["error"])
    take = json.loads((root / f"{seed}.json").read_bytes())
    joints = take["joints"]
    if (
        take["seed"] != seed
        or take["policy"] != digest
        or len(take["rows"]) != len(NOTES)
        or any(not safe(r["signals"]) for r in take["rows"])
        or joints["hinges"] != 44
        or joints["min_limit_margin_deg"] <= 0
        or (not take["actions"] and take["pcm"] != ref["pcm"])
    ):
        raise ValueError("Unmatched saved development performance")
    return metrics(seed, ref, take["rows"], take["actions"], take["pcm"])


def summary(rows):
    completed = [x for x in rows if "rejection" not in x]
    n = len(NOTES)
    return dict(
        scheduled=len(rows),
        played=len(completed),
        accepted=[sum(r[k] for r in completed) for k in ("before", "after")],
        perfect=[sum(r[k] == n for r in completed) for k in ("before", "after")],
        lost_perfect=[
            r["seed"] for r in completed if r["before"] == n and r["after"] < n
        ],
        actions=sum(len(r["actions"]) for r in completed),
        **{
            k: sum(len(r["change"][k]) for r in completed)
            for k in ("recovered", "regressed", "new_isolated")
        },
        **{
            k: [sum(r[k][i] for r in completed) for i in (0, 1)]
            for k in ("low", "drop")
        },
    )


def check(cases, root, jobs, *, model, prior=PRIOR, **kwargs):
    if root:
        root.mkdir(parents=True, exist_ok=False)
    digest = sha(model)
    task = partial(replay, root=root, model=model, **kwargs)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        rows = list(pool.map(task, cases))
    if sha(model) != digest:
        raise ValueError("Controller changed in development")
    return dict(
        format="monobow.development-replay/1",
        gate=GATES,
        prior=sha(prior),
        policy=digest,
        cases=rows,
        totals=summary(rows),
    )
