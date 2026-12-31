"""Package the independent, shot-based studio view from a measured training run."""

import argparse
import base64
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from .build import WEB, b64

END = 22.05
# Editorial time, sounding interval, real trial, number of exercise markers.
TAKES = [
    (0, 1.79, 3, 4),
    (3.86, 6.67, 14, 8),
    (8.55, 12.91, 16, 12),
    (15.05, 20.39, 32, 12),
]


def montage(folder):
    data = json.loads((folder / "training.json").read_text(encoding="utf8"))
    sr = data["audio_hz"]
    audio = np.zeros(round(END * sr))
    rows = []
    rng = np.random.default_rng(117)
    for i, (start, stop, trial, marks) in enumerate(TAKES):
        t = data["trials"][trial - 1]
        r = t["rows"][0]
        key = r["key"]
        rate, x = wavfile.read(folder / (key + ".wav"))
        if rate != sr or hashlib.sha256(x.tobytes()).hexdigest() != r["pcm_hash"]:
            raise ValueError(f"Incorrect audio {key}")
        if r["audio"]["passed"] != (i == 3):
            raise ValueError("The edit is for the included seed 17 training run")
        with np.load(folder / (key + ".npz")) as f:
            trace = f["trace"]
            ear = f["listener"]
        # Preserve pitch and temporal variation. Rebow on long shots, with
        # equal-power crossfades between successive excerpts of the same take.
        n = round((stop - start) * sr)
        strokes = int(np.ceil(n / (len(x) - int(0.12 * sr))))
        step = n / strokes
        fade = round(0.032 * sr)
        clip = np.zeros(n + fade)
        for j in range(strokes):
            a, b = round(j * step), round((j + 1) * step) + fade
            piece = x[: b - a] / 32768.0
            ramp = np.sin(np.linspace(0, np.pi / 2, fade))
            piece[:fade] *= ramp
            piece[-fade:] *= ramp[::-1]
            clip[a:b] += piece
        k = round(start * sr)
        audio[k : k + len(clip)] += clip
        if i < 3:
            # Non-tonal foley on a separate bus, never sent to the listener.
            for dt, dur, freq, gain in (
                (0.67, 0.38, 720, 0.014),
                (0.943, 0.12, 4300, 0.083),
                (0.95, 0.21, 390, 0.062),
            ):
                s = np.arange(round(dur * sr)) / sr
                y = sosfilt(
                    butter(2, freq, fs=sr, output="sos"), rng.standard_normal(len(s))
                )
                env = np.sin(np.pi * s / dur) ** 3 if dt < 0.9 else np.exp(-55 * s)
                q = round((stop + dt) * sr)
                audio[q : q + len(y)] += gain * env * y
        pos = trace[::10, 8]
        rows.append(
            dict(
                start=start,
                stop=stop,
                trial=trial,
                marks=marks,
                key=key,
                rule=t["rule"],
                audio=r["audio"],
                stroke=t["stroke"],
                strokes=strokes,
                pos=pos.round(6).tolist(),
                ear=ear[:, :3].round(4).tolist(),
            )
        )
    mix = np.round(np.clip(audio * 1.32, -1, 0.99995) * 32767).astype("<i2")
    return dict(
        duration=END, takes=rows, sr=sr, target=data["target"], pcm=b64(mix)
    ), mix


def build(folder, out, lab=False, wav=None, film=None):
    data, audio = montage(folder)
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
        labdata = base64.b64encode((folder / "MonoBow.html").read_bytes()).decode(
            "ascii"
        )
    else:
        labdata = ""
    out.write_text(
        template.replace("@@LAB@@", labdata).replace(
            "@@DATA@@", json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        ),
        encoding="utf8",
    )
    print(out, out.stat().st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, default=Path("MonoBow-Studio.html"))
    parser.add_argument("--film", type=Path)
    parser.add_argument("--lab", action="store_true")
    parser.add_argument("--wav", type=Path)
    build(**vars(parser.parse_args()))
