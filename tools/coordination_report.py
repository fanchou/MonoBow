"""Audit coordinated pressure, state inheritance and overlapping three-note runs."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.coordination import SPAN, Coordinator, GuardedCoordinator
from monobow.listener import GATES
from monobow.string import SR
from tools.adaptation_report import preview, render
from tools.coordination_fit import MODEL, TRAIN, fit, sha, store
from tools.coordination_screen import SCREEN, fit_screen
from tools.debut_report import BASE, NOTES
from tools.phrase_report import continuity
from tools.traction_report import collect

MODES = ("control", "coordination")
FORMAT = "monobow.coordination-evaluation/1"


def streaks(outcomes):
    """Indices are one-based. Overlapping windows describe one continuous take."""
    same = [i + 1 for i in range(len(outcomes) - 2) if all(outcomes[i : i + 3])]
    cascades = [
        i + 1
        for i, ok in enumerate(outcomes[:-1])
        if not ok and not all(outcomes[i + 1 : i + 3])
    ]
    longest = run = 0
    for ok in outcomes:
        run = run + 1 if ok else 0
        longest = max(longest, run)
    return dict(
        triples=len(same),
        possible=max(0, len(outcomes) - 2),
        cascade_starts=cascades,
        longest=longest,
        focus=outcomes[10:13],
    )


class Verification:
    def __init__(self, protect=False, screened=False):
        self.protect = protect
        self.model = json.loads(MODEL.read_bytes())
        self.digest = sha(MODEL)
        if self.model != fit(TRAIN.read_bytes()):
            raise ValueError("Cannot reproduce pressure schedules")
        if screened:
            self.model = json.loads(SCREEN.read_bytes())
            self.digest = sha(SCREEN)
            if not protect or self.model != fit_screen():
                raise ValueError("Unverified schedule selection")

    def replay(self, rows, plan, phrase):
        player = (GuardedCoordinator if self.protect else Coordinator)(
            phrase, self.model
        )
        expected = list(plan)
        decisions = []
        changed = {}
        alternatives = dict(
            no_sound_match=dict(sound=False),
            no_hand_match=dict(touch=False),
            single_note=dict(immediate=True),
        )
        diagnostics = {k: [] for k in alternatives}
        for i, row in enumerate(rows):
            window = NOTES[i : i + SPAN], plan[i : i + SPAN]
            b, log = player.choose(*window)
            if log != row["phrase"]:
                raise ValueError("Controller did not follow the recorded prefix")
            if log["reason"] == "compare":
                for key, kwargs in alternatives.items():
                    if player.choose(*window, **kwargs)[0] != b:
                        diagnostics[key].append(i + 1)
            if b != plan[i]:
                changed[str(i + 1)] = dict(
                    pressure_N=b.stroke.load, accent=b.stroke.accent
                )
            expected[i] = b
            decisions.append(log)
            player.observe(row)
        return expected, dict(
            links=continuity(rows),
            minimum_N=[r["load_N"] for r in rows],
            changes=changed,
            diagnostics=diagnostics,
            decisions=decisions,
        )

    @staticmethod
    def check_pair(paths, takes):
        left, right = [t["rows"] for t in takes]
        cut = len(NOTES)
        for i, (a, b) in enumerate(zip(left, right, strict=True)):
            if a["entry"] != b["entry"]:
                raise ValueError("Changed entry before first adjustment")
            if a["bow"] != b["bow"]:
                if not ("load" in b["phrase"] or "support_N" in b["phrase"]):
                    raise ValueError("Unexplained first action")
                cut = i
                break
            if {k: v for k, v in a.items() if k != "phrase"} != {
                k: v for k, v in b.items() if k != "phrase"
            }:
                raise ValueError("Changed prefix before first action")
        pos = round(sum(n.duration for n in NOTES[:cut]) * SR)
        a, b = [wavfile.read(p.with_suffix(".wav"))[1] for p in paths]
        if not np.array_equal(a[:pos], b[:pos]):
            raise ValueError("Changed samples before first adjustment")
        delta = max(
            abs(x["x_end"] - y["x_end"]) for x, y in zip(left, right, strict=True)
        )
        if delta > 1e-9:
            raise ValueError("Total travel changed")
        return dict(
            prefix_samples=pos,
            first=1 + cut if cut < len(NOTES) else None,
            max_travel_delta_m=delta,
        )


def audit(root, first, protect=False, screened=False):
    if protect and first < 66000:
        raise ValueError("Do not pool a development retest into confirmation")
    verification = Verification(protect, screened)
    result = collect(root, first, 6, settle=True, coordination=verification)
    result.update(format=FORMAT, coordination_sha256=verification.digest)
    if protect:
        result["protect"] = True
    if screened:
        result["screened"] = True
    for m in MODES:
        all_runs = []
        for case in result["cases"]:
            t = case[m]
            outcomes = [str(i + 1) not in t["failed"] for i in range(t["played"])]
            info = t["runs"] = streaks(outcomes)
            all_runs.append(info)
            if m == "coordination":
                t["applied"] = [
                    i + 1 for i, d in enumerate(t["decisions"]) if "load" in d
                ]
        result["totals"][m].update(
            triples=sum(x["triples"] for x in all_runs),
            possible=sum(x["possible"] for x in all_runs),
            cascades=sum(len(x["cascade_starts"]) for x in all_runs),
            focus_passes=sum(
                len(x["focus"]) == 3 and all(x["focus"]) for x in all_runs
            ),
            longest=max(x["longest"] for x in all_runs),
        )
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path)
    p.add_argument("--first", type=int, default=64000)
    p.add_argument("--report", type=Path, default=BASE / "coordination.json")
    p.add_argument("--html", type=Path)
    p.add_argument("--sound", type=Path)
    p.add_argument(
        "--confirm-root",
        type=Path,
        help="Include independently audited 65000 series in the player",
    )
    p.add_argument(
        "--confirm-report", type=Path, default=BASE / "coordination-confirm.json"
    )
    p.add_argument("--protect", action="store_true")
    p.add_argument("--screened", action="store_true")
    p.add_argument("--screen-root", type=Path)
    p.add_argument(
        "--screen-report", type=Path, default=BASE / "coordination-final.json"
    )
    p.add_argument("--guard-root", type=Path)
    p.add_argument(
        "--guard-report", type=Path, default=BASE / "coordination-guard.json"
    )
    a = p.parse_args()
    if a.root:
        data = audit(a.root, a.first, a.protect, a.screened)
        store(a.report, data)
    else:
        data = json.loads(a.report.read_bytes())
        if (
            data["format"] != FORMAT
            or data["gate"] != GATES
            or data["coordination_sha256"]
            != sha(SCREEN if data.get("screened") else MODEL)
        ):
            raise ValueError("Invalid report")
    if a.html:
        extra = {}
        if a.confirm_root:
            second = json.loads(a.confirm_report.read_bytes())
            if (
                data["first"] != 64000
                or second["first"] != 65000
                or any(
                    second[k] != data[k]
                    for k in (
                        "format",
                        "gate",
                        "notes",
                        "coordination_sha256",
                        "scheduled",
                    )
                )
            ):
                raise ValueError("Mismatched confirmation report")
            for c in second["cases"]:
                seed = c["world"]["seed"]
                for m in MODES:
                    if c[m]["completed"]:
                        extra[f"{seed}/{m}"] = preview(
                            a.confirm_root / m / f"{seed}.wav", c[m]["pcm"]
                        )
            data = dict(data, prior=second)
        if a.guard_root:
            guard = json.loads(a.guard_report.read_bytes())
            if (
                not a.confirm_root
                or guard["first"] != 66000
                or not guard.get("protect")
                or any(
                    guard[k] != data[k]
                    for k in (
                        "format",
                        "gate",
                        "notes",
                        "coordination_sha256",
                        "scheduled",
                    )
                )
            ):
                raise ValueError("Mismatched guarded trial")
            for c in guard["cases"]:
                seed = c["world"]["seed"]
                for m in MODES:
                    if c[m]["completed"]:
                        extra[f"{seed}/{m}"] = preview(
                            a.guard_root / m / f"{seed}.wav", c[m]["pcm"]
                        )
            data = dict(data, guard=guard)
        if a.screen_root:
            final = json.loads(a.screen_report.read_bytes())
            if (
                not a.guard_root
                or final["first"] != 67000
                or not final.get("screened")
                or final["coordination_sha256"] != sha(SCREEN)
                or any(
                    final[k] != data[k]
                    for k in ("format", "gate", "notes", "scheduled")
                )
            ):
                raise ValueError("Mismatched screened trial")
            for c in final["cases"]:
                seed = c["world"]["seed"]
                for m in MODES:
                    if c[m]["completed"]:
                        extra[f"{seed}/{m}"] = preview(
                            a.screen_root / m / f"{seed}.wav", c[m]["pcm"]
                        )
            data = dict(data, screen=final)
        render(
            data,
            a.html,
            a.sound or a.root,
            modes=MODES,
            page="coordination.html",
            extra=extra,
        )
    print(json.dumps(data["totals"], indent=2))
    for c in data["cases"]:
        print(
            c["world"]["seed"],
            *[c[m]["accepted"] for m in MODES],
            c["change"],
            c["coordination"]["applied"],
        )


if __name__ == "__main__":
    main()
