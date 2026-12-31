"""Package the independent, shot-based studio view from a measured training run."""

import argparse
import base64
import hashlib
import json
import tempfile
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from .build import WEB, b64
from .listener import listen

FPS = 60
END = 1323 / FPS
# Editing controls the length of the performance, never the verdict.
TAKES = [
    (0, 101 / FPS, 3, 4),
    (232 / FPS, 401 / FPS, 14, 8),
    (513 / FPS, 773 / FPS, 16, 12),
    (903 / FPS, 1212 / FPS, 32, 12),
]


def reaction(passed, stop, quick=False):
    """Schedule exactly one terminal response for a completed listening report.

    Times are absolute frame numbers. Audio sample offsets and every viewport
    share these boundaries, even when scrubbing backwards or skipping frames.
    """
    verdict = round(stop * FPS)
    if passed:
        return dict(
            verdict=verdict, look=verdict + 4, confirm=verdict + 30, ready=verdict + 105
        )
    impact = verdict + (46 if quick else 64)
    return dict(
        verdict=verdict,
        look=verdict + (4 if quick else 6),
        wind=verdict + (13 if quick else 28),
        impact=impact,
        ready=impact + 60,
    )


def foley(audio, event, sr, rng):
    """Mix a single whoosh and synchronous snap only after a failed verdict."""
    if "impact" not in event:
        return
    for offset, dur, freq, gain in (
        (-17, 0.31, 720, 0.018),
        (0, 0.12, 4300, 0.083),
        (0, 0.21, 390, 0.062),
    ):
        s = np.arange(round(dur * sr)) / sr
        y = sosfilt(butter(2, freq, fs=sr, output="sos"), rng.standard_normal(len(s)))
        env = np.sin(np.pi * s / dur) ** 3 if offset < 0 else np.exp(-55 * s)
        q = round((event["impact"] + offset) * sr / FPS)
        audio[q : q + len(y)] += gain * env * y


def bow_clip(x, n, sr):
    if n == len(x):
        return x / 32768.0, 1
    # Crossfade repeated excerpts; finish the release within the verdict frame.
    fade = round(0.032 * sr)
    strokes = int(np.ceil(n / (len(x) - fade)))
    step = n / strokes
    clip = np.zeros(n)
    ramp = np.sin(np.linspace(0, np.pi / 2, fade))
    for j in range(strokes):
        a, b = round(j * step), min(n, round((j + 1) * step) + fade)
        piece = x[: b - a] / 32768.0
        piece[:fade] *= ramp
        piece[-fade:] *= ramp[::-1]
        clip[a:b] += piece
    return clip, strokes


def render_reference(folder, trials=None):
    """Re-simulate only selected saved strokes in a temporary workspace."""
    from .physics import Rig, Stroke
    from .train import record

    reference = Path(__file__).resolve().parents[1] / "evidence" / "training.json"
    data = json.loads(reference.read_text(encoding="utf8"))
    records = {t["id"]: t for t in data["trials"]}
    for trial in set(trials or [r[2] for r in TAKES]):
        if trial not in records:
            raise ValueError(f"Trial {trial} was not recorded")
        t = records[trial]
        t["rows"][0] = record(
            folder, f"t{trial:03d}_0", Stroke(**t["stroke"]), Rig(**t["rows"][0]["rig"])
        )
    data["trials"] = [
        t for t in records.values() if (folder / f"t{t['id']:03d}_0.wav").is_file()
    ]
    (folder / "training.json").write_text(json.dumps(data), encoding="utf8")


def montage(folder, trials=None):
    """Use the four-shot edit or any sequence of complete, uncut standard trials."""
    data = json.loads((folder / "training.json").read_text(encoding="utf8"))
    sr = data["audio_hz"]
    uncut = trials is not None
    records = {t["id"]: t for t in data["trials"]}
    if uncut and not trials:
        raise ValueError("Choose at least one trial")
    selected = trials if uncut else [r[2] for r in TAKES]
    rows, clips = [], []
    cursor = 0
    for i, trial in enumerate(selected):
        if trial not in records:
            raise ValueError(f"Trial {trial} was not recorded")
        t = records[trial]
        r = t["rows"][0]
        key = r["key"]
        if key != f"t{trial:03d}_0":
            raise ValueError("Unexpected standard trial key")
        rate, x = wavfile.read(folder / (key + ".wav"))
        if rate != sr or hashlib.sha256(x.tobytes()).hexdigest() != r["pcm_hash"]:
            raise ValueError(f"Incorrect audio {key}")
        # Re-analyse the original recording, before any cut, gain or foley.
        metrics, ear = listen(x / 32767.0, sr, data["target"])
        with np.load(folder / (key + ".npz")) as f:
            tr = f["trace"][::10]
            pos = tr[:, 8]
            # A zero plunge brings the hair and string surfaces together.
            gap = np.maximum(0, tr[:, 3] - r["rig"]["height"]) * (154 / 0.33)
        if uncut:
            start, stop, marks = cursor, cursor + len(x) / sr, 12
        else:
            start, stop, _, marks = TAKES[i]
        event = reaction(metrics["passed"], stop, quick=(not uncut and marks == 8))
        cursor = (event["ready"] + 4) / FPS
        clip, strokes = bow_clip(x, round((stop - start) * sr), sr)
        clips.append(clip)
        rows.append(
            dict(
                start=start,
                stop=stop,
                trial=trial,
                marks=marks,
                key=key,
                rule=t["rule"],
                audio=metrics,
                stroke=t["stroke"],
                strokes=strokes,
                pos=pos.round(6).tolist(),
                gap=gap.round(5).tolist(),
                bridge=tr[:, 6].round(6).tolist(),
                ear=ear[:, :3].round(4).tolist(),
                event=event,
            )
        )
    duration = cursor if uncut else END
    audio = np.zeros(round(duration * sr))
    rng = np.random.default_rng(117)
    for row, clip in zip(rows, clips, strict=True):
        k = round(row["start"] * sr)
        audio[k : k + len(clip)] += clip
        foley(audio, row["event"], sr, rng)
    gain = min(1.32, 0.98 / max(1e-9, float(np.max(np.abs(audio)))))
    mix = np.round(audio * gain * 32767).astype("<i2")
    return dict(
        duration=duration,
        takes=rows,
        sr=sr,
        target=data["target"],
        pcm=b64(mix),
        fps=FPS,
        uncut=uncut,
    ), mix


def retry_examples(folder):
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


def build(folder, out, lab=False, wav=None, film=None, trials=None):
    if film and trials is not None:
        raise ValueError("A fixed film cannot represent custom trial order")
    data, audio = montage(folder, trials)
    if wav:
        wavfile.write(wav, data["sr"], audio)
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
    if lab:
        if (folder / "robust" / "summary.json").is_file():
            data["retries"] = retry_examples(folder)
        labdata = base64.b64encode((folder / "MonoBow.html").read_bytes()).decode(
            "ascii"
        )
    else:
        labdata = ""
    out.write_text(
        template.replace("@@LAB@@", labdata).replace(
            "@@DATA@@",
            json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
                "<", r"\u003c"
            ),
        ),
        encoding="utf8",
    )
    print(out, out.stat().st_size)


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
    parser.add_argument(
        "--trials",
        type=int,
        nargs="+",
        help="Replay full standard recordings in this order",
    )
    parser.add_argument("--lab", action="store_true")
    parser.add_argument("--wav", type=Path)
    args = parser.parse_args()
    if args.folder is None:
        if args.lab:
            parser.error("--lab requires a training folder with MonoBow.html")
        with tempfile.TemporaryDirectory() as tmp:
            args.folder = Path(tmp)
            render_reference(args.folder, args.trials)
            build(**vars(args))
    else:
        build(**vars(args))
