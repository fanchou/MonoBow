"""Capture the interactive Ode dashboard on the audio clock.

Chromium runs the actual lab HUD and positions the scene. Pass its mesh
batches, uniforms and exact camera matrices to the same EGL renderer as the
studio movie. This avoids dropped frames on machines with software WebGL.
"""

import argparse
import base64
import io
import json
import os
import struct
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from scipy.io import wavfile


def pack(data):
    raw = json.dumps(data).encode()
    return struct.pack("<I", len(raw)) + raw


def draw(p, buf):
    return p.evaluate(
        """async src=>{
 const im=new Image(); im.src='data:image/jpeg;base64,'+src; await im.decode();
 surface.getContext("2d").drawImage(im,0,0,surface.width,surface.height);
 }""",
        base64.b64encode(buf.getvalue()).decode(),
    )


def shots(lesson, fps, full=False):
    """Choose practice and matching recital shots directly from trial events."""
    if (
        not lesson.get("free_safety")
        or not lesson["passed"]
        or len(lesson["notes"]) != 94
    ):
        raise ValueError("Requires a certified free-bow Ode")
    rows = lesson["rows"]
    final = next(r["start"] for r in rows if r["run"]) / 60
    lead_in = []
    if lesson.get("pickup"):
        prep = lesson["pickup"]["steps"] / lesson["pickup"]["hz"]
        lead_in = [(-prep, prep, 7), (0, 1, 1)]
        # Follow a grip correction and its subsequent sound correction.
        for a, b, c in zip(rows, rows[1:], rows[2:], strict=False):
            if (
                a.get("unloaded_steps")
                and not b.get("unloaded_steps")
                and a["event"].get("impact") is not None
                and b["event"].get("impact") is not None
                and c.get("selected")
                and a["index"] == b["index"] == c["index"]
            ):
                lead_in.append(
                    (
                        a["start"] / 60,
                        (c["start"] - a["start"]) / 60 + c["bow"]["duration"],
                        1,
                    )
                )
                if not full:
                    replay = next(
                        r["start"] / 60
                        for r in rows
                        if r["run"] and r["index"] == c["index"]
                    )
                    replay = min(replay, final + 92)
                    return lead_in + [(replay, 2, 4), (replay + 2, 2, 2)]
                break
        if not full:
            return lead_in + [(final, 2, 4), (final + 2, 2, 2)]
        # One minute of practice, ending on the transition to the recital.
        # Anchor cuts to accepted trials and to the observed grip failure.
        accepted = [r["start"] / 60 for r in rows if r.get("selected")]
        if len(accepted) == 94 and len(lead_in) == 3 and final > 60:
            correction = lead_in[-1][0]
            lead_in = [
                (-prep, prep, 7),
                (0, 6, 1),
                (accepted[2], 6, 3),
                (accepted[14], 7, 1),
                (accepted[46], 9, 7),
                (max(0, correction - 2.5), 12, 1),
                (accepted[82], 10, 4),
            ]
            tail = 60 - sum(round(d * fps) for _, d, _ in lead_in) / fps
            lead_in.append((final - tail, tail, 1))
    elif lesson.get("pad_safety") and not full:
        # Show a musical error and a mechanical retry in one continuous
        # practice excerpt, then the same passage from the certified take.
        retries = [
            j
            for j, row in enumerate(rows[2:-2], 2)
            if row.get("unloaded_steps")
            and row["audio"]["passed"]
            and rows[j + 1].get("selected")
            and rows[j + 1]["index"] == row["index"]
            and rows[j - 1].get("selected")
            and rows[j - 2]["event"].get("impact") is not None
        ]
        if retries:
            j = max(retries, key=lambda i: rows[i]["unloaded_steps"])
            crossing = rows[j]["start"] / 60
            lead = int((crossing - rows[j - 2]["start"] / 60) * fps + 1e-8) / fps
            replay = next(
                r["start"] / 60
                for r in rows
                if r["run"] and r["index"] == rows[j - 1]["index"]
            )
            return [
                (crossing - lead, lead, 1),
                (crossing, rows[j + 2]["start"] / 60 - crossing, 7),
                (replay, min(4, final + 96 - replay), 2),
            ]

    if not lead_in:
        for j, row in enumerate(rows[:-1]):
            retry = rows[j + 1]
            if (
                row["event"].get("impact") is not None
                and retry.get("selected")
                and retry["index"] == row["index"]
                and row["bow"]["duration"] == 1
            ):
                start = row["start"] / 60
                duration = retry["start"] / 60 - start + retry["bow"]["duration"]
                lead_in.append((start, duration, 1))
                break
    if full:
        return lead_in + [
            (final + t, min(4, 96 - t), c)
            for t, c in zip(
                range(0, 96, 4),
                [
                    2,
                    7,
                    3,
                    1,
                    2,
                    3,
                    4,
                    2,
                    1,
                    2,
                    7,
                    3,
                    1,
                    3,
                    2,
                    4,
                    1,
                    7,
                    2,
                    3,
                    4,
                    3,
                    2,
                    1,
                ],
                strict=True,
            )
        ]
    return lead_in + [
        (final, 4, 2),
        (final + 4, 3, 7),
        (final + 7, 4, 3),
        (final + 11, 2, 4),
        (final + 13, 3, 2),
    ]


def film(source, dest, exe, full=False, fps=15, samples=4):
    from playwright.sync_api import sync_playwright

    from tools.studio_film import Film

    os.environ["LP_NUM_THREADS"] = "1"
    dest.mkdir(parents=True, exist_ok=False)
    lesson = json.loads((source.parent / "lesson.json").read_text())
    sequence = shots(lesson, fps, full)
    final = next(r["start"] for r in lesson["rows"] if r["run"]) / 60
    sr, audio = wavfile.read(source.parent / "lesson.wav")
    if sr % fps:
        raise ValueError("Choose a frame rate dividing the sampling rate")
    rate, recital = wavfile.read(source.parent / "performance.wav")
    at = round(final * sr)
    if rate != sr or not np.array_equal(recital, audio[at : at + len(recital)]):
        raise ValueError("Audio clock mismatch")
    wav = []
    timeline = []
    for t, d, cam in sequence:
        n = round(d * fps)
        if t < 0:
            wav.append(np.zeros(n * (sr // fps), dtype=audio.dtype))
        else:
            wav.append(audio[round(t * sr) : round(t * sr) + n * (sr // fps)])
        timeline.extend([(t + k / fps, cam, t >= final) for k in range(n)])
    wavfile.write(dest / "audio.wav", sr, np.concatenate(wav))
    print("sequence", sequence, len(timeline), flush=True)
    with ExitStack() as stack:
        work = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        # Substitute only the rasterizer. The viewer still computes every pose.
        html = source.read_bytes().replace(
            b"stage = setupStudio(surface, true);",
            b"""THREE.WebGLRenderer=class{
   setClearColor(){} setRenderTarget(){} render(){} setSize(w,h){surface.width=w;surface.height=h;}
  };stage=setupStudio(surface,true);""",
        )
        path = work / "record.html"
        path.write_bytes(html)
        del html
        pw = stack.enter_context(sync_playwright())
        browser = pw.chromium.launch(
            executable_path=exe,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
        )
        stack.callback(browser.close)
        p = browser.new_page(viewport={"width": 1280, "height": 960})
        p.set_default_timeout(120000)
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(path.as_uri())
        p.add_style_tag(
            content=""".top{height:53px} main.wrap {padding-top:10px} .song {margin-bottom:10px}
  #transport,#tools{display:none} .front{height:536px!important}
  #pressurePanel:not([hidden]),.handPanel:not([hidden]){margin-top:9px;padding:9px 20px}
  .handPanel b{margin-top:3px}#handPanel:not([hidden]){display:none}
  #pressurePanel:not([hidden]){padding-block:6px}.ear{padding-block:13px}
  .wrap{width:97%}.front{gap:12px}#gripPanel{background:#151f29}"""
        )
        p.wait_for_function("!!firstFinal && !!stage")
        cfg = p.evaluate("""()=>{draw();window.nodes=[];stage.scene.traverse(o=>{if(o.isMesh)nodes.push(o)});
   window.attrs=o=>["position","normal","tint","wood"].map(k=>o.geometry.attributes[k].array);
   window.encode=arrays=>{let s=''; for(const a of arrays){const b=new Uint8Array(a.buffer,a.byteOffset,a.byteLength);
   for(let i=0;i<b.length;i+=32768)s+=String.fromCharCode(...b.subarray(i,i+32768))}return btoa(s)};
   return {sun:stage.scene.overrideMaterial.uniforms.sun.value.toArray(),vshader,fshader:"#define LAB_STAGE\\n"+fshader,
   sizes:nodes.map(o=>[o.geometry.attributes.position.count,o.geometry.index.array.length])}
   }""")
        print(
            "dashboard",
            p.evaluate(
                '[surface.width,surface.height,$("armPanel").getBoundingClientRect().bottom,$("pressurePanel").getBoundingClientRect().bottom]'
            ),
            flush=True,
        )
        stream = io.BytesIO(pack(cfg))
        stream.seek(0, 2)
        for i in range(0, len(cfg["sizes"]), 12):
            stream.write(
                base64.b64decode(
                    p.evaluate(
                        "i=>encode(nodes.slice(i,i+12).flatMap(o=>[new Uint32Array(o.geometry.index.array),...attrs(o)]))",
                        i,
                    )
                )
            )
        stream.seek(0)
        w, h = p.evaluate("[surface.width,surface.height]")
        render = Film(stream, w, samples, height=h, background=(0.09, 0.134, 0.19))
        cdp = p.context.new_cdp_session(p)
        ts = time.monotonic()
        for i, item in enumerate(timeline):
            f = dest / f"{i:05}.jpg"

            data, tail = p.evaluate(
                """([t,c,whole])=>{
   camera=c;recital=whole;position=t;drawFrame();
   stage.scene.updateMatrixWorld(true);
   const visible=o=>!o||(o.visible&&visible(o.parent));
   return [{t,models:nodes.map(o=>visible(o)?o.matrixWorld.toArray():null),view:stage.camera.matrixWorldInverse.toArray(),proj:stage.camera.projectionMatrix.toArray()},encode(attrs(nodes.at(-1)))];
   }""",
                item,
            )
            render.pipe = io.BytesIO(pack(data) + base64.b64decode(tail))
            buf = io.BytesIO()
            render.render().save(buf, "JPEG", quality=96, subsampling=0)
            draw(p, buf)
            raw = cdp.send(
                "Page.captureScreenshot",
                dict(format="jpeg", quality=94, optimizeForSpeed=True),
            )["data"]
            if errors:
                raise RuntimeError(errors)
            f.write_bytes(base64.b64decode(raw))
            if i % 30 == 0:
                print(i, time.monotonic() - ts, flush=True)
        print("done", len(timeline), time.monotonic() - ts, flush=True)
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-framerate",
            str(fps),
            "-i",
            str(dest / "%05d.jpg"),
            "-i",
            str(dest / "audio.wav"),
            "-c:v",
            "libx264",
            "-crf",
            "17",
            "-threads",
            "1",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(dest / "movie.mp4"),
        ],
        check=True,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "source",
        type=Path,
        help="Free, Steady or Pickup HTML next to the lesson outputs",
    )
    cli.add_argument(
        "dest", type=Path, help="Fresh frame directory; includes movie.mp4"
    )
    cli.add_argument("--exe", help="Chromium executable")
    cli.add_argument("--full", action="store_true", help="Include the complete recital")
    cli.add_argument("--fps", type=int, choices=[12, 15, 20, 24, 30, 60], default=15)
    cli.add_argument("--samples", type=int, choices=[0, 2, 4], default=4)
    film(**vars(cli.parse_args()))
