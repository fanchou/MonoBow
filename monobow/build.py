"""Pack a complete audio/pose replay for a local browser. No network access."""

import argparse
import base64
import hashlib
import json
from importlib.metadata import distribution
from pathlib import Path

import numpy as np

from .feedback import FPS, recording, response
from .foley import foley
from .listener import GATES, TARGET
from .string import SR

WEB = Path(__file__).resolve().parent / "web"


def project_license():
    """Keep the MIT notice in standalone exports, including installed wheels."""
    source = WEB.parents[1] / "LICENSE"
    if source.is_file() and (source.parent / "pyproject.toml").is_file():
        return source.read_text(encoding="utf8")
    notice = distribution("monobow").read_text("licenses/LICENSE")
    if not notice:
        raise FileNotFoundError("MonoBow MIT notice missing")
    return notice


def b64(x):
    return base64.b64encode(x.tobytes()).decode("ascii")


def enrich(folder, row, sr, duration):
    pcm, tr, metrics, ear = recording(folder, row, sr, duration)
    # Match the training signal and keep the response outside the measurement.
    row["audio"] = metrics
    row["pcm"] = b64(pcm)
    row["motion"] = tr[:, :7].round(7).tolist()
    row["pos"] = tr[:, 8].round(6).tolist()
    row["ear"] = ear.round(5).tolist()
    event = row["event"] = response(metrics, duration)
    if not metrics["passed"]:
        seed = int.from_bytes(
            hashlib.sha256(row["key"].encode()).digest()[:8], "little"
        )
        if (
            row["key"].startswith("t")
            and row["key"][1:4].isdigit()
            and "_" in row["key"]
        ):
            trial, rig = row["key"][1:].split("_")
            seed = [117, int(trial), int(rig)]
        audio = np.zeros((event["ready"] + 3) * (sr // FPS))
        foley(audio, event, sr, np.random.default_rng(seed), FPS)
        row["tail"] = b64(np.rint(audio[round(duration * sr) :] * 32767).astype("<i2"))
    row["spec"] = spectrum(pcm)


def spectrum(pcm):
    # Hann window, 10 ms hop. 160 bins of 25 Hz, shared -86..-18 dBFS scale.
    w = np.hanning(960)
    windows = np.lib.stride_tricks.sliding_window_view(
        np.pad(pcm / 32768.0, (480, 479)), 960
    )[::240]
    a = np.abs(np.fft.rfft(windows * w))[:, :160] * 2 / w.sum()
    return b64(
        np.clip((20 * np.log10(a + 1.0e-10) + 86) * 255 / 68, 0, 255).astype("u1")
    )


def build(folder, out, mode="bows"):
    data = json.loads((folder / "training.json").read_text(encoding="utf8"))
    if data["target"] != TARGET or data["audio_hz"] != SR or data["gate"] != GATES:
        raise ValueError("Recording and listener settings differ")
    data["mode"] = mode
    if (folder / "robust" / "summary.json").is_file():
        from .studio import retry_examples

        data["retries"] = retry_examples(folder, dashboard=True)
    for r in (
        [r for t in data["trials"] for r in t["rows"]] + data["test"] + data["blind"]
    ):
        enrich(folder, r, data["audio_hz"], data["duration"])
    out.write_text(page(data), encoding="utf8")
    print(out, out.stat().st_size)


def page(data, *, melody=False):
    s = (WEB / ("melody.html" if melody else "index.html")).read_text(encoding="utf8")
    for filename in (
        "scene.html",
        "spectrum.js",
        *(("melody.js", "melody.css") if melody else ("app.js",)),
        "style.css",
        "vendor/three.min.js",
        "sculpt.js",
        "director.js",
        "score.js",
        "vendor/THREE-LICENSE.txt",
    ):
        s = s.replace(
            "@@" + filename + "@@",
            (WEB / filename)
            .read_text(encoding="utf8")
            .replace("</script", "<\\/script"),
        )
    s = s.replace(
        "@@DATA@@",
        # Keep the entire long recital payload one-byte in the browser.
        # A few Chinese labels otherwise double the size of all PCM and traces.
        json.dumps(
            data,
            separators=(",", ":"),
            ensure_ascii=bool(data.get("phrasing") or data.get("dexterous")),
        ).replace("<", r"\u003c"),
    )
    return s.replace("@@LICENSE@@", project_license())


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--out", type=Path, default=Path("MonoBow.html"))
    args = p.parse_args()
    build(args.folder, args.out)
