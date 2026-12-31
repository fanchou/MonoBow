"""Combine a clean 3D frame sequence, viewer score and the shared audio edit."""

import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from monobow.build import WEB  # noqa: E402
from monobow.studio import add_selection, montage  # noqa: E402


def score_frames(work, edit, width, fps, exe):
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=exe, args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        page = browser.new_page()
        page.set_content('<canvas id="roll"></canvas>')
        page.add_script_tag(content="const edit=" + json.dumps(edit))
        for name in ("director.js", "score.js"):
            page.add_script_tag(path=WEB / name)
        page.evaluate(f"roll.width={width};roll.height={round(width * 128 / 1100)}")
        states = page.evaluate(
            f"Array.from({{length:{round(fps * edit['duration'])}}},(_,i)=>scoreState(i/{fps}))"
        )
        cached = {}
        for index, state in enumerate(states):
            out = work / f"s{index:04d}.png"
            k = json.dumps(state)
            if k in cached:
                os.link(cached[k], out)
                continue
            png = page.evaluate(
                "s=>{paintScore(roll,s);return roll.toDataURL().split(',')[1]}", state
            )
            out.write_bytes(base64.b64decode(png))
            cached[k] = out
        print(len(cached), "distinct score states", flush=True)
        browser.close()


def encode(folder, frames, output, fps, exe, trials=None, mode=None):
    data, audio = montage(folder, trials, mode)
    token = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    config = json.loads((frames / "timeline.json").read_text())
    if config["digest"] != token or config["fps"] != fps or config["times"]:
        raise ValueError("Frame and audio timelines differ")
    del data["pcm"]
    n = round(data["duration"] * fps)
    for i in range(n):
        if not (frames / f"{i:04d}.jpg").is_file():
            raise FileNotFoundError(f"missing frame {i}")
    width, height = Image.open(frames / "0000.jpg").size
    if height * 16 != width * 9:
        raise ValueError("Use 16:9 frames")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        score_frames(work, data, width, fps, exe)
        wavfile.write(work / "mix.wav", data["sr"], audio)
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-stats",
                "-y",
                "-framerate",
                str(fps),
                "-i",
                frames / "%04d.jpg",
                "-framerate",
                str(fps),
                "-i",
                work / "s%04d.png",
                "-i",
                work / "mix.wav",
                "-filter_complex",
                "[0:v]scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p[base];[base][1:v]overlay=0:0:shortest=1[v]",
                "-map",
                "[v]",
                "-map",
                "2:a",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "16",
                "-pix_fmt",
                "yuv420p",
                "-colorspace",
                "bt709",
                "-color_trc",
                "bt709",
                "-color_primaries",
                "bt709",
                "-c:a",
                "aac",
                "-ar",
                "48000",
                "-b:a",
                "160k",
                "-movflags",
                "+faststart",
                "-metadata",
                f"title=MonoBow | Studio 07 | {data['mode']}",
                "-metadata",
                "comment=MonoBow https://github.com/fanchou/MonoBow | "
                "Heuristic learning https://x.com/Trinkle23897/status/2138156935421755597 | "
                "Visual inspiration https://x.com/0xfflock/status/2138420825946759246",
                output,
            ],
            check=True,
        )
    output.with_suffix(".timeline.json").write_text(
        json.dumps(
            dict(digest=token, film=hashlib.sha256(output.read_bytes()).hexdigest())
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("frames", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--fps", type=int, default=60)
    p.add_argument("--exe")
    add_selection(p)
    encode(**vars(p.parse_args()))
