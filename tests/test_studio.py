import base64
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.build import WEB, enrich, page
from monobow.studio import build, montage, reaction, render_reference

ROOT = WEB.parents[1]


class StudioTimeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workspace = tempfile.TemporaryDirectory()
        cls.addClassCleanup(workspace.cleanup)
        cls.folder = Path(workspace.name)
        render_reference(cls.folder, [3, 10, 14, 16, 17, 32], mode="bows")

    def test_each_recording_and_round(self):
        data = json.loads((self.folder / "training.json").read_text())
        bows, _ = montage(self.folder)
        rounds, _ = montage(self.folder, mode="rounds")
        expected = [r for t in data["trials"] for r in t["rows"]]
        self.assertEqual(
            [r["key"] for r in expected], [r["key"] for r in bows["takes"]]
        )
        self.assertEqual(len(rounds["takes"]), len(data["trials"]))
        for actual, measured in zip(bows["takes"], expected, strict=True):
            self.assertEqual(
                "impact" in actual["event"], not measured["audio"]["passed"]
            )
        for actual, measured in zip(rounds["takes"], data["trials"], strict=True):
            results = [r["audio"]["passed"] for r in measured["rows"]]
            self.assertEqual("impact" in actual["event"], not all(results))
            self.assertEqual(actual["results"], results)
            self.assertTrue(actual["representative"])
        self.assertEqual(rounds["takes"][1]["results"], [True, False, True])
        self.assertEqual(rounds["takes"][1]["rig"], 1)
        self.assertIn("impact", rounds["takes"][1]["event"])

    def test_audio_mapping(self):
        edit, audio = montage(self.folder, [3, 14, 16, 32])
        self.assertEqual(len(audio), round(edit["duration"] * edit["sr"]))
        self.assertEqual(audio.tobytes(), base64.b64decode(edit["pcm"]))
        self.assertLess(abs(audio.astype(float)).max(), 32767)
        self.assertEqual([r["audio"]["hits"] for r in edit["takes"]], [58, 41, 94, 100])
        for row in edit["takes"]:
            start = round(row["start"] * edit["sr"])
            rate, x = wavfile.read(self.folder / (row["key"] + ".wav"))
            self.assertEqual(rate, edit["sr"])
            # A portion away from the effects must match the raw run.
            self.assertTrue(
                np.allclose(
                    audio[start + 2400 : start + 9600], 1.32 * x[2400:9600], atol=1
                )
            )
            with np.load(self.folder / (row["key"] + ".npz")) as z:
                np.testing.assert_allclose(
                    z["trace"][::10, 8], row["pos"], atol=0.000001
                )

    def test_dashboard_and_movie_share_every_verdict_and_contact(self):
        data = json.loads((self.folder / "training.json").read_text())
        timeline, _ = montage(self.folder)
        rows = [r for t in data["trials"] for r in t["rows"]]
        for row, take in zip(rows, timeline["takes"], strict=True):
            row["audio"]["passed"] = not row["audio"]["passed"]
            enrich(self.folder, row, data["audio_hz"], data["duration"])
            start = round(take["start"] * timeline["fps"])
            self.assertEqual(
                row["event"], {k: v - start for k, v in take["event"].items()}
            )
            self.assertEqual(row["audio"], take["audio"])
            self.assertEqual(row["pos"], take["pos"])
            self.assertEqual(len(row["motion"]), len(row["pos"]))
            self.assertEqual("tail" in row, not row["audio"]["passed"])
            if "tail" in row:
                tail = np.frombuffer(base64.b64decode(row["tail"]), dtype="<i2")
                j = (row["event"]["impact"] - row["event"]["verdict"]) * 400
                self.assertGreater(np.abs(tail[j : j + 400]).max(), 1000)

    def test_dashboard_packaging(self):
        html = page({})
        self.assertNotIn("@@", html)
        self.assertNotIn("<iframe", html)
        self.assertNotIn("function createStage(", html)
        self.assertNotIn("<script src=", html)
        for item in (
            "function setupStudio(",
            'id="spec"',
            'id="bars"',
            'id="policy"',
            'id="retry"',
            'id="playlist"',
            'id="scene"',
            "https://x.com/Trinkle23897/status/2138156935421755597",
            "https://x.com/0xfflock/status/2138420825946759246",
            "MIT License",
            "three.js authors",
        ):
            self.assertIn(item, html)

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
        for(let j=0;j<Math.round(edit.duration*edit.fps);j++){
          const frame=cue(j/60), state=scoreState(j/60);
          assert.ok(frame.phase>=0 && frame.phase<=1);
          assert.ok(frame.m>=0 && frame.m<frame.r.marks);
          assert.ok(frame.r.ear.every(a=>a.every(Number.isFinite)));
          assert.ok(!state.meter.includes('NaN'));
        }
        for (const [width,height] of [[2200,256],[720,110],[3600,126]]) {
          const canvas={width,height};
          const layout=staffLayout(canvas);
          assert.equal(staffFraction(canvas,0),0);
          assert.equal(staffFraction(canvas,1),1);
          layout.xs.forEach((x,n)=>{
            const fraction=staffFraction(canvas,x/layout.width);
            assert.equal(fraction,n/12);
            for(const r of edit.takes)
              assert.equal(cue(r.start+(r.stop-r.start)*fraction).m,n);
          });
        }
        const impacts=[];
        for(let j=0;j<Math.round(edit.duration*edit.fps);j++){
          const {r}=cue(j/60), part=acting(r.event,j);
          if(part.phase==='impact') impacts.push(j);
          if(j<r.event.impact || r.audio.passed)assert.equal(part.recoil,0);
          if(r.audio.passed||j<r.event.wind)assert.equal(part.hit,0);
          if(r.audio.passed)assert.equal(part.contact,0);
        }
        assert.deepEqual(impacts,edit.takes.filter(r=>!r.audio.passed).map(r=>r.event.impact));
        for(const r of edit.takes){
          assert.equal(cue(r.start+.059).cents,null);
          r.ear.forEach(([center,hz],index)=>{
            assert.equal(completedWindow(r.ear,center+.029),index-1);
            assert.equal(completedWindow(r.ear,center+.030),index);
            assert.equal(cue(r.start+center+.030).cents,
              hz>0 ? Math.round(1200*Math.log2(hz/edit.target)) : null);
          });
          const prior=scoreState(r.stop-1/60);
          assert.ok(!prior.done && !prior.fault);
          assert.equal(prior.checks[r.rig],0);
          const state=scoreState(r.stop+.51);
          assert.equal(state.i,r.trial-1);
          assert.equal(state.fault,!r.audio.passed);
          assert.equal(state.done,r.audio.passed);
          assert.equal(state.checks[r.rig],r.audio.passed?1:-1);
          assert.equal(state.meter,r.audio.passed?'✓':r.audio.hits+'%');
        }
        """
        script = "\n".join(
            (WEB / p).read_text(encoding="utf8") for p in ("director.js", "score.js")
        )
        subprocess.run(
            ["node", "-e", script + js], input=json.dumps(data), text=True, check=True
        )

    def test_only_failed_reports_can_trigger(self):
        for urgency in (0.0, 0.5, 1.0):
            fail = reaction(False, 3, urgency=urgency)
            passed = reaction(True, 3, urgency=urgency)
            self.assertNotIn("wind", passed)
            self.assertNotIn("impact", passed)
            self.assertNotIn("confirm", fail)
            self.assertLess(fail["verdict"], fail["look"])
            self.assertLess(fail["look"], fail["wind"])
            self.assertLess(fail["wind"], fail["impact"])
            self.assertEqual(fail["impact"] - fail["verdict"], 66 - 18 * urgency)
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

    def test_same_trial_changes_with_the_signal(self):
        # Keep IDs and pass flags intact. Swapping measured inputs must swap reactions.
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp)
            data = json.loads((self.folder / "training.json").read_text())
            rows = {t["id"]: t["rows"][0] for t in data["trials"]}
            rows[3]["pcm_hash"], rows[32]["pcm_hash"] = (
                rows[32]["pcm_hash"],
                rows[3]["pcm_hash"],
            )
            for a, b in [(3, 32), (32, 3)]:
                for ext in (".wav", ".npz"):
                    shutil.copy(
                        self.folder / (rows[a]["key"] + ext),
                        dest / (rows[b]["key"] + ext),
                    )
            (dest / "training.json").write_text(json.dumps(data))
            edited, _ = montage(dest, [3, 32])
            self.assertEqual(
                [r["trial"] for r in edited["takes"] if "impact" in r["event"]], [32]
            )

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
    def test_microphone_floor_contact_and_wide_shot(self):
        edit, _ = montage(self.folder)
        del edit["pcm"]
        code = """
        const edit = JSON.parse(require("fs").readFileSync(0, "utf8"));
        const assert = require("node:assert/strict");
        const THREE = require("./vendor/three.min.js");
        THREE.WebGLRenderer = class {setClearColor() {}};
        const inst = setupStudio(null, true);
        let foot, stand;
        inst.scene.traverse(node => {
          if (node.userData.micFoot) foot = node;
          if (node.userData.micStand) stand = node;
        });
        assert.ok(stand && foot && foot.parent === stand);
        const vertices = node => {
          const p = node.userData.part.geo.attributes.position;
          return Array.from({length:p.count}, (_, i) =>
            node.localToWorld(new THREE.Vector3().fromBufferAttribute(p, i)));
        };
        const sole = vertices(foot);
        assert.ok(Math.abs(Math.min(...sole.map(p => p.y))) < 1e-5);
        stand.traverse(node => {
          if (node.userData.part)
            assert.ok(vertices(node).every(p => p.y >= -1e-4), "stand below ground");
        });
        const camera = inst.camera;
        for (const aspect of [4/3,16/9,21/9]) {
          camera.aspect = aspect;
          camera.fov = 360/Math.PI*Math.atan(Math.tan(16.77*Math.PI/360)*Math.max(1.04,1.87/aspect));
          camera.updateProjectionMatrix();
          for (const r of edit.takes) {
            inst.pose(r.start,1,{az:0,el:0,zoom:1,lab:true});
            for (const point of sole) {
              const p = point.clone().project(camera);
              assert.ok(Math.max(Math.abs(p.x),Math.abs(p.y),Math.abs(p.z)) < 1,
                "wide shot crops microphone foot");
            }
          }
        }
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

    @unittest.skipUnless(shutil.which("node"), "needs node")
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
        const impacts=edit.takes.filter(r=>!r.audio.passed).map(r=>r.event.impact);
        for(const f of [...impacts.reverse(),impacts[0]]){
          assert.ok(tip(f)[1]<1e-4);
          assert.ok(tip(f-1)[1]>.1);
          assert.ok(tip(f+2)[1]>.1);
        }
        for(const f of edit.takes.flatMap(r=>[r.event.verdict,r.event.ready,Math.round(r.start*60)]))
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
