"""Learn a common stroke library in parallel randomized MuJoCo worlds."""

import argparse
import json
import multiprocessing as mp
from dataclasses import asdict
from pathlib import Path

from monobow.adapt import FORMAT, calibrate, candidates, proposal, tune
from monobow.conditions import World, acquire
from monobow.explore import length
from monobow.listener import GATES
from monobow.memory import SkillBank, context
from monobow.ode import score, verify_contacts
from monobow.rehearsal import measure
from monobow.seek import Skill
from monobow.solo import read_score
from monobow.train import write


def learner(pipe, seed, source):
    try:
        bank = SkillBank.learn(source)
        rig, _ = acquire(World.draw(seed), Skill(**source["pickup"]["skill"]))
        tuning = calibrate(rig, bank)
        pipe.send(tuning)
        forks = []
        while True:
            message = pipe.recv()
            if message is None:
                return
            if isinstance(message, int):
                rig = forks[message]
                forks = []
                continue
            b, n = message
            candidate = rig.fork()
            action = tune(b, n, tuning, bank.data["stations"])
            row, _, trace = measure(candidate, action, n, bank, balanced=True)
            verify_contacts(trace, [action], all_strings=False)
            if abs(candidate.x) > rig.travel_limit + 1e-7:
                raise RuntimeError("Invalid travel")
            forks.append(candidate)
            pipe.send(row)
    except EOFError:
        return
    except Exception as ex:
        pipe.send(ex)
    finally:
        pipe.close()


def read_all(peers):
    rows = []
    for pipe in peers:
        value = pipe.recv()
        if isinstance(value, Exception):
            raise value
        rows.append(value)
    return rows


def fit(source, prior, peers, limit, log):
    bank = SkillBank.learn(source)
    notes = read_score(score()[0])
    defaults = bank.plan(notes, 0.179)
    recital = [r for r in source["rows"] if r["run"]]
    if (
        prior["gate"] != GATES
        or source["score"]["bars"] != score()[0]["bars"]
        or not prior["cases"]
    ):
        raise ValueError("Wrong training evidence")
    evidence = [x["direct"] for x in prior["cases"] if x["direct"]["completed"]]
    if any(len(x["signals"]) != len(notes) for x in evidence) or not evidence:
        raise ValueError("Expected whole takes")

    def observations(i):
        return (
            [(x["failed"].get(str(i + 1), "ok"), x["signals"][i]) for x in evidence]
            if i < len(notes)
            else []
        )

    previous = None
    x = 0.0
    entries = []
    for i, (note, root, ref) in enumerate(zip(notes, defaults, recital, strict=True)):
        if asdict(root) != ref["bow"]:
            raise ValueError("Misaligned skill library")

        def ask(b, n=note):
            for pipe in peers:
                pipe.send((b, n))
            return read_all(peers)

        proposed, label = proposal(
            root, ref["audio"], observations(i), observations(i + 1)
        )
        actions, winner = candidates(root, proposed, label, ask, limit)
        best = actions[winner]
        for pipe in peers:
            pipe.send(winner)
        passed = sum(r["passed"] for r in best["rows"])
        entry = dict(
            hz=note.hz,
            reference=asdict(root),
            incoming=context(x, previous),
            bow=best["bow"],
            passed=passed,
        )
        entries.append(entry)
        log.append(dict(trials=actions, selected=winner))
        print(i + 1, note.name, passed, len(actions), best["rule"], flush=True)
        x += root.direction * root.stroke.speed * length(root)
        previous = root
    return dict(
        format=FORMAT,
        gate=GATES,
        entries=sorted(entries, key=lambda r: json.dumps(r, sort_keys=True)),
    )


def train(seeds, limit, out):
    if not seeds or len(set(seeds)) != len(seeds) or not 1 <= limit <= 32:
        raise ValueError("Expected distinct training environments and a bounded search")
    source = json.loads(Path("evidence/recital.json").read_text())
    prior = json.loads(Path("evidence/field.json").read_text())
    ctx = mp.get_context("spawn")
    peers = []
    active = []
    report = dict(
        training=seeds,
        prior=[c["world"]["seed"] for c in prior["cases"]],
        limit=limit,
        history=[],
    )
    out.mkdir(parents=True, exist_ok=False)
    try:
        for seed in seeds:
            parent, child = ctx.Pipe()
            proc = ctx.Process(target=learner, args=(child, seed, source))
            proc.start()
            child.close()
            active.append(proc)
            peers.append(parent)
        report["probes"] = read_all(peers)
        print(
            "calibration",
            [
                [round(m["cents"], 2) if m["used"] else None for m in q]
                for q in report["probes"]
            ],
            flush=True,
        )
        profile = fit(source, prior, peers, limit, report["history"])
        profile["development"] = sorted(set(report["training"] + report["prior"]))
        write(out / "profile.json", profile)
    finally:
        for pipe in peers:
            pipe.close()
        for worker in active:
            worker.join()
        write(out / "development.json", report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seeds", nargs="+", type=int, default=[53002, 53011, 53019])
    p.add_argument("--limit", type=int, default=7)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    train(a.seeds, a.limit, a.out)
