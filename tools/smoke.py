"""Optional end-to-end checks of the offline player and live mode with Chromium."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright


def note_points(p, selector):
    score = p.locator(selector)
    score.scroll_into_view_if_needed()
    assert score.is_visible() and score.get_attribute("role") == "slider"
    return score.evaluate("""canvas => {
      const {xs,width}=staffLayout(canvas), box=canvas.getBoundingClientRect();
      return xs.map(x=>[box.x+x*box.width/width,box.y+box.height*.55]);
    }""")


def staff_checks(p):
    sheet = p.locator("#sheet")
    assert p.get_attribute("#notation", "aria-pressed") == "true"
    assert sheet.evaluate("""el=>Math.abs(el.getBoundingClientRect().bottom-
        document.querySelector('#space').getBoundingClientRect().top)<1""")
    notes = note_points(p, "#sheet")
    p.mouse.click(*notes[6])
    assert p.evaluate("""!running && position===1.25 && current.key==='t032_0' &&
        $('cursor').style.left==='50%' && lastWindow===completedWindow(current.ear,position)""")
    assert "第 7 / 12 格" in sheet.get_attribute("aria-valuetext")
    p.keyboard.press("ArrowLeft")
    assert p.evaluate("Math.abs(position-5*2.5/12)<1e-6 && index===93")
    p.keyboard.press("ArrowRight")
    assert p.evaluate("position===1.25 && index===93")
    p.keyboard.press("End")
    assert p.evaluate("position===2.5 && !running && $('cursor').style.left==='100%'")
    p.keyboard.press("Home")
    assert p.evaluate("position===0 && lastWindow===-1")
    p.mouse.move(*notes[1])
    p.mouse.down()
    p.mouse.move(*notes[9], steps=3)
    p.mouse.up()
    assert p.evaluate("!running && position===1.875 && index===93")
    p.select_option("#rate", value=".5")
    p.evaluate("seek(.1,true)")
    p.mouse.move(*notes[2])
    p.mouse.down()
    assert p.evaluate("!running && !src && !queued")
    p.mouse.move(*notes[6], steps=2)
    p.mouse.up()
    assert p.evaluate("running && src && queued && audioPosition()>=1.24 && index===93")
    p.evaluate("seek(.68)")
    p.select_option("#rate", value="1")
    print("score, note seeking, keyboard, drag and audio resume OK", flush=True)


def feedback_checks(p):
    p.wait_for_function(
        'engine!=null && document.querySelector("#events button")!== null'
    )
    assert p.evaluate("edit.mode==='bows' && edit.takes.length===120")
    assert p.evaluate("edit.takes.filter(t=>t.event.impact!=null).length===62")
    p.mouse.click(*note_points(p, "#staff")[6])
    assert p.evaluate("!playing && t===1.25")
    p.keyboard.press("ArrowRight")
    assert p.evaluate("!playing && Math.abs(t-7*2.5/12)<1e-6")
    p.keyboard.press("Home")
    assert p.evaluate("t===0 && !playing")
    assert p.locator("#swing").count() == 0
    assert p.inner_text("#decision") == "听完这一弓再判定"
    assert p.locator("#trend i.ok, #trend i.miss").count() == 0
    p.click("#events button:first-of-type")
    p.click("#swing")
    p.wait_for_function(
        "!playing && Math.abs(t - (edit.takes[0].event.impact+36)/60)<1e-6"
    )
    p.locator("#events button", has_text="触肩 ·").click()
    assert p.inner_text("#phase") == "触肩"
    assert "击打 1" in p.inner_text("#tally")
    p.click("#prev")
    assert "击打 0" in p.inner_text("#tally")
    p.click("#next")
    assert "击打 1" in p.inner_text("#tally")
    p.select_option("#jump", index=48)
    assert "17" in p.inner_text("#count")
    p.locator("#events button").first.click()
    assert p.inner_text("#phase") == "等待"
    assert p.locator("#swing").count() == 0
    p.locator("#events button", has_text="确认通过").click()
    assert p.inner_text("#phase") == "通过"
    for mode, length, hits in [
        ("rounds", 40, 31),
        ("standard", 40, 20),
        ("bows", 120, 62),
    ]:
        p.select_option("#mode", mode)
        assert p.evaluate("edit.takes.length") == length
        assert p.evaluate("edit.takes.filter(t=>t.event.impact!=null).length") == hits
        p.evaluate("seek(edit.duration)")
        assert f"击打 {hits}" in p.inner_text("#tally")
    assert p.locator("#trend small").all_text_contents() == [
        f"击打 {n} 次" for n in [28, 15, 10, 9]
    ]
    assert p.locator("#trend i.ok").count() == 58
    assert p.locator("#trend i.miss").count() == 62
    p.click("#trend button:nth-child(2)")
    assert p.locator("#jump").evaluate("s=>s.selectedIndex") == 30
    assert p.locator("#trend i.miss").count() == 28
    p.select_option("#jump", index=27)
    p.evaluate("seek(edit.takes[27].stop+.6)")
    assert p.inner_text("#decision") == "通过"
    p.click("#after")
    p.evaluate("seek(edit.takes[28].stop+.6)")
    assert "稳定窗" in p.inner_text("#decision")
    p.click("#play")
    p.wait_for_function("playing && activeAudio.size>=1 && audio.state==='running'")
    p.click("#play")
    assert p.evaluate("!playing && activeAudio.size===0")
    print(
        "measured outcomes, audio scheduling, contact counters and replay modes OK",
        flush=True,
    )


def studio_checks(p):
    feedback_checks(p)

    assert p.locator("#caseList option").count() == 11
    p.select_option("#caseList", index=3)
    assert p.locator("#compare button").count() == 3
    p.click("#compare button:nth-child(1)")
    assert p.evaluate("example.source.buffer.duration==2.5 && !playing")
    p.click("#compare button:nth-child(2)")
    # Test the second click before the 2.5 s sample can expire on a busy host.
    assert p.locator("#compare button:nth-child(3)").evaluate("""button => {
        button.click();
        if (example?.button!==button || !button.classList.contains('ok') ||
            !button.classList.contains('playing')) return false;
        button.click();
        return example===null && !button.classList.contains('playing');
    }""")
    p.set_viewport_size({"width": 393, "height": 850})
    assert p.evaluate("document.body.scrollWidth<=innerWidth")
    p.click("#toLab")
    p.frame_locator("#lab").locator("canvas").first.wait_for(state="attached")
    p.click("#back")
    print("studio motion, contact, waits, retries, mobile layout and lab OK")


def window_checks(p):
    counts = p.evaluate("""() => {
      const rows=[...train.flatMap(t=>t.rows),...tests,...cases.flatMap(c=>c.clips)];
      let windows=0;
      for (const row of rows) {
        spec(row);
        let total=0,hits=0;
        for (const [i,frame] of row.ear.entries()) {
          const [t,hz,,,,ok]=frame;
          if(t>=.30&&t<=2.30){total++;hits+=ok;}
          const w=analysisWindows[i];
          if(w.hz!==hz || w.total!==total || w.hits!==hits)
            throw Error('Spectral readout mismatch for '+row.key);
          showWindow(t+.029);
          if(lastWindow!==i-1) throw Error('Early analysis window for '+row.key);
          showWindow(t+.030);
          if(lastWindow!==i) throw Error('Late analysis window for '+row.key);
          windows++;
        }
        if(total!==row.audio.frames || hits!==row.audio.hits)
          throw Error('Final count mismatch for '+row.key);
      }
      spec(current);showWindow(position);
      return [rows.length,windows];
    }""")
    print(f"{counts[0]} recordings and {counts[1]} analysis windows OK", flush=True)
    return counts


def dashboard_checks(p, full):
    p.wait_for_function("!!stage.pose && train.length===40 && tests.length===36")
    assert p.locator("iframe").count() == 0
    if full:
        assert window_checks(p) == [180, 22140]
    else:
        window_checks(p)
    assert p.evaluate(
        "queue.length===120 && queue.filter(q=>q.row.event.impact!=null).length===62"
    )
    p.click("#marks button:last-child")
    assert p.inner_text("#pitch") == "439.98" and p.inner_text("#hit") == "100 / 100"
    assert p.evaluate("current.key==='t032_0' && idx===31 && index===93")
    plot = p.locator("#spectrum")
    plot.scroll_into_view_if_needed()
    box = plot.bounding_box()
    y = box["y"] + box["height"] * 0.5
    p.mouse.move(box["x"] + box["width"] * 0.2, y)
    p.mouse.down()
    p.mouse.move(box["x"] + box["width"] * 0.6, y, steps=3)
    p.mouse.up()
    assert p.evaluate(
        "Math.abs(position-1.5)<.01 && !running && current.key==='t032_0'"
    )
    before = p.evaluate("position")
    p.keyboard.press("ArrowLeft")
    assert p.evaluate(
        "t=>Math.abs(position-(t-.02))<1e-6 && idx===31 && index===93", before
    )
    p.keyboard.press("Home")
    assert p.inner_text("#readout") == "等待首个分析窗"
    p.keyboard.press("End")
    assert p.evaluate("position===2.5") and "100/100" in p.inner_text("#readout")
    assert p.evaluate("""()=>{showWindow(.059); const before=lastWindow;showWindow(.06);
        return before===-1 && lastWindow===0}""")
    staff_checks(p)
    p.select_option("#rig", index=1)
    assert p.evaluate("current.key==='t032_1' && edit.takes[0].audio===current.audio")
    p.click("#views button:nth-child(3)")
    assert p.evaluate("cameraMode===3")
    p.click("#notation")
    assert p.locator("#sheet").is_hidden()
    assert p.get_attribute("#notation", "aria-pressed") == "false"
    p.click("#notation")
    assert p.locator("#sheet").is_visible()
    assert p.evaluate("position===.68 && cameraMode===3 && current.key==='t032_1'")
    assert "低弦位" in p.get_attribute("#sheet", "aria-valuetext")
    p.click("#views button:first-child")
    p.click("#trend div:nth-child(10) button:nth-child(1)")
    p.click("#finishBow")
    assert p.inner_text("#phase") == "等待" and p.locator("#audition").is_hidden()
    p.evaluate("seek(current.event.confirm/60)")
    assert p.inner_text("#verdict") == "达标"
    p.click("#next")
    assert p.evaluate("current.key==='t010_1' && idx===9 && rig===1")
    assert p.inner_text("#hit") == "40 / 100"
    assert p.evaluate("scoreState(selected().offset/60+position).checks") == [1, 0, 0]
    p.click("#finishBow")
    assert p.inner_text("#phase") == "收弓"
    p.click("#reaction")
    assert p.evaluate("scoreState(selected().offset/60+position).checks") == [1, -1, 0]
    assert "40%" in p.get_attribute("#sheet", "aria-valuetext")
    assert p.inner_text("#phase") == "触肩" and "击打 28" in p.inner_text("#tally")
    assert p.evaluate("""stage.tip.getWorldPosition(new THREE.Vector3()).distanceTo(
       stage.shoulder.getWorldPosition(new THREE.Vector3()))<.0001 &&
       document.querySelector('#cursor').style.left==='100%'""")
    p.click("#backFrame")
    assert "击打 27" in p.inner_text("#tally")
    p.click("#nextFrame")
    assert "击打 28" in p.inner_text("#tally")
    print("trajectory, spectral feedback and exact shoulder pose OK", flush=True)
    assert p.evaluate("""()=>{
      document.querySelector('#audition').click();
      const end=previewEnd;
      toggle();
      if (running || queued || pausedLimit!==end)return false;
      toggle();
      return running && !queued && previewEnd===end && end===(current.event.impact+36)/60;
    }""")
    p.wait_for_function(
        "!running && Math.abs(position-(current.event.impact+36)/60)<1e-6"
    )
    p.select_option("#rate", value=".5")
    p.click("#sound")
    assert p.evaluate("gain.gain.value===0")
    p.evaluate("seek(1.4,true)")
    assert p.evaluate("""running && queued.row.key==='t010_2' &&
      Math.abs(queued.when-began-duration/rate)<1e-6 &&
      ctx.state==='running' && src.playbackRate.value===.5 &&
      src.buffer.length===Math.round(duration*24000) && src.buffer.sampleRate===24000""")
    p.evaluate("""()=>{const el=document.querySelector('#seek');el.value=.73;
        el.dispatchEvent(new Event('input'));el.dispatchEvent(new Event('change'))}""")
    assert p.evaluate("running && position>=.73")
    p.click("#play")
    p.click("#sound")
    assert p.evaluate("!running && gain.gain.value>.6 && !src && !queued")
    print("audio preview and seeking OK", flush=True)
    p.select_option("#rate", value="1")
    # Observe both transitions on the playback clock. A remote Playwright
    # round trip can outlast a stroke on software-rendered Chromium.
    transitions = p.evaluate("""async () => {
        choose(9,1,false);
        const keys=[current.key];
        for (let hop=0;hop<2;hop++) {
            const initial=index;
            seek(duration-.03,true);
            const until=performance.now()+10000;
            while(index===initial && running && performance.now()<until)
                await new Promise(requestAnimationFrame);
            if(!running || index!==initial+1) throw Error('Expected one automatic transition');
            keys.push(current.key);
        }
        document.querySelector('#auto').click();
        return keys;
    }""")
    assert transitions == ["t010_1", "t010_2", "t011_0"]
    assert p.evaluate("!auto && !queued")
    p.evaluate("seek(duration-.05,true)")
    p.wait_for_function("!running")
    assert p.evaluate(
        "current.key==='t011_0' && position===duration && !auto && src===null"
    )
    p.click("#auto")
    print(
        "shared position, sound, speed, camera, contact, frame steps, autoplay and single take OK",
        flush=True,
    )
    for mode, n, hits in [("rounds", 40, 31), ("standard", 40, 20), ("bows", 120, 62)]:
        p.select_option("#playlist", mode)
        assert p.evaluate("queue.length") == n
        p.evaluate("playEntry(queue.length-1);seek(duration)")
        assert f"击打 {hits}" in p.inner_text("#tally")
    p.click("#trend div:nth-child(10) button:nth-child(2)")
    p.evaluate("seek(1.12)")
    p.click("#test")
    assert p.inner_text("#hit") == "61 / 100"
    p.click("#marks button:last-child")
    assert p.inner_text("#jitter") == "1.90 dB" and p.inner_text("#verdict") == "未达标"
    assert p.evaluate("testing && current.key==='b17' && current.event.impact>150")
    assert "B17" in p.get_attribute("#sheet", "aria-valuetext")
    p.click("#info")
    assert p.locator("#help").is_visible()
    p.click("#close")
    if full:
        p.click("#retry")
        assert p.locator("#caseList option").count() == 11
        p.select_option("#caseList", index=3)
        assert p.locator("#compare button").count() == 3
        assert p.evaluate("queue.map(q=>q.row.audio.hits)") == [89, 86, 100]
        for i in range(3):
            p.click(f"#compare button:nth-child({i + 1})")
            assert p.evaluate("current.trial") == [31, 36, 32][i]
            assert p.evaluate(
                "running && current===retryCase().clips[idx] && act(idx).id===current.trial"
            )
        p.evaluate("seek(duration)")
        assert "击打 2" in p.inner_text("#tally")
        assert "R3" in p.get_attribute("#sheet", "aria-valuetext")
    p.click("#train")
    assert p.evaluate("!running && current.key==='t010_1' && position===1.12")
    p.keyboard.press("ArrowRight")
    assert p.evaluate("current.key==='t010_2'")
    p.click("#full")
    p.wait_for_function(
        "!!document.fullscreenElement || !!document.querySelector('.expanded')"
    )
    assert p.locator("#sheet").is_visible()
    p.click("#full")
    p.wait_for_function(
        "!document.fullscreenElement && !document.querySelector('.expanded')"
    )
    for width in [1440, 1024, 768, 390, 360]:
        p.set_viewport_size({"width": width, "height": 850})
        p.mouse.click(*note_points(p, "#sheet")[3])
        assert p.evaluate("position===.625 && current.key==='t010_2'"), width
        assert p.evaluate("""document.body.scrollWidth<=innerWidth &&
          ['tools','transport','marks'].every(id=>{const el=document.getElementById(id);
          return el.scrollWidth<=el.clientWidth+1})"""), width
    print(
        "views, learning chart, test and retry, position restore, fullscreen and narrow layouts OK",
        flush=True,
    )


def playback_checks(p):
    """Exercise a late G-string reach, then interrupt a live audio source."""
    assert p.evaluate("""() => {
        const pan = {az:0, el:0, zoom:1, lab:true};
        const wrist = stage.scene.getObjectByName('bowWrist');
        const elbow = stage.scene.getObjectByName('bowElbow');
        const start = new THREE.Vector3(-83,160,8);
        const rig = DATA.hand_geometry?.arms;
        const [upper,lower]=rig ? rig.lengths[0].map(x=>x*rig.scale) : [142,157];
        const grip = stage.scene.getObjectByName('fist');
        const body = stage.scene.getObjectByName('body');
        // Long strokes can overextend the wrist before the verdict even
        // when the attack and the instant of impact are both reachable.
        let count = 0;
        for (const r of takes) {
          if (r.hand.wire !== 'G' || r.n.duration < 2) continue;
          for (let j = 0; j < r.frames; ++j) {
            stage.pose(r.start + (j + .5) / fps, 1, pan);
            const target = body.worldToLocal(grip.localToWorld(new THREE.Vector3(-19,0,-4)));
            if (!(Math.abs(elbow.position.distanceTo(start)-upper)<1e-5 &&
                  Math.abs(elbow.position.distanceTo(wrist.position)-lower)<1e-5 &&
                  wrist.position.distanceTo(target)<(rig ? 0.8 : 1e-5)))
                throw Error("bow arm or grip detached at "+r.k+"/"+j);
            count++;
          }
        }
        return count>0;
    }""")
    assert p.evaluate("""() => {
        const render = stage.draw;
        const log = console.error;
        let reported = false;
        try {
            stage.draw = () => {throw Error("test interrupted frame")};
            console.error = (...args) => {reported = args.at(-1)?.message === "test interrupted frame"};
            seek(.25,true);
            if (!reported || running || source || !$('phase').textContent.includes('已暂停'))
                return false;
        } finally {
            stage.draw = render;
            console.error = log;
        }
        toggle();
        const resumed = running && !!source && !$('phase').textContent.includes('已暂停');
        seek(0);
        return resumed;
    }""")


def reaction_checks(p):
    """A close-up must not track away the response to a missed note."""
    assert p.evaluate("""() => {
      const miss = takes.find(r=>r.event.impact!=null);
      const pivot = stage.scene.getObjectByName("body").parent;
      const selected = index => $("views").children[index].classList.contains("on");
      const {impact,ready} = miss.event;
      const at = f => seek(f/fps);
      for (const index of [2,3,4]) {
        seek(miss.start);
        view(index);
        if (!selected(index) || !$("strike").disabled) return false;
        at(impact);
        if (!selected(0) || pivot.rotation.z !== 0 || $("strike").disabled) return false;
        at(impact+7);
        if (pivot.rotation.z >= -.1 || !selected(0)) return false;
        at(impact+25);
        if (pivot.rotation.z <= 0) return false;
        at(ready);
        if (pivot.rotation.z !== 0 || !selected(index)) return false;
      }
      at(impact+6);
      view(1);
      if (!selected(1)) return false;
      $("strike").click();
      if (!running || !source || !preview?.reaction || preview.end !== miss.end ||
          !selected(0) || Math.abs(position-miss.stop)>.05) return false;
      const replay = preview;
      seek((impact+7)/fps,false,replay);
      if (!(pivot.rotation.z < -.1 && selected(0))) return false;
      $("strike").dispatchEvent(new MouseEvent("click",{shiftKey:true}));
      if (running || source || preview || $("phase").textContent!=="触肩") return false;
      at(ready);
      if (!selected(1)) return false;
      view(0);
      seek(0);
      return true;
    }""")


def violin_checks(p):
    """Check the solved string, both wrists, the stopped wire and the audio clock."""
    assert p.evaluate(
        "!!firstFinal && notes.length===94 && takes.filter(r=>r.run).length===94"
    )
    assert p.evaluate("""() => {
      const v=()=>new THREE.Vector3(), wireNames=new Set();
      for(const r of takes) {
        stage.pose(r.start+.31,1,pan);
        const h=leftSample(r,.31), s=stage.scene.getObjectByName('violin');
        const i=h.slice(26,30).findIndex(f=>f>.001);
        // hand.wire is the median of the sustained window. A rejected
        // stroke may touch the intended string only intermittently.
        const intended=Math.round(r.bow.lateral*100+1.5);
        if((i>=0 && i!==intended) || h.slice(26,30).filter(f=>f>.001).length>1)
          throw Error("wrong string "+r.k);
        if(i<0 || wires[i]!==r.hand.wire){
          const observed=r.left.map(sample=>sample.slice(26,30).findIndex(f=>f>.001));
          const missed=!observed.includes(intended);
          if(r.run || r.audio.passed || !observed.includes(-1) ||
             (missed && (r.hand.wire!==null || r.hand.loads.some(f=>f>.001))) ||
             observed.some(j=>j!==-1 && j!==intended) ||
             (r.hand.wire!==null && r.hand.wire!==wires[intended]))
            throw Error("unexpected loss of contact "+r.k);
          seek(r.start+.31);
          const label=i<0 ? "弓毛离弦" : "实触 "+wires[i]+" 弦";
          if($("liveWire").textContent!==label) throw Error("contact display "+r.k);
        }
        if(r.run)wireNames.add(i);
        const q=stage.scene.getObjectByName("palm");
        const hand=DATA.hand_geometry;
        if(hand){
          const project=([x,y,z])=>new THREE.Vector3(
            148-(y+h[25])*154/.33,-x*154/.33,22.45+(y+h[25])*3.13/.33+(z+h[34])*154/.33);
          const wrist=stage.scene.getObjectByName("neckWrist");
          if(q.position.distanceTo(project(hand.palm))>1e-5 ||
             s.worldToLocal(wrist.getWorldPosition(v())).distanceTo(project(hand.wrist))>(hand.arms ? 0.7 : 1e-5))
            throw Error("detached palm or wrist "+r.k);
          if(hand.roots) {
            const elbow=stage.scene.getObjectByName("neckElbow");
            const arm=project(hand.wrist).sub(s.worldToLocal(elbow.getWorldPosition(v())));
            const axis=project(hand.knuckles[1]).lerp(project(hand.knuckles[2]),.5).sub(project(hand.wrist));
            if(arm.angleTo(axis)>Math.PI/9) throw Error("bent wrist "+r.k);
          }
          for(let j=0;j<4;j++){
            const root=s.getObjectByName("proximal"+(3-j));
            if(root.position.distanceTo(project(hand.knuckles[j]))>.00002)
              throw Error("detached knuckle "+r.k+" "+j);
          }
        }else if(Math.abs(q.position.x-114+h[25]*154/.33)>1e-5)throw Error("palm "+r.k);
        if(DATA.dexterous){
          const scale=154/.33;
          if(h[33]<=0 || h[117]<=0 || h[116]!==r.bow.finger)
            throw Error("missing support or wrong digit "+r.k);
          for(let j=0;j<5;j++){
            const id=j===4 ? 4 : 3-j;
            if(j<4 && j+1!==r.bow.finger){
              const x=h[44+12*j], z=h[46+12*j];
              if(hand ? Math.abs(x)>.01256 || z-.00356<.004 : x-.003<=.01556)
                throw Error("idle finger clearance "+j+" "+r.k);
            }
            const names=["proximal"+id,"middle"+id,"distal"+id,
              j===4 ? "thumbPad" : "stop"+id];
            names.forEach((name,k)=>{
              const u=35+j*12+k*3, point=new THREE.Vector3(
                148-h[u+1]*scale,-h[u]*scale,22.45+h[u+1]*3.13/.33+h[u+2]*scale);
              const part=s.getObjectByName(name);
              const actual=s.worldToLocal(part.getWorldPosition(v()));
              if(k<3){
                const yaw=h[95+4*j];
                const across=new THREE.Vector3(Math.cos(yaw),-Math.sin(yaw),0);
                const along=v().set(0,1,0).applyQuaternion(part.quaternion);
                across.addScaledVector(along,-across.dot(along)).normalize();
                if(v().set(1,0,0).applyQuaternion(part.quaternion).distanceTo(across)>.00001)
                  throw Error("hinge axis "+name+" "+r.k);
              }
              if(actual.distanceTo(point)>.00001)throw Error("hand FK "+name+" "+r.k);
            });
          }
        }
        if(r.finger>=0){
          const lane=3-h[32];
          const string=s.getObjectByName("string"+lane);
          const line=string.getObjectByName('toBridge');
          const tip=s.getObjectByName("skin"+r.finger);
          const end=s.worldToLocal(line.localToWorld(new THREE.Vector3(0,.5,0)));
          const bottom=s.worldToLocal(tip.localToWorld(new THREE.Vector3(0,0,-1.4)));
          if(Math.abs(end.x-bottom.x)>.001 || Math.abs(end.y-bottom.y)>.001 ||
             Math.abs(bottom.z-end.z-.267)>.03)throw Error("finger contact "+r.k);
        }
        if(r.audio.passed !== (r.event.impact==null)) throw Error("verdict "+r.k);
        if(r.event.impact!=null) {
          stage.pose(r.event.impact/fps,1,pan);
          if(stage.tip.getWorldPosition(v()).distanceTo(stage.shoulder.getWorldPosition(v()))>1e-4)
            throw Error("impact "+r.k);
        }
      }
      return wireNames.size===4;
    }""")
    if p.evaluate("!!DATA.dexterous"):
        playback_checks(p)
        if p.evaluate("!!DATA.hand_geometry?.arms"):
            reaction_checks(p)
        if p.evaluate("!!firstFinal.bowForce"):
            assert p.evaluate("""() => {
              for(const r of takes.filter(x=>x.review_peak_N > DATA.arm_safety.peak_limit_N)){
                seek(r.start + .1);
                if(buttons[r.k].textContent !== "▶" || $("verdict").textContent !== "听音中")
                  return false;
                seek(r.stop - .5/sr);
                if(r.event.impact != null || r.selected || !r.audio.passed ||
                   buttons[r.k].textContent !== "!" || $("verdict").textContent !== "弓压超限" ||
                   $("action").textContent !== "弓压超限" ||
                   !$("message").textContent.includes("超限，未选用") ||
                   !$("alternatives").querySelector(".overload.on")) return false;
              }
              seek(0);
              return true;
            }""")
        p.click("#views button:nth-child(5)")
        assert p.evaluate("camera===6 && parseFloat($('support').textContent)>0")
        p.click("#views button:first-child")
    p.click("#recital")
    assert p.evaluate(
        "recital && running && source && Math.abs(endTime()-startTime()-96)<1e-6"
    )
    if p.evaluate("!!firstFinal.bowForce"):
        assert p.evaluate("""() => {
            let peak = 0, step = 0, cursor = 0;
            for (const r of takes.filter(r=>r.run)) {
                const data=new Float32Array(dataBytes(r.bowForce).buffer);
                if(data.length!==r.n.duration*DATA.physics_hz) return false;
                for(const value of data) {
                    if(value>peak){peak=value; step=cursor}
                    ++cursor;
                }
            }
            if(step!==DATA.arm_safety.peak_step ||
               Math.abs(peak-DATA.arm_safety.peak_bow_N)>1e-6 ||
               cursor!==DATA.safety.substeps) return false;
            seek(startTime()+step/DATA.physics_hz+.01);
            $("peakSeek").click();
            return !running && Math.abs(position-startTime()-step/DATA.physics_hz)<1e-7 &&
              Math.abs(parseFloat($('forceNow').textContent)-peak)<.00051 &&
              $('forcePeak').textContent===$('forceNow').textContent;
        }""")
        p.focus("#pressure")
        p.keyboard.press("Home")
        assert p.evaluate("$('peakSeek').disabled && $('forcePeak').textContent==='—'")
        p.keyboard.press("ArrowRight")
        assert p.evaluate("Math.abs(position-current.start-.02)<1e-6")
        p.click("#pressure")
        assert p.evaluate("Math.abs(position-current.start-current.n.duration/2)<.01")
    p.evaluate("seek(startTime()+30.8)")
    assert p.evaluate("current.index===29 && current.run===1 && layout().first===4")
    assert p.inner_text("#liveWire") == "实触 G 弦"
    if p.evaluate("!!DATA.hand_geometry?.arms"):
        assert p.evaluate("""!$('armPanel').hidden &&
          ['bowLift','bowFlex','bowRoll','neckLift','neckFlex','neckBend'].every((id,i)=>{
           const theta=leftSample(current,position-current.start)[DATA.hand_geometry.arms.start+[1,3,6,8,10,11][i]];
           return Math.abs(parseFloat($(id).textContent)-theta*180/Math.PI)<.051;
          })""")
    autonomous = p.evaluate("!!DATA.autonomous")
    if autonomous:
        assert p.evaluate(
            "Math.abs(parseFloat($('shift').textContent)-1000*current.hand.shift)<.1"
        )
        assert p.evaluate(
            "buffer.length===DATA.frames*sr/fps && buffer.sampleRate===sr"
        )
        assert "入选" in p.inner_text("#alternatives")
        assert "得分" in p.inner_text("#alternatives")
    else:
        assert p.inner_text("#shift") == "50.6 mm"
    assert p.inner_text("#touch") == "压实"
    p.click("#views button:nth-child(4)")
    p.click("#notation")
    assert p.locator("#sheet").is_hidden()
    p.click("#notation")
    p.focus("#sheet")
    p.keyboard.press("ArrowRight")
    assert p.evaluate("current.index===30 && current.run===1")
    p.evaluate("seek(startTime()+13.97)")
    assert p.evaluate("current.n.beats===.5 && current.index===13")
    assert p.inner_text("#hit") == "8 / 8"
    p.evaluate("seek(endTime())")
    assert "94 / 94" in p.inner_text("#tally") and "击打 0" in p.inner_text("#tally")
    assert p.evaluate("parseFloat($('cycle').textContent)===current.audio.rate")
    if autonomous:
        assert "持续段" in p.inner_text("#readout")
    p.click("#lesson")
    if autonomous:
        p.evaluate("seek(0)")
        assert "入选" not in p.inner_text("#alternatives")
        p.evaluate("seek(firstFinal.start-.05)")
        assert "已选定 93 / 94" in p.inner_text("#tally")
        p.evaluate("seek(takes.find(r=>r.event.impact!=null).event.impact/fps)")
    else:
        p.evaluate("seek(takes[40].event.impact/fps)")
        assert p.evaluate("!recital && current.index===29")
        assert p.inner_text("#cycle") == "未检出"
    assert p.inner_text("#phase") == "触肩"
    p.click("#alternatives button:first-child")
    assert p.evaluate("running && !!preview")
    p.evaluate("seek(duration)")
    impacts = (
        p.evaluate("takes.filter(r=>r.event.impact!=null).length") if autonomous else 38
    )
    assert f"击打 {impacts}" in p.inner_text("#tally")
    if autonomous:
        assert p.evaluate("buttons.filter(b=>b.textContent==='★').length===94")
    for w in (1440, 1024, 768, 390, 360):
        p.set_viewport_size({"width": w, "height": 820})
        assert p.evaluate("""document.body.scrollWidth<=innerWidth &&
            ['violinPanel','tools','transport','sheet','pressurePanel','armPanel'].every(id=>$(id).scrollWidth<=$(id).clientWidth+1)"""), (
            w
        )
    print(
        "four strings, slide, finger seating, vibrato, beat and strike replay OK",
        flush=True,
    )


def concert_checks(p):
    """Exercise A/B playback and the delayed, phrase-level feedback."""
    assert p.locator("#arcPanel").is_visible()
    assert p.evaluate("""() => {
        const v=()=>new THREE.Vector3();
        if(!firstFinal || notes.length!==94 || takes.filter(r=>r.run).length!==188)
            return false;
        let impacts=0, shifts=0, cross=0;
        for (const r of takes) {
            const failed=!r.run && r.errors>0 && r.groupEnd===r.k;
            if(failed !== (r.event.impact!=null)) throw Error("verdict "+r.k);
            if(failed) {
                impacts++;
                for(let f=r.event.verdict;f<r.event.ready;f+=2)
                    stage.pose(f/fps,1,pan);
                stage.pose(r.event.impact/fps,1,pan);
                if(r.event.verdict>=r.event.impact ||
                   stage.tip.getWorldPosition(v()).distanceTo(
                     stage.shoulder.getWorldPosition(v()))>1e-4)
                    throw Error("impact "+r.k);
            }
            if (r.run!==2) continue;
            stage.pose(r.start+.31,1,pan);
            const h=leftSample(r,.31);
            if (wires[h.slice(26,30).findIndex(f=>f>.001)]!==r.hand.wire)
                throw Error("lane "+r.k);
            if(r.bow.lead) shifts++;
            if (r.bow.join) {
                cross++;
                const prev=takes[r.k-1];
                if (r.hand.wire!==prev.hand.wire || !r.audio.join_in.ok ||
                    r.motion[0][1]<=.001 || prev.motion.at(-1)[1]<=.001 ||
                    Math.abs(r.pos[0]-prev.pos.at(-1))>.004) throw Error("join "+r.k);
            }
        }
        return impacts>0 && cross>0 && shifts>0;
    }""")
    assert "入选" not in p.inner_text("#alternatives")
    p.click("#recital")
    assert p.evaluate(
        "running && source && track()===2 && buffer.length===DATA.frames*sr/fps"
    )
    p.click("#views button:nth-child(4)")
    assert p.evaluate("""() => {
        const get = name=>stage.scene.getObjectByName(name);
        const digits = [0,1,2,3].map(i=>["proximal","middle","distal","finger",
             "stop","pressure","skin"].map(name=>get(name+i)));
        const lengths = [];
        let pairs = 0;
        for(const r of takes.filter(x=>x.run===2)){
            for(const t of r.bow.join ? [0,.01,.02,.31] : [.31]){
                const h=leftSample(r,t);
                stage.pose(r.start+t,4,pan);
                const lit = [];
                for(const [i,[a,b,c,f,t,s,p]] of digits.entries()){
                    const tip=f.position.clone().add(t.position);
                    const points=[a.position,b.position,c.position,tip];
                    const links=[a,b,c];
                    links.forEach((part,k)=>{
                        const l=lengths[3*i+k]??=points[k].distanceTo(points[k+1]);
                        const end=new THREE.Vector3(0,l,0).applyQuaternion(part.quaternion)
                            .add(part.position);
                        if(!(end.distanceTo(points[k+1])<1e-5)) throw Error("joint "+r.k);
                    });
                    if(s.visible!==padSeated(h,3-i)) throw Error("finger indicator "+r.k);
                    if(s.visible)lit.push(tip.clone().add(p.position)
                        .add(new THREE.Vector3(0,0,-1.4*p.scale.z-.267)));
                }
                if(t===.31 && lit.length!==(r.bow.finger ? 1 : 0)) throw Error("pad "+r.k);
                if(lit.length===2)pairs++;
                if(!lit.length)continue;
                const wire=get("string"+(3-h[32]));
                if(wire.getObjectByName("betweenStops").visible!==(lit.length===2))
                    throw Error("string exchange "+r.k);
                for(const [j,point] of lit.entries()){
                    const span=wire.getObjectByName(j?"toNut":"toBridge");
                    const end=new THREE.Vector3(0,span.scale.y*.5,0)
                        .applyQuaternion(span.quaternion).add(span.position);
                    if(!(end.distanceTo(point)<.03))throw Error("contact "+r.k);
                }
            }
        }
        return pairs>0;
    }""")
    p.evaluate("seek(startTime()+2.4)")
    assert "无名指" in p.inner_text("#action")
    p.click("#views button:first-child")
    assert "按弦" not in p.inner_text("#action")
    p.evaluate("seek(startTime()+2.4)")
    assert p.evaluate("""() => {
        $('aTrack').click();
        const a=current.run===1 && running && source && current.index===2 &&
            Math.abs(position-startTime()-2.4)<.1;
        seek(startTime()+2.4);
        $('bTrack').click();
        return a && current.run===2 && running && current.index===2 &&
            Math.abs(position-startTime()-2.4)<.1;
    }""")
    p.evaluate("seek(startTime()+2.4)")
    p.click("#phrasePlay")
    assert p.evaluate("running && preview && Math.abs(preview.end-startTime()-8)<1e-6")
    p.evaluate("seek(startTime()+2.4)")
    p.click("#levels button:nth-child(4)")
    assert p.evaluate("current.run===2 && current.index===3")
    p.focus("#sheet")
    p.keyboard.press("ArrowRight")
    assert p.evaluate("current.run===2 && current.index===4")
    p.evaluate("seek(endTime())")
    assert "94 / 94" in p.inner_text("#tally") and "击打 0" in p.inner_text("#tally")
    p.click("#aTrack")
    assert p.evaluate("running && current.run===1 && current.index===0")
    p.evaluate("seek(endTime())")
    assert p.evaluate("current.run===1 && current.index===93 && !running")
    p.click("#lesson")
    p.evaluate("seek(takes.find(x=>x.event.impact).event.impact/fps)")
    assert p.inner_text("#phase") == "触肩"
    assert "全句未过" in p.inner_text("#arcStatus")
    p.evaluate("seek(duration)")
    assert p.evaluate("buttons.filter(b=>b.textContent==='★').length===94")
    impacts = p.evaluate("takes.filter(r=>r.event.impact!=null).length")
    assert f"击打 {impacts}" in p.inner_text("#tally")
    for w in (1440, 1024, 768, 390, 360):
        p.set_viewport_size({"width": w, "height": 820})
        assert p.evaluate("""document.body.scrollWidth<=innerWidth &&
            ['arcPanel','violinPanel','tools','transport','sheet'].every(id=>
                $(id).scrollWidth<=$(id).clientWidth+1)"""), w
    print(
        "phrase controls, A/B sync, staff, transport, impacts and layout OK", flush=True
    )


def melody_checks(p):
    p.wait_for_function("!!stage && !!current")
    if p.evaluate("!!DATA.phrasing"):
        return concert_checks(p)
    if p.evaluate("!!DATA.violin"):
        return violin_checks(p)
    coupled = p.evaluate("!!DATA.physical")
    assert p.evaluate(
        "noteCount=>notes.length===noteCount && !!firstFinal", 42 if coupled else 14
    )
    assert p.locator("#handPanel").is_visible() == coupled
    assert p.locator("#sheet").is_visible()
    assert p.evaluate("""() => {
      const point = () => stage.tip.getWorldPosition(new THREE.Vector3());
      const shoulder = () => stage.shoulder.getWorldPosition(new THREE.Vector3());
      for (const r of takes) {
        const pose = t=>stage.pose(t,1,pan);
        pose(r.start+.45);
        const violin=stage.scene.getObjectByName("violin");
        for (let j=0;j<4;j++) {
          const node=stage.scene.getObjectByName("stop"+j);
          if (!node.userData.link || !node.children.some(o=>o.isMesh)) return false;
          const tip=violin.worldToLocal(node.getWorldPosition(new THREE.Vector3()));
          const z=25.485+(22.45-25.485)*(tip.x+6)/154;
          if (r.left) {
            const h=leftSample(r,.45), scale=154/.33, digit=3-j;
            const skin=stage.scene.getObjectByName("skin"+j);
            if (Math.abs(tip.x-148+scale*h[8+digit])>1e-6 ||
                Math.abs(tip.z-z-1.667-scale*(.0026-h[12+digit]))>1e-6 ||
                Math.abs(skin.scale.z-1+scale*h[16+digit]/2.8)>1e-6) return false;
            if (j===r.finger) {
              const wire=stage.scene.getObjectByName("toBridge");
              if (!wire.userData.link || wire.scale.y<75) return false;
              const end=violin.worldToLocal(wire.localToWorld(new THREE.Vector3(0,.5,0)));
              const bottom=violin.worldToLocal(skin.localToWorld(new THREE.Vector3(0,0,-1.4)));
              if (Math.abs(end.x-bottom.x)>.001 || Math.abs(bottom.z-end.z-.267)>.03)
                return false;
              if(r.audio.passed && h[4]<=0) return false;
            }
          } else if (j===r.finger) {
            if (Math.abs(tip.x-148+r.bow.stop*154/.33)>1e-6 ||
                Math.abs(tip.z-z-1.667)>1e-6) return false;
          } else if (tip.z-z<6) return false;
        }
        if (r.audio.passed) {
          if (r.event.impact!=null) return false;
          continue;
        }
        const frame=r.event.impact;
        pose((frame-1)/fps);
        if (point().distanceTo(shoulder())<.1) return false;
        pose(frame/fps);
        if (point().distanceTo(shoulder())>1e-4) return false;
      }
      return true;
    }""")
    print("all stops and failed-note shoulder frames OK", flush=True)
    p.click("#nextMiss")
    assert p.evaluate("!current.audio.passed && position===current.start")
    p.evaluate("seek(current.event.impact/fps)")
    assert p.inner_text("#phase") == "触肩"
    assert "击打 1" in p.inner_text("#tally")
    assert "未通过" in p.inner_text("#verdict")
    p.click("#prev")
    p.keyboard.press("ArrowRight")
    assert p.evaluate("current.index") == (2 if coupled else 1)
    p.click("#notation")
    assert p.locator("#sheet").is_hidden()
    p.click("#notation")
    p.click("#views button:nth-child(4)")
    assert p.evaluate("camera===4")
    p.locator("#sheet").scroll_into_view_if_needed()
    x, y = p.evaluate("""() => {
      const b=sheet.getBoundingClientRect(), l=layout();
      return [b.x+b.width*l.heads[3].x/l.w,b.y+b.height/2];
    }""")
    p.mouse.click(x, y)
    assert p.evaluate("!running && current.index===3")
    p.keyboard.press("ArrowRight")
    assert p.evaluate(
        "current.index===4 && current.n.name===(DATA.physical?'F#5':'E5')"
    )
    p.click("#alternatives button:first-child")
    p.wait_for_function("!running && seen(current)")
    assert p.evaluate("current.index===4 && !current.audio.passed && !source")
    p.click("#recital")
    assert p.evaluate("""recital && running && source && ctx.state==='running' &&
        endTime()-startTime()===(DATA.physical?48:16) && current.run===finalRun""")
    p.evaluate("seek(startTime()+7.4)")
    assert p.evaluate("current.index===6 && current.n.beats===2")
    p.keyboard.press("ArrowRight")
    assert p.evaluate("current.n.name===(DATA.physical?'D5':'C5') && current.index===7")
    if coupled:
        p.evaluate("seek(firstFinal.start+4.5)")
        assert p.inner_text("#touch") == "压实"
        assert p.inner_text("#force") == "1.30 N"
        assert p.inner_text("#squash") == "0.361 mm"
        p.evaluate("seek(firstFinal.start+40.3)")
        assert p.evaluate("current.index===35 && layout().first===8")
    p.evaluate("seek(endTime()-.1,true)")
    p.wait_for_function("!running && position===endTime()")
    assert ("42 / 42" if coupled else "14 / 14") in p.inner_text("#tally")
    assert "击打 0" in p.inner_text("#tally")
    p.click("#lesson")
    p.evaluate("seek(duration)")
    assert ("击打 20" if coupled else "击打 7") in p.inner_text("#tally")
    assert p.evaluate("!recital && !running")
    for width in (1440, 1024, 768, 390, 360):
        p.set_viewport_size({"width": width, "height": 820})
        assert p.evaluate("""document.body.scrollWidth<=innerWidth &&
            ['tools','transport','sheet'].every(id=>$(id).scrollWidth<=$(id).clientWidth+1)"""), (
            width
        )
    print(
        "melody notes, replay, whole performance, counters and responsive layout OK",
        flush=True,
    )


def main(html, exe, live=False, studio=False):
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as td:
        b = pw.chromium.launch(
            executable_path=exe,
            args=["--disable-webgl"]
            if live and not studio
            else ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        p = b.new_page(viewport={"width": 1366, "height": 840}, device_scale_factor=0.8)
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
                    "3" if studio else "10",
                    "--no-browser",
                    *(["--studio"] if studio else []),
                ],
                stdout=subprocess.PIPE,
                text=True,
            )
            try:
                url = child.stdout.readline().strip()
                p.goto(url)
                p.wait_for_selector("#scene", state="attached")
                if studio:
                    p.wait_for_function(
                        "!!stage.pose && !DATA.live && queue.length===9"
                    )
                    assert p.evaluate("""queue.every((q,i,rows)=>
                      q.i===Math.floor(i/3) && q.j===i%3 &&
                      q.offset===(i?rows[i-1].offset+rows[i-1].row.event.ready+3:0) &&
                      q.row.event.impact>q.row.event.verdict && q.prior===i)""")
                    p.evaluate("playEntry(queue.length-1);seek(duration)")
                    assert "击打 9" in p.inner_text("#tally")
                    assert (Path(td) / "run" / "MonoBow-Studio.html").exists()
                    print("live 3D studio, ordered appends and offline export OK")
                else:
                    p.wait_for_selector("#follow")
                    p.wait_for_function("train.length > 1")
                    p.click("#follow")
                    p.click("#marks button:first-child")
                    assert p.evaluate("idx") == 0
                    p.wait_for_function("!DATA.live")
                    assert p.evaluate(
                        "train.length===10 && tests.length===36 && idx===0"
                    )
                    assert p.evaluate('!document.getElementById("test").disabled')
                    assert (Path(td) / "run" / "MonoBow.html").exists()
                    print("live stream, incremental history and frozen validation OK")
            finally:
                child.terminate()
                child.wait(timeout=10)
        else:
            p.goto(html.resolve().as_uri())
            if p.locator("#recital").count():
                melody_checks(p)
            elif p.locator("#presentation").count():
                studio_checks(p)
            else:
                dashboard_checks(p, studio)
        b.close()
        assert not errors, errors


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", type=Path, default=Path("run/MonoBow.html"))
    ap.add_argument("--exe")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--studio", action="store_true")
    main(**vars(ap.parse_args()))
