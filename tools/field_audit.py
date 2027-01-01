"""Paired, uninterrupted full-score trials on independent randomized rigs."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import partial
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.conditions import TestBow, World, acquire
from monobow.explore import place
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.ode import audit, score, verify_contacts
from monobow.physics import HZ
from monobow.rehearsal import consolidate, measure, rehearse
from monobow.seek import Skill
from monobow.solo import read_score
from monobow.string import SR
from monobow.train import write
from monobow.transfer import gesture
from tools.pad_audit import joint_audit


class CheckedBow(TestBow):
    """Audit the actual hinges at each substep, including the pickup."""

    def setup(self):
        self.poses = np.empty((4000, self.m.nq))
        self.cursor = self.verified = 0
        self.min_margin = np.inf
        super().setup()

    def inspect(self, row, wrench):
        support = super().inspect(row, wrench)
        self.poses[self.cursor] = self.d.qpos
        self.cursor += 1
        if self.cursor == len(self.poses):
            self.flush_poses()
        return support

    def flush_poses(self):
        if self.cursor:
            a = joint_audit(self, self.poses[: self.cursor])
            self.min_margin = min(self.min_margin, a["min_limit_margin_deg"])
            self.verified += self.cursor
            self.cursor = 0

    def joint_report(self):
        self.flush_poses()
        if self.verified != self.prepare_steps + self.count:
            raise RuntimeError("Incomplete hinge audit")
        return dict(
            hinges=44, steps=self.verified, min_limit_margin_deg=self.min_margin
        )


def run(
    seed,
    *,
    lesson,
    out,
    mode="direct",
    memory=None,
    limit=32,
    nominal=False,
    contrast=False,
):
    source = json.loads(lesson.read_text())
    sheet = score()[0]
    notes = read_score(sheet)
    if (
        not source["passed"]
        or source["score"]["bars"] != sheet["bars"]
        or source["gate"] != GATES
    ):
        raise ValueError("Expected a certified source with identical gates and score")
    plan = []
    world = World.nominal(seed) if nominal else World.draw(seed)
    rows = []
    report = dict(world=asdict(world), rows=rows, passed=False)
    waves = []
    bank = None
    report["mode"] = mode
    if mode == "direct":
        plan = [gesture(r["bow"]) for r in source["rows"] if r["run"]]
    else:
        bank = (
            SkillBank(json.loads(memory.read_text()))
            if memory
            else SkillBank.learn(source)
        )
    try:
        rig, failures = acquire(
            world,
            Skill(**source["pickup"]["skill"]),
            factory=CheckedBow if mode in ("guarded", "retained") else TestBow,
        )
        report.update(
            pickup=dict(
                attempts=1 + len(failures),
                steps=rig.prepare_steps,
                views=rig.found.views,
                mass_kg=float(rig.mass),
                com=rig.com.tolist(),
                drift_mm=1000 * rig.air_drift,
                lowest_N=float(rig.air_min),
            )
        )
        if mode == "learn":
            log = []
            report["practice"] = log
            plan = rehearse(rig, notes, bank, limit, log)
            rig, failures = acquire(
                world, Skill(**source["pickup"]["skill"]), factory=CheckedBow
            )
        elif mode != "retained" and bank is not None:
            plan = bank.plan(notes, rig.travel_limit)
        trace = np.empty((sum(round(HZ * n.duration) for n in notes), rig.columns))
        pos = 0
        if mode != "retained" and len(plan) != len(notes):
            raise ValueError("Expected one action per score event")
        for i, note in enumerate(notes):
            if mode == "retained":
                options = bank.rank(
                    note, rig.x, plan[-1] if plan else None, rig.travel_limit
                )
                if not options:
                    raise ValueError(f"No skills for {note.name}")
                plan.append(options[0])
            if mode == "guarded":
                plan[i] = place(plan[i], rig.x, rig.travel_limit)
            action = plan[i]
            # Use only a separate, pre-stroke fork for the control trial.
            # The performance never reads or advances from the fork.
            shadow = rig.fork() if contrast else None
            row, audio, block = measure(
                rig,
                action,
                note,
                bank if mode in ("feedback", "learn", "retained", "guarded") else None,
                recatch=mode == "feedback",
                balanced=mode == "guarded",
            )
            if shadow is not None and row.get("events"):
                try:
                    no_feedback, _, checks = measure(shadow, action, note)
                    verify_contacts(checks, [action], all_strings=False)
                    shadow.flush_poses()
                    row["without_feedback"] = no_feedback
                except (ValueError, RuntimeError) as exc:
                    row["without_feedback"] = dict(error=str(exc), passed=False)
            if mode in ("guarded", "retained", "learn"):
                if abs(rig.x) > rig.travel_limit + 1e-7:
                    raise RuntimeError("Correction exceeded the arm travel budget")
                row["x_end"] = rig.x
                row["bow"] = asdict(action)
            rows.append(row)
            waves.append(audio)
            trace[pos : pos + len(block)] = block
            pos += len(block)
            if len(rows) % 20 == 0:
                print(seed, len(rows), sum(r["passed"] for r in rows), flush=True)
        if pos != len(trace):
            raise RuntimeError("Missing trajectory samples")
        recording = np.concatenate(waves)
        if abs(rig.d.time - len(recording) / SR) > 1e-5:
            raise RuntimeError("Clock discontinuity")
        path = out / f"{seed}.wav"
        wavfile.write(path, SR, recording)
        if audit(path, notes) != [r["audio"] for r in rows]:
            raise RuntimeError("PCM mismatch")
        report.update(
            pcm=hashlib.sha256(recording.tobytes()).hexdigest(),
            steps=rig.count,
            peak_overlap_m=rig.peak,
        )
        if isinstance(rig, CheckedBow):
            report["joints"] = rig.joint_report()
        verify_contacts(trace, plan, all_strings=True)
        safety = rig.audit_hand(trace, plan)
        report.update(
            peak_bow_N=safety["arm_safety"]["peak_bow_N"],
            passed=all(r["passed"] for r in rows),
        )
        if mode == "learn" and report["passed"]:
            consolidate(bank, notes, log, rows)
            bank.save(out / f"{seed}-skills.json")
    except (RuntimeError, ValueError) as e:
        report["passed"] = False
        report["error"] = str(e)
    write(out / f"{seed}.json", report)
    return seed, len(rows), sum(r["passed"] for r in rows), report.get("error")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lesson", type=Path, default=Path("evidence/recital.json"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--first", type=int, default=53000)
    p.add_argument("--count", type=int, default=30)
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument(
        "--mode",
        choices=("direct", "recall", "feedback", "guarded", "learn", "retained"),
        default="direct",
    )
    p.add_argument("--memory", type=Path)
    p.add_argument(
        "--nominal",
        action="store_true",
        help="Vary only rack pose, with original string and bow properties",
    )
    p.add_argument(
        "--contrast",
        action="store_true",
        help="For each intervention re-run one isolated note without feedback",
    )
    p.add_argument("--limit", type=int, default=32)
    a = p.parse_args()
    if a.contrast and a.mode != "retained":
        p.error("Use contrast with retained mode")
    if a.jobs < 1:
        p.error("Expected at least one worker")
    if a.mode == "retained" and not a.memory:
        p.error("Retained play requires a saved skill bank")
    if a.memory and a.mode == "direct":
        p.error("Direct baseline cannot consume a skill bank")
    if a.limit < 1 or a.limit > 32:
        p.error("Expected 1 to 32 trials")
    if a.count < 1 or a.first < 0 or a.first + a.count > 2**32:
        p.error("Expected a nonempty range of 32-bit unsigned seeds")
    a.out.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        for result in pool.map(
            partial(
                run,
                lesson=a.lesson,
                out=a.out,
                mode=a.mode,
                memory=a.memory,
                limit=a.limit,
                nominal=a.nominal,
                contrast=a.contrast,
            ),
            range(a.first, a.first + a.count),
        ):
            print("complete", *result, flush=True)


if __name__ == "__main__":
    main()
