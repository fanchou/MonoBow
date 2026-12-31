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
from monobow.studio import END, TAKES, build, montage, reaction, render_reference

ROOT = WEB.parents[1]


class StudioTimeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workspace = tempfile.TemporaryDirectory()
        cls.addClassCleanup(workspace.cleanup)
        cls.folder = Path(workspace.name)
        render_reference(cls.folder, [3, 14, 16, 17, 32])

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

    def test_audio_mapping(self):
        edit, audio = montage(self.folder)
        self.assertEqual(len(audio), round(END * edit["sr"]))
        self.assertEqual(audio.tobytes(), base64.b64decode(edit["pcm"]))
        self.assertLess(abs(audio.astype(float)).max(), 32767)
        self.assertEqual([r["audio"]["hits"] for r in edit["takes"]], [58, 41, 94, 100])
        for row in edit["takes"]:
            start = round(row["start"] * edit["sr"])
            rate, x = wavfile.read(self.folder / (row["key"] + ".wav"))
            self.assertEqual(rate, edit["sr"])
            # A portion outside all crossfades and effects must match the raw run.
            self.assertTrue(
                np.allclose(
                    audio[start + 2400 : start + 9600], 1.32 * x[2400:9600], atol=1
                )
            )
            with np.load(self.folder / (row["key"] + ".npz")) as z:
                np.testing.assert_allclose(
                    z["trace"][::10, 8], row["pos"], atol=0.000001
                )

    def test_web_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "demo.html"
            build(self.folder, dest)
            html = dest.read_text(encoding="utf8")
            self.assertNotIn("@@", html)
            self.assertNotIn("<script src=", html)
            self.assertIn("function setupStudio(", html)
            self.assertIn((ROOT / "LICENSE").read_text(encoding="utf8"), html)
            self.assertIn("three.js authors", html)
            for url in (
                "Trinkle23897/status/2138156935421755597",
                "0xfflock/status/2138420825946759246",
            ):
                self.assertIn("https://x.com/" + url, html)

    @unittest.skipUnless(
        shutil.which("node"),
        "needs node",
    )
    def test_every_frame(self):
        data, _ = montage(self.folder)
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
        const impacts=[];
        for(let j=0;j<1323;j++){
          const {r}=cue(j/60), part=acting(r.event,j);
          if(part.phase==='impact') impacts.push(j);
          if(j<r.event.impact || r.audio.passed)assert.equal(part.recoil,0);
          if(r.audio.passed||j<r.event.wind)assert.equal(part.hit,0);
          if(r.audio.passed)assert.equal(part.contact,0);
        }
        assert.deepEqual(impacts,[165,447,837]);
        assert.deepEqual(scoreState(350/60).checks,[1,0,0]);
        assert.deepEqual(scoreState(733/60).checks,[1,1,0]);
        assert.deepEqual(scoreState(1164/60).checks,[1,1,1]);
        assert.equal(scoreState(1241/60).done,false);
        assert.equal(scoreState(1242/60).done,true);
        assert.equal(acting(edit.takes[3].event,1239).side,1);
        for(let i=0;i<4;i++){
          const state=scoreState(edit.takes[i].stop+.51);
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

    def test_only_failed_reports_can_trigger(self):
        for quick in (True, False):
            fail = reaction(False, 3, quick=quick)
            passed = reaction(True, 3, quick=quick)
            self.assertNotIn("wind", passed)
            self.assertNotIn("impact", passed)
            self.assertNotIn("confirm", fail)
            self.assertLess(fail["verdict"], fail["look"])
            self.assertLess(fail["look"], fail["wind"])
            self.assertLess(fail["wind"], fail["impact"])
            self.assertEqual(fail["impact"] - fail["verdict"], 46 if quick else 64)
            self.assertEqual(passed["confirm"] - passed["verdict"], 30)

    def test_uncut_order_and_foley(self):
        data, audio = montage(self.folder, [32, 16, 17, 3, 32])
        self.assertTrue(data["uncut"])
        self.assertEqual(
            [x["trial"] for x in data["takes"] if "impact" in x["event"]], [16, 3]
        )
        sr = data["sr"]
        for r in data["takes"]:
            e = r["event"]
            self.assertAlmostEqual(r["stop"] - r["start"], 2.5)
            start = round(r["stop"] * sr)
            end = round(e["ready"] / 60 * sr)
            if "impact" in e:
                hit = round(e["impact"] / 60 * sr)
                self.assertFalse(audio[start : hit - round(17 * sr / 60)].any())
                self.assertGreater(np.abs(audio[hit : hit + sr // 50]).max(), 1000)
            else:
                self.assertFalse(audio[start:end].any())

    def test_audio_overrides_stale_summary(self):
        # Mutating cached metadata cannot turn a failed recording into a pass.
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp)
            data = json.loads(
                (self.folder / "training.json").read_text(encoding="utf8")
            )
            next(t for t in data["trials"] if t["id"] == 3)["rows"][0]["audio"][
                "passed"
            ] = True
            (dest / "training.json").write_text(json.dumps(data), encoding="utf8")
            for suffix in ("wav", "npz"):
                shutil.copy(self.folder / ("t003_0." + suffix), dest)
            rows, _ = montage(dest, [3])
            self.assertIn("impact", rows["takes"][0]["event"])
            with (dest / "t003_0.wav").open("r+b") as stream:
                stream.seek(32768)
                stream.write(b"\x12\x34\x56\x78")
            with self.assertRaisesRegex(ValueError, "Incorrect audio"):
                montage(dest, [3])

    @unittest.skipUnless(
        shutil.which("node"),
        "needs node",
    )
    def test_shoulder_contact_and_random_seeks(self):
        edit, _ = montage(self.folder)
        del edit["pcm"]
        code = """
        const edit=JSON.parse(require("fs").readFileSync(0,"utf8"));
        const assert=require("node:assert/strict");
        const THREE=require("./vendor/three.min.js");
        THREE.WebGLRenderer=class { setClearColor(){} };
        const inst=setupStudio(null);
        function tip(f){
          inst.pose(f/60,0,{az:0,el:0,zoom:1});
          const v=inst.tip.getWorldPosition(new THREE.Vector3());
          const u=inst.shoulder.getWorldPosition(new THREE.Vector3());
          return [v.toArray(),v.distanceTo(u)];
        }
        const home=tip(0)[0];
        for(const f of [837,165,447,165]){
          assert.ok(tip(f)[1]<1e-4);
          assert.ok(tip(f-1)[1]>.1);
          assert.ok(tip(f+2)[1]>.1);
        }
        for(const f of [101,400,773,1000,1216,1242,1303,0])
          assert.deepEqual(tip(f)[0],home);
        """
        script = "\n".join(
            (WEB / p).read_text(encoding="utf8") for p in ("sculpt.js", "director.js")
        )
        subprocess.run(
            ["node", "-e", script + code],
            input=json.dumps(edit),
            text=True,
            check=True,
            cwd=WEB,
        )
