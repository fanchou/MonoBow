"""Capture the README images from the offline players with Chromium."""

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


def capture(studio, lab, out, exe=None):
    out.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=exe,
            args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        page = browser.new_page(viewport={"width": 1480, "height": 1040})
        page.set_default_timeout(90000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(studio.resolve().as_uri())
        page.wait_for_function("engine !== null && edit.takes.length === 4")
        page.evaluate("document.fonts.ready.then(()=>true)")
        # Use original frames and score overlay, without modifying any scene assets.
        for name, frame in [("studio", 1246), ("bridge", 549), ("contact", 837)]:
            page.evaluate("frame => seek(frame / edit.fps)", frame)
            page.locator("#stage").screenshot(path=out / f"{name}.jpg", quality=93)
        page.goto(lab.resolve().as_uri())
        page.wait_for_function("!!stage.camera && DATA.trials.length === 40")
        page.click("#marks button:last-child")
        page.mouse.move(0, 0)
        page.wait_for_function(
            'document.getElementById("pitch").textContent==="439.98"'
        )
        page.evaluate("document.fonts.ready.then(()=>true)")
        page.screenshot(path=out / "learning.jpg", quality=94, full_page=True)
        browser.close()
    if errors:
        raise RuntimeError(errors)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("studio", type=Path)
    p.add_argument("lab", type=Path)
    p.add_argument("--out", type=Path, default=Path("docs/media"))
    p.add_argument("--exe")
    capture(**vars(p.parse_args()))
