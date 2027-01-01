"""Offline EGL rasterizer. Reuses the exact viewer geometry, motion and GLSL."""

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import moderngl as gl
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from monobow.studio import add_selection, montage  # noqa: E402


def packet(pipe):
    (n,) = struct.unpack("<I", pipe.read(4))
    return json.loads(pipe.read(n))


class Film:
    def __init__(self, pipe, width, samples, *, height=None, background=(0.985,) * 3):
        self.pipe = pipe
        self.c = c = gl.create_standalone_context(backend="egl")
        self.width, self.height = sz = width, height or width * 9 // 16
        self.background = background
        args = packet(pipe)
        self.sun = matrix(args["sun"])
        vertex = """#version 330
uniform mat4 projectionMatrix,modelViewMatrix,modelMatrix;
uniform mat3 normalMatrix;
in vec3 position,normal;
""" + args["vshader"].replace("varying", "out").replace("attribute", "in")
        frag = "#version 330\nout vec4 pixel;\n" + args["fshader"].replace(
            "varying", "in"
        ).replace("gl_FragColor", "pixel").replace("texture2D", "texture")
        self.shader = c.program(vertex_shader=vertex, fragment_shader=frag)
        self.depth = c.program(
            vertex_shader="""#version 330
uniform mat4 mvp;
in vec3 position;
void main(){gl_Position=mvp*vec4(position,1.0);}
""",
            fragment_shader="#version 330\nvoid main(){}",
        )
        self.shader["sun"].write(self.sun.T.copy())
        tex = self.tex = c.depth_texture((1536, 1536))
        tex.compare_func = ""
        tex.repeat_x = tex.repeat_y = False
        tex.filter = (gl.NEAREST, gl.NEAREST)
        self.dfb = c.framebuffer(depth_attachment=tex)
        self.fb = c.simple_framebuffer(sz, samples=samples)
        self.out = c.simple_framebuffer(sz)
        self.objs = []
        for n, nidx in args["sizes"]:
            idx = c.buffer(pipe.read(nidx * 4))
            vbo = [c.buffer(pipe.read(n * 12)) for _ in range(4)]
            vao = c.vertex_array(
                self.shader,
                [
                    (v, "3f", k)
                    for v, k in zip(
                        vbo, ("position", "normal", "tint", "wood"), strict=True
                    )
                ],
                idx,
            )
            sh = c.vertex_array(self.depth, [(vbo[0], "3f", "position")], idx)
            self.objs.append((vao, sh))
        self.tail = vbo
        c.enable(gl.DEPTH_TEST)
        print(len(self.objs), sz, c.info["GL_RENDERER"], flush=True)

    def render(self):
        frame = packet(self.pipe)
        for v in self.tail:
            v.write(self.pipe.read(v.size))
        models = [matrix(v) if v else None for v in frame["models"]]
        self.dfb.use()
        self.dfb.clear()
        for i, (model, (_, shadow)) in enumerate(zip(models, self.objs, strict=True)):
            if model is None or i == len(models) - 2:
                continue
            self.depth["mvp"].write((self.sun @ model).T.copy())
            shadow.render()
        self.fb.use()
        self.fb.clear(*self.background)
        self.tex.use(0)
        view = matrix(frame["view"])
        self.shader["projectionMatrix"].write(matrix(frame["proj"]).T.copy())
        for model, (vao, _) in zip(models, self.objs, strict=True):
            if model is None:
                continue
            mv = view @ model
            self.shader["modelViewMatrix"].write(mv.T.copy())
            self.shader["modelMatrix"].write(model.T.copy())
            self.shader["normalMatrix"].write(np.linalg.inv(mv[:3, :3]).copy())
            vao.render()
        self.c.copy_framebuffer(self.out, self.fb)
        pixels = self.out.read(components=3, alignment=1)
        return Image.frombytes(
            "RGB", (self.width, self.height), pixels, "raw", "RGB", 0, -1
        )


def matrix(a):
    return np.array(a, "f").reshape(4, 4).T


def render(folder, dest, width, fps, samples, times, trials=None, mode=None):
    dest.mkdir(parents=True, exist_ok=True)
    take, _ = montage(folder, trials, mode)
    token = hashlib.sha256(json.dumps(take, sort_keys=True).encode()).hexdigest()
    del take["pcm"]
    note = dest / "timeline.json"
    contents = json.dumps(
        dict(digest=token, width=width, fps=fps, samples=samples, times=times)
    )
    if (
        note.exists()
        and note.read_text() != contents
        or not note.exists()
        and any(dest.glob("*.jpg"))
    ):
        raise ValueError("Use a new frame directory for a different timeline")
    note.write_text(contents)
    if times:
        frames = list(enumerate(times))
    else:
        frames = [
            (i, i / fps)
            for i in range(round(take["duration"] * fps))
            if not (dest / f"{i:04d}.jpg").exists()
        ]
    if not frames:
        return
    take["movieTimes"] = [t for _, t in frames]
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "edit.json"
        p.write_text(json.dumps(take))
        cmd = ["node", Path(__file__).with_name("links.cjs"), p]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE) as child:
            film = Film(child.stdout, width, samples)
            begin = time.monotonic()
            for j, (i, t) in enumerate(frames):
                img = film.render()
                f = dest / f"{i:04d}.jpg"
                img.save(
                    f.with_suffix(".tmp"), format="JPEG", quality=97, subsampling=0
                )
                os.replace(f.with_suffix(".tmp"), f)
                if j % 25 == 0 or times:
                    print(
                        i,
                        round(t, 2),
                        round((time.monotonic() - begin) / (j + 1), 3),
                        flush=True,
                    )
            if child.wait():
                raise ValueError("scene export failed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("dest", type=Path)
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--samples", type=int, default=4)
    ap.add_argument("--times", nargs="*", type=float)
    add_selection(ap)
    render(**vars(ap.parse_args()))
