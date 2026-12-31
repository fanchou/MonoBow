"""Package the independent, shot-based studio view from a measured training run."""

import argparse
import base64
import hashlib
import json
import tempfile
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from .build import WEB, b64, project_license
from .feedback import FPS, recording, response
from .feedback import reaction as reaction
from .foley import foley
from .listener import GATES, TARGET
from .string import SR

MODES = ("bows", "rounds", "standard")


def render_reference(folder, trials=None, mode=None, validation=False):
    """Re-simulate the training strokes in the requested playback order."""
    from .physics import Rig, Stroke
    from .train import record

    reference = Path(__file__).resolve().parents[1] / "evidence" / "training.json"
    data = json.loads(reference.read_text(encoding="utf8"))
    records = {t["id"]: t for t in data["trials"]}
    selected = list(records) if trials is None else list(dict.fromkeys(trials))
    for trial in selected:
        if trial not in records:
            raise ValueError(f"Trial {trial} was not recorded")
        t = records[trial]
        for j, row in enumerate(t["rows"]):
            if j and (mode == "standard" or (mode is None and trials is not None)):
                break
            t["rows"][j] = record(
                folder,
                f"t{trial:03d}_{j}",
                Stroke(**t["stroke"]),
                Rig(**row["rig"]),
                data["force_regulation"],
            )
    if validation:
        stroke = Stroke(**records[data["champion"]]["stroke"])
        for row in data["test"] + data["blind"]:
            row.update(
                record(
                    folder,
                    row["key"],
                    stroke,
                    Rig(**row["rig"]),
                    data["force_regulation"],
                )
            )
    data["trials"] = [records[i] for i in selected]
    (folder / "training.json").write_text(json.dumps(data), encoding="utf8")


def hear(folder, data, trial, rig):
    """Score the actual signal before mixing. Ignore cached pass flags."""
    row = trial["rows"][rig]
    key = row["key"]
    if key != f"t{trial['id']:03d}_{rig}":
        raise ValueError("Unexpected training key")
    x, tr, metrics, ear = recording(
        folder, row, data["audio_hz"], data["duration"], data["target"]
    )
    gap = np.maximum(0, tr[:, 3] - row["rig"]["height"]) * (154 / 0.33)
    return dict(
        trial=trial["id"],
        rig=rig,
        key=key,
        rule=trial["rule"],
        audio=metrics,
        stroke=trial["stroke"],
        strokes=1,
        marks=12,
        pos=tr[:, 8].round(6).tolist(),
        gap=gap.round(5).tolist(),
        bridge=tr[:, 6].round(6).tolist(),
        ear=ear[:, :3].round(4).tolist(),
    ), x


def round_recordings(folder, data, trial, mode):
    if mode == "standard":
        return [hear(folder, data, trial, 0)]
    if len(trial["rows"]) != 3:
        raise ValueError("Each training round needs all three recordings")
    samples = [hear(folder, data, trial, j) for j in range(3)]
    # All rigs must pass, just as in Player.tell. A failed round is always
    # represented by a failed stroke, never by a successful nominal one.
    index = min(
        range(3),
        key=lambda j: (
            samples[j][0]["audio"]["passed"],
            samples[j][0]["audio"]["score"],
        ),
    )
    results = [row["audio"]["passed"] for row, _ in samples]
    for j, (row, _) in enumerate(samples):
        row["representative"] = j == index
        row["results"] = results
    return [samples[index]] if mode == "rounds" else samples


def sequence(folder, data, trials, mode):
    sr = data["audio_hz"]
    if not trials or mode not in MODES:
        raise ValueError("Choose a playback mode and at least one trial")
    if data["gate"] != GATES or sr != SR or data["target"] != TARGET:
        raise ValueError("Recording and listener settings differ")
    rows, clips = [], []
    frame = 0
    for trial in trials:
        for row, x in round_recordings(folder, data, trial, mode):
            a = row["audio"]
            start = frame / FPS
            stop = start + len(x) / sr
            event = response(a, stop)
            frame = event["ready"] + 3
            row.update(start=start, stop=stop, event=event, end=frame / FPS)
            rows.append(row)
            clips.append(x)
    mix = np.zeros(frame * (sr // FPS))
    for row, x in zip(rows, clips, strict=True):
        k = round(row["start"] * sr)
        mix[k : k + len(x)] = x / 32768.0
        rng = np.random.default_rng([117, row["trial"], row["rig"]])
        foley(mix, row["event"], sr, rng, FPS)
    # Identical fixed monitor gain for each take, regardless of playlist.
    pcm = np.rint(np.clip(mix * 1.32, -0.98, 0.98) * 32767).astype("<i2")
    return dict(
        duration=frame / FPS,
        takes=rows,
        sr=sr,
        target=data["target"],
        pcm=b64(pcm),
        fps=FPS,
        mode=mode,
        uncut=True,
    ), pcm


def montage(folder, trials=None, mode=None):
    data = json.loads((folder / "training.json").read_text(encoding="utf8"))
    records = {t["id"]: t for t in data["trials"]}
    if mode is None:
        mode = "bows" if trials is None else "standard"
    try:
        selected = data["trials"] if trials is None else [records[j] for j in trials]
    except KeyError as e:
        raise ValueError(f"Trial {e.args[0]} was not recorded") from e
    return sequence(folder, data, selected, mode)


def reasons(a):
    failures = []
    if a["stable"] < GATES["stable_min"]:
        failures.append(f"稳定窗 {a['hits']}/{a['frames']}")
    if a["p95"] is None or a["p95"] > GATES["pitch_p95_max"]:
        failures.append("音准未达标")
    if a["sigma"] > GATES["level_std_max"]:
        failures.append(f"音量波动 {a['sigma']:.2f} dB")
    if not GATES["level_min"] <= a["level"] <= GATES["level_max"]:
        failures.append("音量超出范围")
    if a["peak"] > GATES["peak_max"]:
        failures.append("峰值过高")
    return failures


def player_data(edit, pcm):
    """Individual audio buffers allow live appends and filtering without rescoring."""
    edit.pop("pcm")
    sr = edit["sr"]
    for row in edit["takes"]:
        row["reasons"] = reasons(row["audio"])
        row["clip"] = b64(pcm[round(row["start"] * sr) : round(row["end"] * sr)])
    return edit


def add_selection(parser):
    parser.add_argument(
        "--trials",
        type=int,
        nargs="+",
        help="Trial IDs in playback order. Defaults to standard rig when specified alone.",
    )
    parser.add_argument(
        "--mode",
        choices=MODES,
        help="All training bows (default), one representative per round or standard rig only.",
    )


def retry_examples(folder, dashboard=False):
    """Embed every first-bow failure and its subsequent unedited recordings."""
    from dataclasses import asdict

    from .robust import panels

    root = folder / "robust"
    frozen = json.loads((root / "frozen.json").read_text("utf8"))
    data = json.loads((folder / "training.json").read_text("utf8"))
    order = frozen["candidates"][: frozen["max_bows"]]
    source = {t["id"]: t["stroke"] for t in data["trials"]}
    if (
        data["version"] != frozen["version"]
        or data["gate"] != frozen["gate"]
        or data["force_regulation"] != frozen["force_regulation"]
        or any(source[c["id"]] != c["stroke"] for c in order)
    ):
        raise ValueError("Retry policy belongs to a different experiment")
    cases = []
    total = first = passed = 0
    for panel, rigs in panels().items():
        rows = json.loads((root / (panel + ".json")).read_text("utf8"))
        for i, (rig, seq) in enumerate(zip(rigs, rows, strict=True), 1):
            total += 1
            if not 1 <= len(seq) <= len(order):
                raise ValueError("Invalid bow count")
            clips = []
            for k, r in enumerate(seq):
                key = f"{panel}{i:02d}_{k + 1}"
                metrics = r["audio"]
                if (
                    r["key"] != key
                    or r["rig"] != asdict(rig)
                    or r["trial"] != order[k]["id"]
                    or (metrics["passed"] or k + 1 == len(order)) != (k + 1 == len(seq))
                ):
                    raise ValueError("Invalid retry sequence " + key)
                if seq[0]["audio"]["passed"]:
                    continue
                if dashboard:
                    from .build import enrich

                    enrich(root, r, data["audio_hz"], data["duration"])
                    clips.append(r)
                    continue
                rate, x = wavfile.read(root / (key + ".wav"))
                if (
                    rate != data["audio_hz"]
                    or hashlib.sha256(x.tobytes()).hexdigest() != r["pcm_hash"]
                ):
                    raise ValueError("Incorrect audio " + key)
                clips.append(
                    dict(
                        trial=r["trial"],
                        hits=metrics["hits"],
                        sigma=metrics["sigma"],
                        passed=metrics["passed"],
                        pcm=b64(x),
                    )
                )
            first += seq[0]["audio"]["passed"]
            passed += seq[-1]["audio"]["passed"]
            if clips:
                cases.append(dict(panel=panel, id=i, rig=asdict(rig), clips=clips))
    return dict(
        total=total,
        first=first,
        passed=passed,
        cases=cases,
        order=[c["id"] for c in order],
    )


def build(folder, out, lab=False, wav=None, film=None, trials=None, mode=None):
    if lab and not film and trials is None:
        from .build import build as dashboard

        if wav:
            data, audio = montage(folder, mode=mode)
            wavfile.write(wav, data["sr"], audio)
        return dashboard(folder, out, mode=mode or "bows")
    data, audio = montage(folder, trials, mode)
    if film:
        token = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        manifest = film.with_suffix(".timeline.json")
        if not manifest.is_file() or json.loads(manifest.read_text()) != dict(
            digest=token, film=hashlib.sha256(film.read_bytes()).hexdigest()
        ):
            raise ValueError("Re-encode the film for this training timeline")
    if wav:
        wavfile.write(wav, data["sr"], audio)
    player_data(data, audio)
    out.write_text(studio_page(data, folder if lab else None, film), encoding="utf8")
    print(out, out.stat().st_size)


def studio_page(data, folder=None, film=None):
    template = (WEB / "studio.html").read_text(encoding="utf8")
    for file in (
        "vendor/three.min.js",
        "vendor/THREE-LICENSE.txt",
        "sculpt.js",
        "director.js",
        "score.js",
        "studio.js",
    ):
        template = template.replace(
            "@@" + file + "@@",
            (WEB / file).read_text(encoding="utf8").replace("</script", "<\\/script"),
        )
    template = template.replace(
        "@@FILM@@", base64.b64encode(film.read_bytes()).decode("ascii") if film else ""
    )
    template = template.replace("@@LICENSE@@", project_license())
    if folder is not None:
        if (folder / "robust" / "summary.json").is_file():
            data["retries"] = retry_examples(folder)
        labdata = base64.b64encode((folder / "MonoBow.html").read_bytes()).decode(
            "ascii"
        )
    else:
        labdata = ""
    return template.replace("@@LAB@@", labdata).replace(
        "@@DATA@@",
        json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
            "<", r"\u003c"
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder",
        nargs="?",
        type=Path,
        help="Omit to simulate the selected saved strokes in a source checkout",
    )
    parser.add_argument("--out", type=Path, default=Path("MonoBow-Studio.html"))
    parser.add_argument("--film", type=Path)
    add_selection(parser)
    display = parser.add_mutually_exclusive_group()
    display.add_argument(
        "--lab",
        action="store_true",
        help="Show the learning dashboard (default for a complete run)",
    )
    display.add_argument(
        "--stage-only",
        action="store_true",
        help="Standalone stage for custom edits and films",
    )
    parser.add_argument("--wav", type=Path)
    args = parser.parse_args()
    args.lab = args.lab or not (args.stage_only or args.trials or args.film)
    del args.stage_only
    if args.folder is None:
        if args.lab and (args.trials or args.film):
            parser.error("Custom edits with --lab need a complete training directory")
        with tempfile.TemporaryDirectory() as tmp:
            args.folder = Path(tmp)
            render_reference(
                args.folder,
                args.trials,
                "bows" if args.lab else args.mode,
                validation=args.lab,
            )
            build(**vars(args))
    else:
        build(**vars(args))
