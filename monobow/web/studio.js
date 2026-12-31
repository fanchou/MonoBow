// The film and the optional 3D viewport share a single transport.
const $ = (id) => document.getElementById(id),
  film = $("film"),
  stage = $("stage"),
  surface = $("surface"),
  staff = $("staff"),
  timeline = $("time");
const pan = { az: 0, el: 0, zoom: 1 };
let engine = null,
  free = false,
  mode = 0,
  t = 0,
  playing = false,
  muted = false,
  rate = 1,
  selection = -1;
let noticeID, drag, loop, source, audio, track, began, at;
const endTime = edit.duration;
let playUntil = endTime;
timeline.max = endTime;
function note(s, persist = false) {
  clearTimeout(noticeID);
  $("notice").textContent = s;
  $("notice").hidden = false;
  if (!persist) noticeID = setTimeout(() => ($("notice").hidden = true), 2300);
}
function bytes(raw) {
  let data = atob(raw),
    u = new Uint8Array(data.length);
  for (let i = 0; i < data.length; i++) u[i] = data.charCodeAt(i);
  return u;
}
function payload(id, type) {
  let tag = $(id);
  if (!tag.textContent) return "";
  let url = URL.createObjectURL(new Blob([bytes(tag.textContent)], { type }));
  tag.textContent = "";
  return url;
}
let videoMode =
  !!$("mp4").textContent &&
  !!film.canPlayType('video/mp4; codecs="avc1.64002A"');
function initAudio() {
  if (audio) return;
  audio = new AudioContext();
  let pcm = new Int16Array(bytes(edit.pcm).buffer);
  track = audio.createBuffer(1, pcm.length, edit.sr);
  let x = track.getChannelData(0);
  for (let j = 0; j < x.length; j++) x[j] = pcm[j] / 32768;
}
function stopAudio() {
  if (source) {
    source.stop();
    source.disconnect();
    source = null;
  }
}
function restartAudio() {
  stopAudio();
  initAudio();
  audio.resume();
  began = audio.currentTime;
  at = t;
  if (muted) return;
  source = audio.createBufferSource();
  source.buffer = track;
  source.playbackRate.value = rate;
  source.connect(audio.destination);
  source.start(0, t, playUntil - t);
}
let example = null;
function stopExample() {
  if (!example) return;
  example.source.onended = null;
  example.source.stop();
  example.source.disconnect();
  example.button.classList.remove("playing");
  example.button.querySelector("b").textContent = example.label;
  example = null;
}
function audition(clip, button) {
  const again = example?.button === button;
  pause();
  if (again) return;
  initAudio();
  audio.resume();
  const pcm = new Int16Array(bytes(clip.pcm).buffer);
  const buffer = audio.createBuffer(1, pcm.length, edit.sr);
  const channel = buffer.getChannelData(0);
  for (let i = 0; i < pcm.length; i++) channel[i] = pcm[i] / 32768;
  const player = audio.createBufferSource();
  player.buffer = buffer;
  player.connect(audio.destination);
  const label = button.querySelector("b").textContent;
  example = { source: player, button, label };
  button.classList.add("playing");
  button.querySelector("b").textContent = label.replace("▶", "■");
  player.onended = () => {
    if (example?.source === player) stopExample();
  };
  player.start();
}
if (edit.retries) {
  const { cases, total, first, passed, order } = edit.retries;
  const picker = $("caseList");
  $("recovery").hidden = false;
  $("totals").textContent =
    `首弓通过 ${first} / ${total}　最多 ${order.length} 弓通过 ${passed} / ${total}　动作顺序 ${order.join(" → ")}`;
  const titles = {
    test: "固定",
    blind: "随机",
    reserve: "扩展 A",
    fresh: "扩展 B",
    confirmation: "独立确认",
  };
  cases.forEach((c, i) =>
    picker.add(
      new Option(
        `${titles[c.panel]} · ${String(c.id).padStart(2, "0")}　${c.clips.length} 弓`,
        i,
      ),
    ),
  );
  picker.hidden = !cases.length;
  picker.onchange = () => {
    stopExample();
    const { rig, clips } = cases[picker.selectedIndex];
    $("condition").textContent =
      `弦高偏移 ${(rig.height * 1e6).toFixed(1)} μm　摩擦系数 ${rig.mu.toFixed(3)}　张力 ${rig.tension.toFixed(3)} N　速度扰动 ${(rig.tracking * 100).toFixed(2)}%`;
    $("compare").replaceChildren();
    clips.forEach((clip, i) => {
      const b = document.createElement("button");
      const label = document.createElement("b"),
        stats = document.createElement("span");
      if (clip.passed) b.className = "ok";
      label.textContent = `▶　第 ${i + 1} 弓 · 动作 ${clip.trial} · ${clip.passed ? "通过" : "未通过"}`;
      stats.textContent = `稳定窗 ${clip.hits}/100　波动 ${clip.sigma.toFixed(2)} dB`;
      b.append(label, stats);
      b.onclick = () => audition(clip, b);
      $("compare").append(b);
    });
  };
  if (cases.length) picker.onchange();
}
if (edit.uncut)
  $("caption").textContent =
    "逐轮回放标准工况的完整录音。每次收弓后，根据听音结果决定动作。";
const phases = {
  playing: "演奏中",
  freeze: "停弓",
  look: "转头",
  wind: "扬鞭",
  impact: "触肩",
  recoil: "受击",
  reset: "复位",
  ready: "待命",
  waiting: "等待",
  passed: "通过",
};
function markers(e) {
  const list =
    e.impact != null
      ? [
          ["判错", e.verdict],
          ["转头", e.look],
          ["扬鞭", e.wind],
          ["触肩", e.impact],
          ["回弹", e.impact + 3],
          ["复位", e.ready],
        ]
      : [
          ["收弓", e.verdict],
          ["回望", e.look],
          ["确认通过", e.confirm],
          ["点头", e.confirm + 50],
        ];
  $("events")
    .querySelectorAll("button")
    .forEach((el) => el.remove());
  for (const [label, frame] of list) {
    if (frame >= edit.duration * edit.fps) continue;
    const b = document.createElement("button");
    b.textContent = label + " · " + (frame / edit.fps).toFixed(2) + "s";
    b.dataset.frame = frame;
    b.onclick = () => {
      pause();
      seek(frame / edit.fps);
    };
    $("events").appendChild(b);
  }
  if (e.impact != null) {
    const preview = document.createElement("button");
    preview.id = "swing";
    preview.textContent = "▶ 试听挥鞭与触肩";
    preview.onclick = () => {
      pause();
      seek(e.wind / edit.fps);
      if (muted) note("当前已静音，点击扬声器可开启声音");
      playUntil = Math.min(endTime, (e.impact + 36) / edit.fps);
      play();
    };
    $("events").appendChild(preview);
  }
}
function showTake() {
  const { r, i } = cue(t);
  const frame = t * edit.fps;
  const state = acting(r.event, frame);
  $("phase").textContent = phases[state.phase];
  if (selection !== i) markers(r.event);
  const buttons = $("events").querySelectorAll("button[data-frame]");
  buttons.forEach((b, k) =>
    b.classList.toggle(
      "current",
      frame + 1e-7 >= Number(b.dataset.frame) &&
        (!buttons[k + 1] ||
          frame + 1e-7 < Number(buttons[k + 1].dataset.frame)),
    ),
  );
  if (selection === i) return;
  selection = i;
  Array.from($("takes").children).forEach((o, j) =>
    o.classList.toggle("active", i === j),
  );
  $("heading").textContent =
    "第 " +
    r.trial +
    " 轮　" +
    r.rule +
    "  ·  " +
    (r.audio.passed ? "通过" : "未通过");
  const a = r.audio;
  $("stats").innerHTML = [
    "弓压 " + r.stroke.load.toFixed(3) + " N",
    "弓速 " + (r.stroke.speed * 1000).toFixed(1) + " mm/s",
    "音高中位数 " + a.pitch.toFixed(2) + " Hz",
    "音量波动 " + a.sigma.toFixed(2) + " dB",
    "基频占比 " + (100 * a.fundamental).toFixed(1) + "%",
  ]
    .map((x) => "<span>" + x + "</span>")
    .join("");
}
edit.takes.forEach((r, i) => {
  let b = document.createElement("button");
  b.innerHTML =
    "<small>" +
    String(i + 1).padStart(2, "0") +
    "　/　" +
    r.start.toFixed(2) +
    " s</small><b>第 " +
    r.trial +
    " 轮 · " +
    "<span class=rule></span>" +
    "</b><span>稳定窗 " +
    r.audio.hits +
    " / " +
    r.audio.frames +
    (r.audio.passed ? "　<i>通过</i>" : "") +
    "</span>";
  b.querySelector(".rule").textContent = r.rule;
  b.onclick = () => seek(r.start);
  $("takes").appendChild(b);
});
function icons() {
  $("play").innerHTML =
    '<svg viewBox="0 0 20 20"><path d="' +
    (playing ? "M5 4H8V16H5Z M12 4H15V16H12Z" : "M6 3L17 10L6 17Z") +
    '"/></svg>';
  $("mute").innerHTML =
    '<svg viewBox="0 0 24 24"><path d="M3 9H7L12 5V19L7 15H3Z ' +
    (muted ? "M16 9L22 15M22 9L16 15" : "M16 8Q19 12 16 16M19 5Q25 12 19 19") +
    '"/></svg>';
  $("mute").title = muted ? "开启声音" : "静音";
}
function fit() {
  if (!engine || surface.hidden) return;
  const width = Math.max(
    480,
    Math.min(
      1920,
      Math.round((stage.clientWidth * devicePixelRatio) / 16) * 16,
    ),
  );
  if (width !== surface.width) engine.R.setSize(width, (width * 9) / 16, false);
}
function draw() {
  timeline.value = t;
  $("watch").textContent =
    t.toFixed(2).padStart(5, "0") + " / " + endTime.toFixed(2);
  showTake();
  if (engine && !surface.hidden) {
    engine.pose(t, mode, pan);
    engine.draw();
    paintScore(staff, scoreState(t));
  }
}
function nextFrame() {
  if (!playing) return;
  t = Math.min(
    playUntil,
    videoMode ? film.currentTime : at + (audio.currentTime - began) * rate,
  );
  draw();
  if (t >= playUntil) {
    pause();
    if (videoMode && t < endTime) film.currentTime = t;
    return;
  }
  loop = requestAnimationFrame(nextFrame);
}
function pause() {
  playUntil = endTime;
  stopExample();
  playing = false;
  film.pause();
  stopAudio();
  cancelAnimationFrame(loop);
  icons();
}
function play() {
  stopExample();
  if (playing) return;
  if (t >= endTime - 0.002) seek(0);
  playing = true;
  icons();
  if (videoMode)
    film.play().catch((e) => {
      if (e.name !== "AbortError") fallback();
    });
  else restartAudio();
  loop = requestAnimationFrame(nextFrame);
}
function seek(s) {
  playUntil = endTime;
  t = Math.max(0, Math.min(endTime, s));
  if (videoMode) film.currentTime = t;
  else if (playing) restartAudio();
  draw();
}
function cameraView() {
  const manual = mode !== 0 || free;
  if (manual || !videoMode) {
    if (!engine)
      try {
        engine = setupStudio(surface);
      } catch (e) {
        mode = 0;
        free = false;
        $("cam").value = "0";
        note(
          videoMode
            ? "当前设备无法启动 WebGL，继续播放视频"
            : "请在支持 WebGL 的浏览器打开本文件",
          true,
        );
        return;
      }
  }
  $("orbit").classList.toggle("on", manual);
  $("orbit").textContent = manual ? "返回分镜" : "自由视角";
  film.hidden = manual || !videoMode;
  staff.hidden = surface.hidden = !film.hidden;
  Object.assign(pan, { az: 0, el: 0, zoom: 1 });
  fit();
  draw();
}
function fallback() {
  if (!videoMode) return;
  const was = playing;
  pause();
  videoMode = false;
  cameraView();
  if (was) play();
}
film.onerror = fallback;
film.onended = () => {
  pause();
  t = endTime;
  draw();
};
film.onloadedmetadata = () => {
  film.currentTime = t;
};
if (videoMode) film.src = payload("mp4", "video/mp4");
function toggle() {
  playing ? pause() : play();
}
function step(n) {
  pause();
  seek((Math.round(t * edit.fps) + n) / edit.fps);
}
$("play").onclick = toggle;
$("prev").onclick = () => step(-1);
$("next").onclick = () => step(1);
$("speed").onchange = (e) => {
  rate = +e.target.value;
  film.playbackRate = rate;
  if (!videoMode && playing) restartAudio();
};
$("mute").onclick = () => {
  muted = !muted;
  film.muted = muted;
  if (!videoMode && playing) restartAudio();
  icons();
};
$("full").onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await $("deck").requestFullscreen();
  } catch {
    if (!film.hidden && film.webkitEnterFullscreen)
      film.webkitEnterFullscreen();
    else note("当前浏览器不支持全屏");
  }
};
timeline.oninput = () => seek(+timeline.value);
$("cam").onchange = (e) => {
  mode = +e.target.value;
  free = false;
  cameraView();
};
$("orbit").onclick = () => {
  free = !(free || mode);
  mode = 0;
  $("cam").value = "0";
  cameraView();
  if (free) note("拖动旋转 · 滚轮缩放 · 双击复位");
};
stage.onpointerdown = (e) => {
  drag = { x: e.clientX, y: e.clientY, az: pan.az, el: pan.el, moved: false };
  stage.setPointerCapture(e.pointerId);
};
stage.onpointermove = (e) => {
  if (!drag || surface.hidden) return;
  let dx = e.clientX - drag.x,
    dy = e.clientY - drag.y;
  if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
  pan.az = drag.az - dx * 0.006;
  pan.el = Math.max(-0.22, Math.min(0.87, drag.el + dy * 0.005));
  if (!playing) draw();
};
stage.onpointerup = () => {
  if (drag && !drag.moved) toggle();
  drag = null;
};
stage.onpointercancel = () => (drag = null);
stage.ondblclick = () => {
  if (!surface.hidden) cameraView();
};
stage.onwheel = (e) => {
  if (surface.hidden) return;
  e.preventDefault();
  pan.zoom = Math.min(
    2.1,
    Math.max(0.5, pan.zoom * Math.exp(e.deltaY * 0.001)),
  );
  if (!playing) draw();
};
new ResizeObserver(() => {
  fit();
  if (!playing) draw();
}).observe(stage);
let labURL;
$("toLab").hidden = !$("laboratory").textContent;
$("toLab").onclick = () => {
  pause();
  if (!labURL) labURL = payload("laboratory", "text/html;charset=utf-8");
  $("presentation").hidden = true;
  $("study").hidden = false;
  $("lab").src = labURL;
};
$("back").onclick = () => {
  $("lab").src = "about:blank";
  $("study").hidden = true;
  $("presentation").hidden = false;
  fit();
  draw();
};
document.addEventListener("keydown", (e) => {
  if (
    !$("study").hidden ||
    ["SELECT", "INPUT", "BUTTON"].includes(e.target.tagName)
  )
    return;
  if (e.code === "Space") {
    e.preventDefault();
    toggle();
  }
  if (["ArrowRight", "ArrowLeft"].includes(e.code)) {
    e.preventDefault();
    step(e.code === "ArrowRight" ? 1 : -1);
  }
});
icons();
cameraView();
