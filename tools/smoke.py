"""Optional end-to-end checks of the offline player and live mode with Chromium."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright


def studio_checks(p):
    """Seed 17 reference build including the lab and stress-test recordings."""
    p.wait_for_function(
        'engine!=null && document.querySelector("#events button")!==null'
    )
    p.click("#swing")
    p.wait_for_function("!playing && Math.abs(t - 201/60)<1e-6")
    p.click('#events button[data-frame="165"]')
    assert p.inner_text("#phase") == "触肩"
    p.click("#next")
    assert p.inner_text("#phase") == "受击"
    p.click("#prev")
    assert p.inner_text("#phase") == "触肩"
    p.click("#takes button:nth-child(4)")
    assert p.locator("#swing").count() == 0
    for frame, state in [(1216, "等待"), (1242, "通过")]:
        p.click(f'#events button[data-frame="{frame}"]')
        assert p.inner_text("#phase") == state
    assert p.locator("#caseList option").count() == 11
    p.select_option("#caseList", index=3)
    assert p.locator("#compare button").count() == 3
    p.click("#compare button:nth-child(1)")
    assert p.evaluate("example.source.buffer.duration==2.5 && !playing")
    p.click("#compare button:nth-child(2)")
    p.click("#compare button:nth-child(3)")
    assert p.evaluate("example.button.classList.contains('ok')")
    p.click("#compare button:nth-child(3)")
    assert p.evaluate("example===null")
    p.set_viewport_size({"width": 393, "height": 850})
    assert p.evaluate("document.body.scrollWidth<=innerWidth")
    p.click("#toLab")
    p.frame_locator("#lab").locator("canvas").first.wait_for(state="attached")
    p.click("#back")
    print("studio motion, contact, waits, retries, mobile layout and lab OK")


def main(html, exe, live=False, studio=False):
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
        elif studio:
            p.goto(html.resolve().as_uri())
            studio_checks(p)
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
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--studio", action="store_true")
    main(**vars(ap.parse_args()))
