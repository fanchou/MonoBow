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

from monobow.adapt import calibrate, retrieve, tune
from monobow.conditions import TestBow, World, acquire
from monobow.debut import propose
from monobow.explore import place
from monobow.listener import GATES
from monobow.memory import SkillBank
from monobow.ode import audit, score, verify_contacts
from monobow.phrase import HORIZON, Phrase
from monobow.physics import HZ
from monobow.rehearsal import consolidate, measure, rehearse
from monobow.resonance import DECIDE_MS, load_rules
from monobow.seek import Skill
from monobow.selective import select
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


def isolated_control(shadow, action, note, bank, audio, block, x_end, path):
    """Measure the same note with the tone action disabled. Never feed the
    result back to the live rig, monitor, or skill bank."""
    shadow.tone_rules = None
    try:
        before, original, trace = measure(shadow, action, note, bank, balanced=True)
        verify_contacts(trace, [action], all_strings=False)
        shadow.flush_poses()
    except (RuntimeError, ValueError) as exc:
        return {"error": str(exc)}
    at = DECIDE_MS * SR // 1000
    if (
        not np.array_equal(original[:at], audio[:at])
        or not np.array_equal(trace[:DECIDE_MS], block[:DECIDE_MS])
        or abs(shadow.x - x_end) > 1e-9
    ):
        raise RuntimeError("Feedback changed the prefix or integrated travel")
    # Compare the measured contact with what the hand would have done
    # without this correction. All quantities here are audit-only.
    delta = block[DECIDE_MS:, :6] - trace[DECIDE_MS:, :6]
    wavfile.write(path, SR, original)
    return dict(
        row=before,
        pcm=hashlib.sha256(original.tobytes()).hexdigest(),
        prefix_sha256=hashlib.sha256(audio[:at].tobytes()).hexdigest(),
        shift_mm=float(1000 * np.mean(delta[110:170, 0])),
        speed_delta_mm_s=float(1000 * np.max(np.abs(delta[:, 5]))),
        force_delta_N=float(np.max(np.abs(delta[:, 4]))),
        travel_difference_mm=float(1000 * abs(shadow.x - x_end)),
    )


def boundary(rig):
    """Audit only. Never expose string buffers or simulator state to the learner."""

    def fingerprint(*parts):
        h = hashlib.sha256()
        for a in parts:
            h.update(np.ascontiguousarray(a, dtype="<f8").tobytes())
        return h.hexdigest()

    d = rig.d
    return dict(
        steps=rig.count,
        motion=fingerprint(
            d.qpos,
            d.qvel,
            d.qacc_warmstart,
            d.ctrl,
            rig.x,
            rig.velocity,
            rig.normals,
            rig.pressures,
        ),
        waves=fingerprint(
            rig.left, rig.right, rig.body.state, *(z for _, _, z in rig.body.modes)
        ),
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
    profile=None,
    policy=None,
    tone=None,
    track_vibrato=False,
    guard_tone=False,
    prepare_release=False,
    debut=None,
    clear_rack=False,
    swivel_limit=0.24,
    phrase=None,
    traction=None,
    settle=False,
    coordination=None,
    protect=False,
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
    if mode == "retained" and memory is not None and memory.is_dir():
        memory = memory / f"{seed}-skills.json"
    plan = []
    world = World.nominal(seed) if nominal else World.draw(seed)
    rows = []
    report = dict(world=asdict(world), rows=rows, passed=False)
    waves = []
    bank = None
    report["mode"] = mode
    if prepare_release:
        if mode != "resonant-refine" or not track_vibrato:
            raise ValueError("Release preparation requires the phase-aware follow-up")
        report["prepare_release"] = True
    if guard_tone:
        if mode != "resonant":
            raise ValueError("Grip veto is a separate first-take experiment")
        report["guard_tone"] = True
    if track_vibrato and mode != "resonant-refine":
        raise ValueError("Vibrato tracking is a separate rehearsal experiment")
    if track_vibrato:
        report["track_vibrato"] = True
    first_take = mode in ("debut", "debut-train")
    if clear_rack and mode != "debut":
        raise ValueError("Score clearance requires debut mode")
    if bool(debut) != first_take or (first_take and contrast):
        raise ValueError("Expected a matching debut policy without control forks")
    if first_take:
        report["guard_tone"] = guard_tone = True
        report["track_vibrato"] = track_vibrato = True
    resonant = first_take or mode in ("resonant", "resonant-refine")
    if bool(tone) != resonant:
        raise ValueError("Tone policy required only for resonance trials")
    selective = resonant or mode in ("selective", "selective-refine")
    if bool(policy) != selective:
        raise ValueError("Selection policy is required only for selective trials")
    reserves = None
    transfer = selective or mode in ("adapt", "refine", "uncalibrated")
    if transfer:
        contents = profile.read_bytes()
        library = json.loads(contents)
        if (
            seed in library["development"]
            or seed == source["pickup"].get("rack_seed")
            or nominal
            or memory
        ):
            raise ValueError(
                "Transfer tests require unseen randomized scenes and the original lesson"
            )
        report["profile_sha256"] = hashlib.sha256(contents).hexdigest()
        if selective:
            frozen = policy.read_bytes()
            selector = json.loads(frozen)
            if (
                selector["profile_sha256"] != report["profile_sha256"]
                or seed in selector["development"]
                or not set(library["development"]) <= set(selector["development"])
            ):
                raise ValueError("Incompatible policy or development scene")
            report["policy_sha256"] = hashlib.sha256(frozen).hexdigest()
    if resonant:
        preset = tone.read_bytes()
        controller = json.loads(preset)
        if (
            controller["policy_sha256"] != report["policy_sha256"]
            or seed in controller["development"]
            or not set(selector["development"]) <= set(controller["development"])
        ):
            raise ValueError(
                "Unseen scenes and the matching selection policy are required"
            )
        report["tone_sha256"] = hashlib.sha256(preset).hexdigest()
    if first_take:
        raw = debut.read_bytes()
        planner = json.loads(raw)
        if (
            planner["tone_sha256"] != report["tone_sha256"]
            or not set(controller["development"]) <= set(planner["development"])
            or (seed in planner["development"]) != (mode == "debut-train")
            or ("training_sha256" in planner) != (mode == "debut")
        ):
            raise ValueError("Wrong debut partition or policy")
        report["debut_sha256"] = hashlib.sha256(raw).hexdigest()
    player = None
    use_launch = False
    capture = None
    horizon = HORIZON
    if protect and not coordination:
        raise ValueError("Risk protection requires coordination")
    if coordination and not (
        settle and traction and phrase and clear_rack and mode == "debut"
    ):
        raise ValueError("Coordination requires the revised first-take controller")
    if settle and not traction:
        raise ValueError("The release revision requires traction")
    if traction is not None and phrase is None:
        raise ValueError("Traction requires continuous phrase feedback")
    if phrase is not None:
        if not clear_rack or mode != "debut":
            raise ValueError(
                "Phrase feedback requires a first take with scanned clearance"
            )
        contents = phrase.read_bytes()
        learned = json.loads(contents)
        if (
            seed in learned["development"]
            or not set(planner["development"]) <= set(learned["development"])
            or learned["debut_sha256"] != report["debut_sha256"]
        ):
            raise ValueError("Wrong phrase policy or development leakage")
        player = Phrase(learned)
        report["phrase_sha256"] = hashlib.sha256(contents).hexdigest()
        if traction is not None:
            from monobow.traction import Policy

            raw = traction.read_bytes()
            model = json.loads(raw)
            if (
                model["phrase_sha256"] != report["phrase_sha256"]
                or seed in model["development"]
                or not set(learned["development"]) <= set(model["development"])
            ):
                raise ValueError("Wrong traction policy or development leakage")
            if settle:
                report["settle"] = True
            capture = Policy(model, conservative=settle)
            report["traction_sha256"] = hashlib.sha256(raw).hexdigest()
            if coordination:
                from monobow.coordination import SPAN, Coordinator, GuardedCoordinator
                from monobow.fundamental import FORMAT as FUNDAMENTAL
                from monobow.fundamental import Fundamental

                blob = coordination.read_bytes()
                policy_data = json.loads(blob)
                if (
                    seed in policy_data["development"]
                    or not set(model["development"]) <= set(policy_data["development"])
                    or any(
                        policy_data[k] != report[k]
                        for k in ("phrase_sha256", "traction_sha256")
                    )
                ):
                    raise ValueError(
                        "Coordination policy mismatch or development leakage"
                    )
                if protect:
                    report["protect"] = True
                    if seed in (*range(64000, 64006), *range(65000, 65006)):
                        report["supplemental"] = True
                if policy_data["format"] == FUNDAMENTAL:
                    if protect:
                        raise ValueError("Cannot mix separate grip policies")
                    if "holds" in policy_data:
                        from monobow.reserve import Secured, recovery

                        player = Secured(learned, policy_data)
                        use_launch = "launch" in policy_data
                        if use_launch and (
                            "decay" not in policy_data
                            or not policy_data.get("confirmation")
                        ):
                            raise ValueError("Launch requires delayed confirmation")
                        capture.recovery = partial(recovery, player.rules)
                        if "decay" in policy_data:
                            from monobow.decay import Decay

                            assessor = Decay(policy_data["decay"])
                            capture.confirm = policy_data.get("confirmation", False)
                            capture.decay = lambda cue: assessor.choose(
                                cue, player.history
                            )
                    else:
                        player = Fundamental(learned, policy_data)
                else:
                    player = (GuardedCoordinator if protect else Coordinator)(
                        learned, policy_data
                    )
                report["coordination_sha256"] = hashlib.sha256(blob).hexdigest()
                horizon = SPAN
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
            factory=CheckedBow
            if transfer or mode in ("guarded", "retained")
            else TestBow,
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
        if transfer:
            probes = (
                []
                if mode == "uncalibrated"
                else calibrate(rig, bank, library["recipes"])
            )
            report["probes"] = probes
            recalled = retrieve(library, notes, bank, rig.travel_limit)
            if selective:
                plan, reserves, report["decisions"] = select(
                    selector, recalled, notes, probes, bank.data["stations"]
                )
            else:
                plan = [
                    tune(b, n, probes, bank.data["stations"])
                    for b, n in zip(recalled, notes, strict=True)
                ]
        if first_take:
            plan, report["changes"] = propose(planner, notes, plan)
            if clear_rack:
                from monobow.stand import clearance

                report["scan"] = dict(target=rig.target.tolist(), yaw=rig.yaw)
                report["swivel_limit"] = swivel_limit
                plan, report["postures"] = clearance(
                    rig.target, rig.yaw, plan, swivel_limit
                )
                rig.score_swivel = report["postures"][-1]["swivel"]
                if use_launch:
                    from monobow.launch import LaunchPlayer

                    player = LaunchPlayer(
                        learned, policy_data, report["scan"], rig.score_swivel
                    )
                if settle:
                    from monobow.traction import prepare_crossings

                    plan = prepare_crossings(plan)
        if resonant:
            rig.traction = capture
            rig.tone_rules = load_rules(controller)
            rig.guard_tone = guard_tone
            rig.prepare_release = prepare_release
            rig.track_vibrato = track_vibrato
        elif mode == "retained" and "tone" in bank.data:
            rig.tone_rules = load_rules(bank.data["tone"])
            rig.track_vibrato = bank.data.get("track_vibrato", False)
        if mode in ("learn", "refine", "selective-refine", "resonant-refine"):
            log = []
            report["practice"] = log
            plan = rehearse(
                rig,
                notes,
                bank,
                limit,
                log,
                guide=plan if transfer else None,
                reserves=reserves,
            )
            rig, failures = acquire(
                world, Skill(**source["pickup"]["skill"]), factory=CheckedBow
            )
            if resonant:
                rig.tone_rules = load_rules(controller)
                rig.track_vibrato = track_vibrato
        elif not transfer and mode != "retained" and bank is not None:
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
            if player:
                if use_launch:
                    player.path(plan[i - 1] if i else None, rig.x)
                action, decision = player.choose(
                    notes[i : i + horizon], plan[i : i + horizon]
                )
                plan[i] = action
                before = boundary(rig)
                if rows and rows[-1]["exit"] != before:
                    raise RuntimeError("Discontinuous arm or acoustic state")
            # Use only a separate, pre-stroke fork for the control trial.
            # The performance never reads or advances from the fork.
            shadow = rig.fork() if contrast or mode == "resonant" else None
            row, audio, block = measure(
                rig,
                action,
                note,
                bank
                if transfer or mode in ("feedback", "learn", "retained", "guarded")
                else None,
                recatch=mode == "feedback",
                balanced=transfer
                or mode == "guarded"
                or (mode == "retained" and bank.balanced),
            )
            if player:
                row.update(phrase=decision, entry=before, exit=boundary(rig))
                player.observe(row)
            if mode == "resonant" and any(e["kind"] == "tone" for e in row["events"]):
                row["without_tone"] = isolated_control(
                    shadow,
                    action,
                    note,
                    bank,
                    audio,
                    block,
                    rig.x,
                    out / f"{seed}-off-{i + 1}.wav",
                )
            elif contrast and row.get("events"):
                try:
                    no_feedback, _, checks = measure(shadow, action, note)
                    verify_contacts(checks, [action], all_strings=False)
                    shadow.flush_poses()
                    row["without_feedback"] = no_feedback
                except (ValueError, RuntimeError) as exc:
                    row["without_feedback"] = dict(error=str(exc), passed=False)
            if transfer or mode in ("guarded", "retained", "learn"):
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
        if (
            mode in ("learn", "refine", "selective-refine", "resonant-refine")
            and report["passed"]
        ):
            consolidate(bank, notes, log, rows, balanced=transfer)
            if resonant:
                bank.data["tone"] = controller
            if track_vibrato:
                bank.data["track_vibrato"] = True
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
        choices=(
            "direct",
            "recall",
            "feedback",
            "guarded",
            "learn",
            "retained",
            "uncalibrated",
            "selective",
            "selective-refine",
            "resonant",
            "resonant-refine",
            "debut-train",
            "debut",
            "adapt",
            "refine",
        ),
        default="direct",
    )
    p.add_argument(
        "--memory",
        type=Path,
        help="Skill file or, for retained play, a directory of SEED-skills.json files",
    )
    p.add_argument(
        "--profile", type=Path, help="Shared profile fitted on separate training worlds"
    )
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
    p.add_argument(
        "--policy", type=Path, help="Frozen selection policy for selective trials"
    )
    p.add_argument(
        "--debut", type=Path, help="Frozen attack and hand preparation policy"
    )
    p.add_argument(
        "--phrase",
        type=Path,
        help="Use a frozen multi-stroke policy with debut and --clear-rack",
    )
    p.add_argument("--tone", type=Path, help="Frozen within-note recovery policy")
    p.add_argument("--traction", type=Path, help="Frozen traction policy for --phrase")
    p.add_argument(
        "--coordination", type=Path, help="Matched pressure schedules for --settle"
    )
    p.add_argument(
        "--track-vibrato",
        action="store_true",
        help="Separate phase-aware follow-up for resonant-refine",
    )
    p.add_argument(
        "--guard-tone",
        action="store_true",
        help="Separate onset grip check for resonant first takes",
    )
    p.add_argument(
        "--prepare-release",
        action="store_true",
        help="Also search grip ramps at the end of the prior stroke",
    )
    p.add_argument(
        "--clear-rack",
        action="store_true",
        help="Supplemental elbow posture search during debut",
    )
    p.add_argument(
        "--swivel-limit",
        type=float,
        help="Maximum elbow swivel in radians for the rack retest",
    )
    p.add_argument(
        "--settle",
        action="store_true",
        help="Use conservative capture and prepare loaded reversals",
    )
    p.add_argument(
        "--protect",
        action="store_true",
        help="Veto risky pressure schedules and support loaded reversals",
    )
    a = p.parse_args()
    if a.coordination and not a.settle:
        p.error("Use --coordination only with --settle")
    if a.settle and not a.traction:
        p.error("Use --settle only with --traction")
    if a.swivel_limit is not None and (
        not a.clear_rack or not 0 <= a.swivel_limit <= 0.24
    ):
        p.error("Use --swivel-limit in [0, .24] with --clear-rack")
    if a.phrase and not a.clear_rack:
        p.error("Use --phrase only with --clear-rack")
    if a.traction and not a.phrase:
        p.error("Use --traction only with --phrase")
    if a.clear_rack and a.mode != "debut":
        p.error("Use --clear-rack only with debut")
    if a.prepare_release and not a.track_vibrato:
        p.error("Use --prepare-release with --track-vibrato")
    if a.guard_tone and a.mode != "resonant":
        p.error("Use --guard-tone only with resonant")
    if a.track_vibrato and a.mode != "resonant-refine":
        p.error("Use --track-vibrato only with resonant-refine")
    first_take = a.mode in ("debut", "debut-train")
    if bool(a.debut) != first_take:
        p.error("Use --debut only for debut or debut-train")
    resonant = first_take or a.mode in ("resonant", "resonant-refine")
    if bool(a.tone) != resonant:
        p.error("Supply --tone for resonance and debut trials only")
    selective = resonant or a.mode in ("selective", "selective-refine")
    if bool(a.profile) != (selective or a.mode in ("adapt", "refine", "uncalibrated")):
        p.error("Use --profile for transfer tests only")
    if bool(a.policy) != selective:
        p.error("Supply --policy for selective and resonant trials only")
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
                profile=a.profile,
                policy=a.policy,
                tone=a.tone,
                debut=a.debut,
                phrase=a.phrase,
                traction=a.traction,
                settle=a.settle,
                coordination=a.coordination,
                protect=a.protect,
                clear_rack=a.clear_rack,
                swivel_limit=a.swivel_limit if a.swivel_limit is not None else 0.24,
                track_vibrato=a.track_vibrato,
                guard_tone=a.guard_tone,
                prepare_release=a.prepare_release,
            ),
            range(a.first, a.first + a.count),
        ):
            print("complete", *result, flush=True)


if __name__ == "__main__":
    main()
