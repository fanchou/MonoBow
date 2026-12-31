"""Optional end-to-end checks of the offline player and live mode with Chromium."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright


def main(html, exe, live=False):
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as td:
        b = pw.chromium.launch(
            executable_path=exe,
            args=["--disable-webgl"]
            if live
            else ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        p = b.new_page(viewport={"width": 1366, "height": 840})
        p.set_default_timeout(120000)
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        if live:
            child = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "monobow.live",
                    "--out",
                    td + "/run",
                    "--attempts",
                    "10",
                    "--no-browser",
                ],
                stdout=subprocess.PIPE,
                text=True,
            )
            try:
                url = child.stdout.readline().strip()
                p.goto(url)
                p.wait_for_selector("#follow")
                p.wait_for_function("train.length > 1")
                p.click("#follow")
                p.click("#marks button:first-child")
                assert p.evaluate("idx") == 0
                p.wait_for_function("!DATA.live")
                assert p.evaluate("train.length===10 && tests.length===36 && idx===0")
                assert p.evaluate('!document.getElementById("test").disabled')
                assert (Path(td) / "run" / "MonoBow.html").exists()
                print("live stream, incremental history and frozen validation OK")
            finally:
                child.terminate()
                child.wait(timeout=10)
        else:
            p.goto(html.resolve().as_uri())
            assert p.evaluate(
                "!!stage.camera && DATA.trials.length===40 && tests.length===36"
            )
            p.click("#marks button:last-child")
            assert p.inner_text("#pitch") == "439.98"
            assert p.inner_text("#hit") == "100 / 100"
            p.click("#views button:nth-child(3)")
            p.select_option("#rig", index=1)
            assert p.evaluate("current.key") == "t032_1"
            p.click("#auto")
            p.click("#play")
            p.wait_for_function('running && ctx.state==="running" && position>.1')
            assert p.evaluate(
                "src.buffer.length===60000 && src.buffer.sampleRate===24000"
            )
            p.click("#sound")
            assert p.evaluate("gain.gain.value===0")
            p.click("#test")
            assert p.inner_text("#hit") == "61 / 100"
            p.click("#marks button:last-child")
            assert p.inner_text("#jitter") == "1.90 dB"
            assert p.inner_text("#verdict") == "未达标"
            p.click("#info")
            assert p.locator("#help").is_visible()
            p.click("#close")
            p.click("#train")
            p.keyboard.press("ArrowRight")
            assert p.evaluate("idx===1")
            p.set_viewport_size({"width": 390, "height": 845})
            assert p.evaluate("document.body.scrollWidth<=390")
            print("offline 3D, audio, controls, camera, validation, mobile layout OK")
        b.close()
        assert not errors, errors


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", type=Path, default=Path("run/MonoBow.html"))
    ap.add_argument("--exe")
    ap.add_argument("--live", action="store_true")
    main(**vars(ap.parse_args()))
