"""Capture the key rounds of the reference experiment, with unmodified timing."""

import argparse
import json
import math
import subprocess
import tempfile
import wave
from pathlib import Path

from playwright.sync_api import sync_playwright

# key, camera, on-screen annotation; audio and motion share the same trial ID.
CUTS = [
    ("t001_0", 0, "目标是稳住 A4。第一弓压得很重，100 帧里没有一帧合格。"),
    ("t002_0", 2, "听音器只读波形。降低弓压后，已能检测到 440 Hz。"),
    ("t003_0", 0, "沿用刚才奏效的调整方向，标准工况有 58 帧合格。"),
    ("t010_0", 1, "标准工况刚好达到 95 帧。再看同一动作换一根稍低的弦。"),
    ("t010_1", 2, "弦位降低 21 微米、摩擦减小。原来的动作只剩 40 帧合格。"),
    ("t015_0", 0, "候选动作得在三组工况下都过关。现在还差一组。"),
    ("t016_0", 0, "下一轮又换了薄弱环节。标准工况差一帧，仍然不通过。"),
    ("t017_0", 2, "第一次三组全部达标。接下来继续寻找更稳定、响度更合适的动作。"),
    ("t023_0", 1, "跳出局部范围，试试更大的弓压。三组仍能稳定发声。"),
    ("t026_0", 0, "第 26 轮再次刷新纪录。弓压和速度由学习器联合选择。"),
    ("t029_0", 2, "一次失败的探索。音高接近目标，但声音太轻，保留原来的优胜动作。"),
    ("t032_0", 0, "第 32 轮拿到最高综合分。标准工况测得 439.98 Hz，100 帧全部稳定。"),
    ("t040_0", 1, "40 轮搜索结束。冻结第 32 轮的动作，换到训练时没用过的环境。"),
    ("v01", 2, "固定网格测试 11 / 12 通过。这组低摩擦工况有 39 帧失稳。"),
    ("b17", 0, "随机扰动测试 23 / 24 通过。这里音量波动超限，音准合格也不能通过。"),
    ("t032_0", 0, "回听最佳动作。两秒持续段的音量标准差为 0.20 dB。"),
]


def generate(folder, output, exe=None, fps=16):
    data = json.loads((folder / "training.json").read_text(encoding="utf8"))
    if (
        data["champion"] != 32
        or data["seed"] != 17
        or len(data["trials"]) != 40
        or not data["force_regulation"]
    ):
        raise ValueError("captions require the bundled reference experiment")
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        audio = Path(tmp) / "audio.wav"
        with wave.open(str(audio), "wb") as y:
            y.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            for key, _, _ in CUTS:
                with wave.open(str(folder / (key + ".wav")), "rb") as w:
                    assert w.getnframes() == 60000 and w.getframerate() == 24000
                    y.writeframes(w.readframes(60000))
        b = p.chromium.launch(
            executable_path=exe,
            args=[
                "--enable-unsafe-swiftshader",
                "--use-angle=swiftshader",
                "--disable-dev-shm-usage",
            ],
        )
        page = b.new_page(viewport={"width": 1280, "height": 800})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(
            (folder / "MonoBow.html").resolve().as_uri() + "?film", timeout=120000
        )
        page.evaluate("document.fonts.ready")
        assert page.evaluate("!!stage.camera && typeof frame==='function'"), errors
        command = [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "image2pipe",
            "-vcodec",
            "mjpeg",
            "-framerate",
            str(fps),
            "-i",
            "pipe:0",
            "-i",
            str(audio),
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "16",
            "-c:a",
            "aac",
            "-b:a",
            "144k",
            "-movflags",
            "+faststart",
            str(output),
        ]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as enc:
            try:
                for k, (key, cam, caption) in enumerate(CUTS):
                    test = key[0] != "t"
                    i = (
                        int(key[1:3] if test else key[1:4])
                        - 1
                        + (12 if key[0] == "b" else 0)
                    )
                    rig = 0 if test else int(key[-1])
                    print(k + 1, len(CUTS), key, flush=True)
                    page.evaluate(
                        'v=>{rig=v; $("rig").selectedIndex=v; if(!testing)install(idx)}',
                        rig,
                    )
                    for j in range(int(2.5 * fps)):
                        t = j / fps
                        dx = 0.055 * math.sin(t * 1.25 - 0.8) if cam != 1 else 0
                        page.evaluate(
                            "a=>window.frame(...a)", [i, t, cam, caption, dx, test]
                        )
                        enc.stdin.write(page.screenshot(type="jpeg", quality=93))
                    if errors:
                        raise RuntimeError(errors)
            finally:
                enc.stdin.close()
                b.close()
        if enc.returncode:
            raise RuntimeError("encoding failed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--output", type=Path, default=Path("MonoBow.mp4"))
    ap.add_argument("--exe", help="Chromium executable path")
    args = ap.parse_args()
    generate(**vars(args))
