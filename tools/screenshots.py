"""Capture the README from the actual integrated dashboard in Chromium."""

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


def capture_grip(p, out):
    """Both the recital and a new score must have a usable right-hand view."""
    p.set_viewport_size({"width": 1536, "height": 1404})
    p.evaluate(
        "recital=true;seek(firstFinal.start + (notes.length === 94 ? 79.25 : 0.5));view(0)"
    )
    assert p.evaluate("""current.run && current.bowForce && !$('gripPanel').hidden &&
        $('armPanel').getBoundingClientRect().bottom <= innerHeight &&
        Array.from({length:5}, (_,i)=>parseFloat($('grip'+i).textContent)).every(Number.isFinite)""")
    slug = "free" if p.evaluate("!!DATA.free_safety") else "grip"
    if slug == "free":
        assert p.evaluate("""Number.isFinite(parseFloat($('gripSlip').textContent))
          && $('stageLabel').textContent.includes('自由运弓')""")
    if p.evaluate("!!DATA.pad_safety"):
        slug = "steady"
        assert p.evaluate("""$('policy').textContent.includes('任一指腹卸力') &&
            $('model').textContent.includes('单指最低受力')""")
    if p.evaluate("!!DATA.pickup"):
        slug = "seek" if p.evaluate("!!DATA.pickup.search") else "pickup"
    if slug == "seek" and p.evaluate("!!DATA.pickup.posture"):
        slug = "recital" if p.evaluate("DATA.pickup.rack_seed != null") else "orient"
    p.screenshot(path=out / f"{slug}-stage.jpg", quality=95)
    if slug == "recital":
        # The final pre-roll must never expose the preceding practice
        # note, including on pause, seek and playback-rate changes.
        p.click("#recital")
        p.evaluate("seek(startTime())")
        assert p.evaluate("""current===firstFinal && recital &&
            !$('acquisition').hidden && $('seekPhase').textContent==='深度扫描' &&
            $('prev').disabled && $('lastMiss').disabled &&
            Math.abs(endTime()-startTime()-pickupTime-notes.reduce((s,n)=>s+n.duration,0)) < 1e-6""")
        p.evaluate("seek(firstFinal.start - 0.3, true)")
        p.wait_for_function("position >= firstFinal.start && $('acquisition').hidden")
        assert p.evaluate("current.run && running && $('phase').textContent==='运弓'")
        p.evaluate("seek(endTime())")
        assert p.evaluate("""current===takes.at(-1) && $('session').textContent.includes('完整通过') &&
            $('next').disabled && !running""")
        p.evaluate("seek(firstFinal.start + 0.5)")
    p.click("#views button:nth-child(6)")
    p.mouse.move(0, 0)
    assert p.evaluate(
        "camera === 7 && document.querySelector('#views .on').textContent === '握弓'"
    )
    p.locator("#space").screenshot(path=out / f"{slug}-close.jpg", quality=95)
    if slug in ("pickup", "seek", "orient", "recital"):
        p.click("#pickup")
        p.mouse.move(0, 0)
        assert p.evaluate("!recital && running && camera===7")
        p.wait_for_function("position > 0.02 || !running", timeout=15000)
        assert p.evaluate(
            "running && position>0 && !$('sceneTag').textContent.includes('演奏准备')"
        )
        p.evaluate("seek(-pickupTime);view(5)")
        assert p.evaluate("""$('phase').textContent==='弓架承托' &&
            parseFloat($('gripSlip').textContent)>50 &&
            Array.from({length:5}, (_,i)=>parseFloat($('grip'+i).textContent)).every(n=>n===0)""")
        if slug in ("seek", "orient", "recital"):
            assert p.evaluate("""!$('acquisition').hidden && $('seekPhase').textContent==='深度扫描' &&
                document.querySelectorAll('#searchTrials button').length===DATA.pickup.training.length""")
            p.evaluate("seek(-pickupTime + .15)")
            if slug in ("orient", "recital"):
                p.evaluate(
                    "seek(-pickupTime + DATA.pickup.events.grasp / DATA.pickup.hz - .13)"
                )
                assert "可行姿态" in p.inner_text("#scanCount")
            p.screenshot(path=out / f"{slug}-scan.jpg", quality=96)
            p.click("#searchTrials button:first-child")
            assert p.evaluate(
                "$('trialDetail').textContent.includes('第 1 轮') && !running"
            )
            p.evaluate("seek(-pickupTime + DATA.pickup.events.grasp / DATA.pickup.hz)")
        else:
            p.evaluate("seek(-pickupTime + .2)")
        p.locator("#space").screenshot(path=out / f"{slug}-rest.jpg", quality=96)
        p.evaluate(
            "seek(-pickupTime + (DATA.pickup.events ? DATA.pickup.events.free / DATA.pickup.hz + .08 : .77))"
        )
        assert p.evaluate("""$('phase').textContent==='持弓' &&
            Array.from({length:5}, (_,i)=>parseFloat($('grip'+i).textContent)).every(n=>n>0)""")
    if slug in ("seek", "orient", "recital"):
        p.evaluate("seek(.2)")
        assert p.evaluate(
            "$('acquisition').hidden && !document.querySelector('.front .ear').hidden"
        )
    failed = p.evaluate("takes.find(r=>r.event.impact!=null)?.event.impact")
    if failed is None:
        return
    p.evaluate("frame=>{recital=false;seek(frame/fps)}", failed + 7)
    assert p.inner_text("#phase") == "受击"
    assert p.evaluate(
        "parseFloat($('waistRoll').textContent) <= -6 && document.querySelector('#views .on').textContent === '全景'"
    )
    p.locator("#space").screenshot(path=out / f"{slug}-reaction.jpg", quality=95)
    p.evaluate("frame=>seek(frame/fps)", failed + 25)
    assert p.evaluate("parseFloat($('waistRoll').textContent)>0")
    p.evaluate("seek(current.event.ready/fps)")
    assert p.evaluate(
        "parseFloat($('waistRoll').textContent)===0 && document.querySelector('#views .on').textContent === '握弓'"
    )

    if slug in ("steady", "pickup", "seek", "orient", "recital"):
        # Compare a failed mechanical trial with the next, audible attempt.
        verdict = p.evaluate("""() => {
            const r = takes.find(x => x.unloaded_steps > 0 && x.audio.passed);
            if (!r) return true;
            seek(r.stop + 0.001);
            return !r.event.impact && decision(r) === '指腹卸力' &&
              $('alternatives').textContent.includes('卸力 ' + r.unloaded_steps + ' 步');
        }""")
        assert verdict
        p.evaluate("""() => {
            recital=true;
            const r=takes.find(x=>x.run && x.bow.brace);
            if (r) seek(r.start + 0.06);
        }""")
        assert p.evaluate(
            "!current.bow.brace || $('gripState').textContent==='换弦增握中'"
        )
        if p.evaluate("!!current.bow.brace"):
            p.screenshot(path=out / f"{slug}-brace.jpg", quality=95)


def capture(lab, out, exe=None):
    out.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=exe,
            args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        p = browser.new_page(viewport={"width": 1480, "height": 1040})
        p.set_default_timeout(90000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(lab.resolve().as_uri())
        if p.locator("#recital").count():
            p.wait_for_function("!!stage && !!firstFinal")
            p.evaluate("document.fonts.ready.then(()=>true)")
            if p.evaluate("!!DATA.hand_geometry?.grip"):
                capture_grip(p, out)
                browser.close()
                if errors:
                    raise RuntimeError(errors)
                return
            if p.evaluate("!!DATA.hand_geometry"):
                dual = p.evaluate("!!DATA.hand_geometry.arms")
                landing = p.evaluate("!!firstFinal.bowForce")
                slug = "dual-v2" if landing else "dual-v1" if dual else "dex"
                height = 1298 if landing else 1196 if dual else 1096
                p.set_viewport_size({"width": 1536, "height": height})
                if landing:
                    p.evaluate("recital=true;seek(firstFinal.start+79.25);view(2)")
                    assert p.evaluate(
                        "current.index===78 && current.hand.wire && !$('peakSeek').disabled"
                    )
                else:
                    p.evaluate("recital=true;seek(firstFinal.start+78.25);view(2)")
                    assert p.evaluate("current.index===78 && current.hand.wire==='D'")
                print(
                    p.evaluate(
                        "[current.bow.finger,$('force').textContent,$('support').textContent]"
                    )
                )
                if dual:
                    assert p.evaluate(
                        "!$('armPanel').hidden && $('armPanel').getBoundingClientRect().bottom <= innerHeight"
                    )
                    p.evaluate("view(1)")
                    p.locator("#space").screenshot(
                        path=out / f"{slug}-side.jpg", quality=95
                    )
                    p.evaluate("view(2)")
                p.screenshot(path=out / f"{slug}.jpg", quality=95)
                if landing:
                    p.evaluate("view(0)")
                    p.screenshot(path=out / f"{slug}-stage.jpg", quality=95)
                for index, suffix in [(3, "fingers"), (4, "thumb")]:
                    p.evaluate("index => view(index)", index)
                    p.locator("#space").screenshot(
                        path=out / f"{slug}-{suffix}.jpg", quality=95
                    )
                p.evaluate(
                    "recital=false;view(0);seek(takes.find(r=>r.event.impact!=null).event.impact/fps)"
                )
                assert p.inner_text("#phase") == "触肩"
                if landing:
                    p.evaluate("seek((current.event.impact + 7) / fps)")
                    assert p.inner_text("#phase") == "受击"
                    assert p.evaluate(
                        "stage.scene.getObjectByName('body').parent.rotation.z < -.1"
                    )
                    p.screenshot(path=out / f"{slug}-reaction.jpg", quality=95)
                    p.evaluate("seek(current.event.impact / fps)")
                p.click("#full")
                p.mouse.move(0, 0)
                p.wait_for_function(
                    "!!document.fullscreenElement || !!document.querySelector('.expanded')"
                )
                p.locator("#space").screenshot(
                    path=out / f"{slug}-wide.jpg", quality=95
                )
                browser.close()
                if errors:
                    raise RuntimeError(errors)
                return
            if p.evaluate("!!DATA.violin"):
                p.evaluate("recital=true;seek(firstFinal.start+30.83)")
                assert p.evaluate("current.index===29 && current.hand.wire==='G'")
                p.screenshot(path=out / "ode.jpg", quality=93, full_page=True)
                p.click("#views button:nth-child(4)")
                p.mouse.move(0, 0)
                p.locator("#space").screenshot(path=out / "shift.jpg", quality=94)
                browser.close()
                if errors:
                    raise RuntimeError(errors)
                return
            if p.evaluate("DATA.physical"):
                p.evaluate("seek(firstFinal.start+4.55)")
                p.screenshot(path=out / "twinkle.jpg", quality=93, full_page=True)
                p.click("#views button:nth-child(4)")
                p.locator("#space").screenshot(path=out / "fingertips.jpg", quality=94)
                browser.close()
                if errors:
                    raise RuntimeError(errors)
                return
            p.evaluate("seek(firstFinal.start+9.35)")
            assert p.evaluate("current.index===7 && current.run===finalRun")
            p.screenshot(path=out / "melody.jpg", quality=94, full_page=True)
            browser.close()
            if errors:
                raise RuntimeError(errors)
            return
        p.wait_for_function("!!stage.pose && train.length===40 && queue.length===120")
        p.evaluate("document.fonts.ready.then(()=>true)")
        p.click("#marks button:last-child")
        p.mouse.move(0, 0)
        assert p.inner_text("#pitch") == "439.98"
        p.screenshot(path=out / "learning.jpg", quality=94, full_page=True)
        p.locator("#space").screenshot(path=out / "studio.jpg", quality=93)
        p.evaluate("choose(15,0);seek(current.event.impact/60)")
        assert p.inner_text("#phase") == "触肩"
        p.locator("#space").screenshot(path=out / "contact.jpg", quality=93)
        p.evaluate("setView(2);seek(1)")
        p.locator("#space").screenshot(path=out / "bridge.jpg", quality=93)
        p.evaluate("setView(0);playEntry(queue.length-1);seek(duration)")
        assert "击打 62" in p.inner_text("#tally")
        p.locator(".history").screenshot(path=out / "feedback.jpg", quality=94)
        browser.close()
    if errors:
        raise RuntimeError(errors)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("lab", type=Path)
    p.add_argument("--out", type=Path, default=Path("docs/media"))
    p.add_argument("--exe")
    capture(**vars(p.parse_args()))
