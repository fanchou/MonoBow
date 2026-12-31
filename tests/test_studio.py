import base64
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.build import WEB
from monobow.studio import END, TAKES, build, montage

ROOT = WEB.parents[1]
RECORDINGS = ROOT / "run"


class StudioTimeline(unittest.TestCase):
    def test_edit(self):
        self.assertEqual(round(END * 60), 1323)
        rows = json.loads(
            (ROOT / "evidence" / "training.json").read_text(encoding="utf8")
        )["trials"]
        for i, (start, stop, trial, marks) in enumerate(TAKES):
            self.assertLess(start, stop)
            self.assertLess(stop, TAKES[i + 1][0] if i < 3 else END)
            row = rows[trial - 1]["rows"][0]
            self.assertEqual(row["audio"]["passed"], i == 3)
            self.assertEqual(marks, min(12, 4 * (i + 1)))

    @unittest.skipUnless(
        (RECORDINGS / "training.json").is_file(), "needs reference run"
    )
    def test_audio_mapping(self):
        edit, audio = montage(RECORDINGS)
        self.assertEqual(len(audio), round(END * edit["sr"]))
        self.assertEqual(audio.tobytes(), base64.b64decode(edit["pcm"]))
        self.assertLess(abs(audio.astype(float)).max(), 32767)
        self.assertEqual([r["audio"]["hits"] for r in edit["takes"]], [58, 41, 94, 100])
        for row in edit["takes"]:
            start = round(row["start"] * edit["sr"])
            rate, x = wavfile.read(RECORDINGS / (row["key"] + ".wav"))
            self.assertEqual(rate, edit["sr"])
            # A portion outside all crossfades and effects must match the raw run.
            self.assertTrue(
                np.allclose(
                    audio[start + 2400 : start + 9600], 1.32 * x[2400:9600], atol=1
                )
            )
            with np.load(RECORDINGS / (row["key"] + ".npz")) as z:
                np.testing.assert_allclose(
                    z["trace"][::10, 8], row["pos"], atol=0.000001
                )

    @unittest.skipUnless(
        (RECORDINGS / "training.json").is_file(), "needs reference run"
    )
    def test_web_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "demo.html"
            build(RECORDINGS, dest)
            html = dest.read_text(encoding="utf8")
            self.assertNotIn("@@", html)
            self.assertNotIn("<script src=", html)
            self.assertIn("function setupStudio(", html)

    @unittest.skipUnless(
        shutil.which("node") and (RECORDINGS / "training.json").is_file(),
        "needs node and reference run",
    )
    def test_every_frame(self):
        data, _ = montage(RECORDINGS)
        del data["pcm"]
        js = """
        const edit=JSON.parse(require("fs").readFileSync(0,"utf8"));
        const assert=require("node:assert/strict");
        for(let j=0;j<1323;j++){
          const frame=cue(j/60), state=scoreState(j/60);
          assert.ok(frame.phase>=0 && frame.phase<=1);
          assert.ok(frame.m>=0 && frame.m<frame.r.marks);
          assert.ok(frame.r.ear.every(a=>a.every(Number.isFinite)));
          assert.ok(!state.meter.includes('NaN'));
        }
        for(let i=0;i<4;i++){
          const state=scoreState(edit.takes[i].stop);
          assert.equal(state.i,i);
          assert.equal(state.fault,i<3);
          assert.equal(state.done,i===3);
          assert.equal(state.meter,['58%','41%','94%','✓'][i])
        }
        """
        script = "\n".join(
            (WEB / p).read_text(encoding="utf8") for p in ("director.js", "score.js")
        )
        subprocess.run(
            ["node", "-e", script + js], input=json.dumps(data), text=True, check=True
        )
