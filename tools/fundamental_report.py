"""Independent replay of first-take commands, microphone windows and runs."""

import argparse
import json
from pathlib import Path

from monobow.fundamental import MEMORY, Fundamental
from monobow.listener import GATES
from tools.adaptation_report import preview, render
from tools.coordination_report import MODES, Verification, streaks
from tools.debut_report import BASE, NOTES
from tools.fundamental_fit import MODEL, sha, store
from tools.phrase_report import continuity
from tools.recovery_fit import reconstruct
from tools.traction_report import collect

FORMAT = "monobow.fundamental-evaluation/1"


def runs(outcomes):
    result = streaks(outcomes)
    failed = {i + 1 for i, v in enumerate(outcomes) if not v}
    result["isolated"] = [
        i
        for i in sorted(failed)
        if not failed.intersection((i - 2, i - 1, i + 1, i + 2))
    ]
    return result


class Check:
    protect = False
    check_pair = staticmethod(Verification.check_pair)

    def __init__(self, model=MODEL):
        self.model = json.loads(model.read_bytes())
        self.digest = sha(model)
        self.recovery_rules = self.model.get("rules")
        if self.model != reconstruct(self.model):
            raise ValueError("Cannot reconstruct frozen policy")

    def replay(self, rows, plan, phrase, *, launch=None):
        from monobow.reserve import Secured

        player = launch or (
            Secured if self.recovery_rules is not None else Fundamental
        )(phrase, self.model)
        expected = list(plan)
        changes, decisions = {}, []
        diagnostics = dict(no_audio=[], no_touch=[], one_previous=[])
        launch_diagnostics = {k: [] for k in diagnostics}
        continuation_diagnostics = {k: [] for k in diagnostics}

        def continuation(record):
            item = record.get("launch", {})
            if "previous" in item:
                return item["reason"], item["spec"]
            return None

        for i, row in enumerate(rows):
            args = NOTES[i : i + MEMORY], plan[i : i + MEMORY]
            if launch is not None:
                player.path(
                    expected[i - 1] if i else None, rows[i - 1]["x_end"] if i else 0.0
                )
            action, decision = player.choose(*args)
            if row["phrase"] != decision:
                raise ValueError("Decision does not follow the sensor history")

            def compare_choice(
                key, alt, log, pos=i + 1, actual=action, original=decision
            ):
                if alt != actual:
                    diagnostics[key].append(pos)
                if launch is not None and log.get("launch", {}).get(
                    "spec"
                ) != original.get("launch", {}).get("spec"):
                    launch_diagnostics[key].append(pos)
                if continuation(log) != continuation(original):
                    continuation_diagnostics[key].append(pos)

            for key, kwargs in (
                ("no_audio", dict(sound=False)),
                ("no_touch", dict(touch=False)),
            ):
                compare_choice(key, *player.choose(*args, **kwargs))
            saved = player.history
            player.history = saved[-1:]
            if launch is not None:
                earlier = player.base.history
                player.base.history = earlier[-1:]
            compare_choice("one_previous", *player.choose(*args))
            player.history = saved
            if launch is not None:
                player.base.history = earlier
            if action != plan[i]:
                changes[str(i + 1)] = dict(
                    pressure_N=action.stroke.load, accent=action.stroke.accent
                )
            expected[i] = action
            decisions.append(decision)
            player.observe(row)
        return expected, dict(
            links=continuity(rows),
            minimum_N=[r["load_N"] for r in rows],
            changes=changes,
            diagnostics=diagnostics,
            launch_diagnostics=launch_diagnostics,
            continuation_diagnostics=continuation_diagnostics,
            decisions=decisions,
        )


def audit(root, first, count=8, model=MODEL):
    check = Check(model)
    d = collect(root, first, count, settle=True, coordination=check)
    d.update(format=FORMAT, coordination_sha256=check.digest)
    for mode in MODES:
        cases = [c[mode] for c in d["cases"]]
        for a in cases:
            if not a["completed"]:
                raise ValueError("Incomplete trial")
            a["runs"] = runs(
                [str(i + 1) not in a["failed"] for i in range(a["played"])]
            )
            if mode == "coordination":
                a["applied"] = [
                    i + 1 for i, x in enumerate(a["decisions"]) if "load" in x
                ]
        d["totals"][mode].update(
            triples=sum(c["runs"]["triples"] for c in cases),
            possible=sum(c["runs"]["possible"] for c in cases),
            cascades=sum(len(c["runs"]["cascade_starts"]) for c in cases),
            isolated=sum(len(c["runs"]["isolated"]) for c in cases),
            longest=max(c["runs"]["longest"] for c in cases),
            best=max(c["accepted"] for c in cases),
        )
    return d


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--first", type=int, required=True)
    p.add_argument("--count", type=int, default=8)
    p.add_argument("--model", type=Path, default=MODEL)
    p.add_argument("--report", type=Path, default=BASE / "fundamental.json")
    p.add_argument("--html", type=Path)
    p.add_argument("--solo", type=Path)
    p.add_argument("--validation", type=Path)
    p.add_argument("--validation-root", type=Path)
    p.add_argument("--second", type=Path)
    p.add_argument("--second-root", type=Path)
    p.add_argument("--prior", type=Path)
    p.add_argument("--prior-root", type=Path)
    a = p.parse_args()
    if a.html:
        data = json.loads(a.report.read_bytes())
        if data["gate"] != GATES or data["coordination_sha256"] != sha(a.model):
            raise ValueError("Wrong report")
        extra = {}
        if a.solo:
            group = json.loads((BASE / "fundamental-qualification.json").read_bytes())
            if group["policy"] != sha(a.model) or group["gate"] != GATES:
                raise ValueError("Unmatched single-arm evaluation")
            data["qualification"] = group["results"]
            for c in group["results"]:
                if c["completed"]:
                    extra[f"{c['seed']}/solo"] = preview(
                        a.solo / f"{c['seed']}.wav", c["pcm"]
                    )
        for label, path, folder in (
            ("validation", a.validation, a.validation_root),
            ("prior", a.prior, a.prior_root),
            ("second", a.second, a.second_root),
        ):
            if not path:
                continue
            saved = json.loads(path.read_bytes())
            if (
                not folder
                or saved["format"] != FORMAT
                or saved["gate"] != GATES
                or saved["notes"] != data["notes"]
                or saved["coordination_sha256"]
                != (sha(MODEL) if label == "prior" else data["coordination_sha256"])
            ):
                raise ValueError("Mismatched prior study")
            for c in saved["cases"]:
                seed = c["world"]["seed"]
                for mode in MODES:
                    extra[f"{seed}/{mode}"] = preview(
                        folder / mode / f"{seed}.wav", c[mode]["pcm"]
                    )
            data[label] = saved
        render(data, a.html, a.root, modes=MODES, page="fundamental.html", extra=extra)
    else:
        data = audit(a.root, a.first, a.count, a.model)
        store(a.report, data)
    print(json.dumps(data["totals"], indent=2))
    for c in data["cases"]:
        print(
            c["world"]["seed"],
            *[c[m]["accepted"] for m in MODES],
            c["coordination"]["failed"],
        )


if __name__ == "__main__":
    main()
