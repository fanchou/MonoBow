"""Portable skill memory. No bars, note indices, sequence pointers or physics states."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .explore import length, place
from .listener import GATES
from .solo import read_score
from .train import write
from .transfer import gesture, skills

FORMAT = "monobow.skills/1"


def context(x, previous):
    return dict(
        travel_cm=round(x * 100),
        roll=previous.angle if previous else None,
        direction=previous.direction if previous else 0,
        digit=previous.finger if previous else 0,
    )


def distance(a, b):
    return (
        abs(a["travel_cm"] - b["travel_cm"])
        + 10 * (a["roll"] != b["roll"])
        + 6 * (a["direction"] != b["direction"])
        + 3 * (a["digit"] != b["digit"])
    )


def diagnosis(a, safe):
    if not safe:
        return "grip"
    if a["passed"]:
        return "ok"
    if not a["timing"]:
        return "timing"
    if a["tone_passed"]:
        return "vibrato"
    if not a["pitch"] or a["p95"] > GATES["pitch_p95_max"]:
        return "pitch"
    if a["fundamental"] < GATES["fundamental_min"]:
        return "fundamental"
    return "tone"


class SkillBank:
    """Rank by incoming hand posture, then success, attempts and acoustic return."""

    def __init__(self, data=None):
        if data is None:
            data = dict(format=FORMAT, entries=[], strategies={}, stations=[])
        if data["format"] != FORMAT:
            raise ValueError("Unsupported skill format")
        self.data = data
        self.by_note = {}
        for e in data["entries"]:
            b = gesture(e["bow"])
            key = (e["hz"], b.duration)
            self.by_note.setdefault(key, []).append((e, b))

    def __len__(self):
        return sum(e["wins"] > 0 for e in self.data["entries"])

    @property
    def balanced(self):
        return self.data.get("controller") == "balanced"

    def rank(self, n, x, previous, travel):
        incoming = context(x, previous)

        def cost(item):
            e, b = item
            reliability = (1 + e["wins"]) / (2 + e["trials"])
            return (
                distance(e["incoming"], incoming),
                -e.get("verified_in", 0),
                # A coarse position can alias two distinct incoming strokes.
                # Older generations have only centimetre resolution.
                abs(e["incoming"].get("travel_mm", round(x * 1000)) - round(x * 1000)),
                -reliability,
                -e["score"],
                repr(b),
            )

        out = []
        for e, b in sorted(self.by_note.get((n.hz, n.duration), []), key=cost):
            if e["wins"]:
                b = place(b, x, travel)
                if b not in out:
                    out.append(b)
        return out

    def plan(self, notes, travel):
        actions = []
        x = 0.0
        for n in notes:
            matches = self.rank(n, x, actions[-1] if actions else None, travel)
            if not matches:
                raise ValueError(
                    f"No certified stroke for {n.hz} Hz over {n.duration} s"
                )
            b = matches[0]
            x += b.direction * b.stroke.speed * length(b)
            actions.append(b)
        return actions

    def observe(self, n, x, previous, b, a, safe, rule, *, certified=False, after=None):
        outcome = diagnosis(a, safe)
        if certified and outcome != "ok":
            raise ValueError("Rejected stroke cannot enter the usable repertoire")
        key = (n.hz, n.duration)
        incoming = context(x, previous)
        if self.balanced:
            incoming["travel_mm"] = round(x * 1000)
        pool = self.by_note.setdefault(key, [])
        e = next((e for e, g in pool if b == g and e["incoming"] == incoming), None)
        if e is None:
            e = dict(
                hz=n.hz,
                incoming=incoming,
                bow=asdict(b),
                score=0.0,
                wins=0,
                trials=0,
                failures={},
                sound={},
            )
            self.data["entries"].append(e)
            pool.append((e, b))
        e["trials"] += 1
        if certified:
            e["verified_in"] = self.data.get("generation", 0)
            e["wins"] += 1
            e["score"] += (a["score"] - e["score"]) / e["wins"]
            e["sound"] = {k: a[k] for k in ("cents", "fundamental", "level", "p95")}
        if outcome != "ok":
            e["failures"][outcome] = 1 + e["failures"].get(outcome, 0)
        if after and after != "ok":
            rulebook = self.data["strategies"].setdefault(after, {})
            stats = rulebook.setdefault(rule, dict(trials=0, passed=0))
            stats["trials"] += 1
            stats["passed"] += int(outcome == "ok")
        return outcome

    @classmethod
    def learn(cls, lesson):
        skills(lesson)  # check certification, durations and coverage
        pads = lesson.get("pad_safety", {})
        if (
            lesson["gate"] != GATES
            or not pads
            or min(pads["min_digit_N"]) <= 0
            or pads["max_drift_m"] >= 0.002
            or lesson["arm_safety"]["peak_bow_N"] > 1
        ):
            raise ValueError("Expected the five-pad free-bow certificate")
        book = cls()
        book.data["stations"] = lesson["stations"]
        notes = read_score(lesson["score"])
        final = [r for r in lesson["rows"] if r["run"]]
        if [r["index"] for r in final] != list(range(len(notes))):
            raise ValueError("Expected one complete take")
        x, previous = 0.0, None
        for i, (note, row) in enumerate(zip(notes, final, strict=True)):
            after = None
            for r in lesson["rows"]:
                if r["run"] or r["index"] != i:
                    continue
                ok = (
                    r["grip_ok"]
                    and not r["unloaded_steps"]
                    and r["review_peak_N"] <= 1
                    and r["peak_slip_mm"] < 2
                )
                if r.get("selected"):
                    if (
                        gesture(r["bow"]) != gesture(row["bow"])
                        or not ok
                        or not r["audio"]["passed"]
                    ):
                        raise ValueError("Unverified transfer stroke")
                    # Count the chosen practice stroke once, using its replay.
                    continue
                after = book.observe(
                    note,
                    x,
                    previous,
                    gesture(r["bow"]),
                    r["audio"],
                    ok,
                    r["rule"],
                    after=after,
                )
            chosen = [
                r
                for r in lesson["rows"]
                if not r["run"] and r["index"] == i and r.get("selected")
            ]
            if len(chosen) != 1:
                raise ValueError("Missing unique certified winner")
            b = gesture(row["bow"])
            book.observe(
                note,
                x,
                previous,
                b,
                row["audio"],
                True,
                chosen[0]["rule"],
                certified=True,
                after=after,
            )
            x += b.direction * b.stroke.speed * length(b)
            previous = b
        return book

    def save(self, path):
        # Sort for deterministic serialization independent of score order.
        data = dict(
            self.data,
            entries=sorted(
                self.data["entries"], key=lambda e: json.dumps(e, sort_keys=True)
            ),
        )
        write(path, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("lesson", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    SkillBank.learn(json.loads(args.lesson.read_text())).save(args.out)
