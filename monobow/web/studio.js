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
let noticeID, drag, loop, audio, began, at;
const original = edit.takes.slice();
const sourceMode = edit.mode;
let endTime = edit.duration,
  playUntil = Infinity;
const labels = ["标准工况", "低弦位", "高弦位"];
const liveSession = !!edit.stream;
let pending = false;
const activeAudio = new Map();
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
  if (!audio) audio = new AudioContext();
}
function stopAudio() {
  for (const player of activeAudio.values()) {
    player.stop();
    player.disconnect();
  }
  activeAudio.clear();
}
// Schedule against the audio clock. Keep only the current and upcoming
// strokes in Web Audio so live appends never restart the current stroke.
function queueAudio() {
  if (!playing || videoMode || muted || t >= endTime) return;
  for (let i = cue(t).i; i < edit.takes.length; i++) {
    const row = edit.takes[i];
    if (row.start >= playUntil || row.start > t + 5) break;
    if (activeAudio.has(i)) continue;
    const pcm = new Int16Array(bytes(row.clip).buffer);
    const buffer = audio.createBuffer(1, pcm.length, edit.sr);
    const channel = buffer.getChannelData(0);
    for (let j = 0; j < pcm.length; j++) channel[j] = pcm[j] / 32768;
    const player = audio.createBufferSource();
    player.buffer = buffer;
    player.playbackRate.value = rate;
    player.connect(audio.destination);
    const pos = Math.max(row.start, at + (audio.currentTime - began) * rate);
    const duration = Math.min(playUntil, row.end) - pos;
    if (duration <= 0) {
      player.disconnect();
      continue;
    }
    activeAudio.set(i, player);
    player.onended = () => {
      if (activeAudio.get(i) === player) activeAudio.delete(i);
      player.disconnect();
    };
    player.start(
      began + (pos - at) / rate,
      Math.max(0, pos - row.start),
      duration,
    );
  }
}
function restartAudio() {
  stopAudio();
  initAudio();
  audio.resume();
  began = audio.currentTime;
  at = t;
  queueAudio();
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

const descriptions = {
  bows: "按训练顺序播放每一弓。每弓收弓后独立判定，失败一次挥鞭一次，通过则回望、点头。每轮三种工况都通过，学习器才判定该轮达标。",
  rounds:
    "每轮播放一弓。只要有工况失败，就播放失败中得分最低的一弓并挥鞭。三种工况都通过时播放其中得分最低的一弓，不挥鞭。",
  standard:
    "每轮只播放标准工况。是否挥鞭由这一弓的听音结果决定，不代表整轮三种工况的综合结果。",
};
let announced = "",
  lastVerdict = -1;
function markers(e, visible) {
  const list = !visible
    ? [["收弓", e.verdict]]
    : e.impact != null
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
    const b = document.createElement("button");
    b.textContent = label + " · " + (frame / edit.fps).toFixed(2) + "s";
    b.dataset.frame = frame;
    b.onclick = () => {
      pause();
      seek(frame / edit.fps);
    };
    $("events").append(b);
  }
  if (visible && e.impact != null) {
    const preview = document.createElement("button");
    preview.id = "swing";
    preview.textContent = "▶ 试听挥鞭与触肩";
    preview.onclick = () => {
      pause();
      seek(e.wind / edit.fps);
      if (muted) note("当前已静音，点击扬声器可开启声音");
      playUntil = (e.impact + 36) / edit.fps;
      play();
    };
    $("events").append(preview);
  }
}
// Keep the ten-round comparison in sync with seeks and newly arrived bouts.
// A cell only acquires a colour after the associated decision is visible.
function showTrend(current, judged, strikes) {
  const trend = $("trend"),
    rows = edit.takes;
  const group = edit.mode === "bows" ? 30 : 10;
  trend.hidden =
    rows.length <= group ||
    rows.some(
      (r, i) => r.trial !== rows[0].trial + Math.floor(i / (group / 10)),
    );
  if (trend.hidden) return;
  if (trend.childElementCount !== Math.ceil(rows.length / group)) {
    trend.replaceChildren();
    for (let start = 0; start < rows.length; start += group) {
      const b = document.createElement("button");
      b.onclick = () => seek(rows[start].start);
      b.append(
        document.createElement("b"),
        document.createElement("small"),
        document.createElement("span"),
      );
      trend.append(b);
    }
  }
  for (let k = 0; k < trend.childElementCount; k++) {
    const b = trend.children[k],
      start = k * group,
      end = Math.min(rows.length, start + group);
    const [label, count, cells] = b.children;
    label.textContent =
      "第 " + rows[start].trial + "–" + rows[end - 1].trial + " 轮";
    b.classList.toggle("current", current >= start && current < end);
    const before = rows[start].priorHits;
    const hits =
      (current < end ? strikes : (rows[end]?.priorHits ?? strikes)) - before;
    count.textContent = judged <= start ? "待播放" : "击打 " + hits + " 次";
    while (cells.childElementCount < end - start)
      cells.append(document.createElement("i"));
    for (let j = start; j < end; j++) {
      const cell = cells.children[j - start];
      const state = j >= judged ? "" : rows[j].audio.passed ? "ok" : "miss";
      if (cell.className !== state) cell.className = state;
    }
  }
}
function showTake() {
  const { r, i } = cue(t),
    frame = t * edit.fps + 1e-7;
  const state = acting(r.event, frame);
  const visible = frame >= r.event.verdict;
  const done = frame >= (r.event.confirm ?? r.event.verdict);
  const impact = frame >= (r.event.impact ?? Infinity);
  $("phase").textContent = phases[state.phase];
  if (selection !== i || lastVerdict !== visible) markers(r.event, visible);
  lastVerdict = visible;
  const buttons = $("events").querySelectorAll("button[data-frame]");
  buttons.forEach((b, k) =>
    b.classList.toggle(
      "current",
      frame >= +b.dataset.frame &&
        (!buttons[k + 1] || frame < +buttons[k + 1].dataset.frame),
    ),
  );
  const signature = [i, done, impact, edit.takes.length, edit.mode].join("/");
  if (announced === signature) return;
  announced = signature;
  const strip = $("takes");
  const judged = i + Number(done);
  const strikes = r.priorHits + Number(impact);
  showTrend(i, judged, strikes);
  $("tally").textContent =
    "已判 " +
    judged +
    " / " +
    edit.takes.length +
    "　通过 " +
    (i - r.priorHits + Number(done && r.audio.passed)) +
    "　击打 " +
    strikes;
  $("count").textContent = "第 " + r.trial + " 轮 · " + labels[r.rig];
  $("jump").selectedIndex = i;
  $("before").disabled = i === 0;
  $("after").disabled = i === edit.takes.length - 1;
  Array.from(strip.children).forEach((b, j) => {
    const measured = j < judged;
    const pass = edit.takes[j].audio.passed;
    b.classList.toggle("active", i === j);
    b.classList.toggle("ok", measured && pass);
    b.classList.toggle("miss", measured && !pass);
    b.lastChild.textContent = measured
      ? pass
        ? "通过"
        : "未通过"
      : i === j
        ? "听音中"
        : "待播放";
  });
  if (selection !== i) {
    const node = strip.children[i];
    strip.scrollLeft =
      node.offsetLeft - (strip.clientWidth - node.offsetWidth) / 2;
  }
  selection = i;
  const a = r.audio;
  $("heading").textContent =
    "第 " + r.trial + " 轮　" + labels[r.rig] + " · " + r.rule;
  $("decision").textContent = done
    ? a.passed
      ? "通过"
      : r.reasons.join(" · ")
    : "听完这一弓再判定";
  $("decision").className = done ? (a.passed ? "ok" : "miss") : "";
  const stats = [
    "弓压 " + r.stroke.load.toFixed(3) + " N",
    "弓速 " + (r.stroke.speed * 1000).toFixed(1) + " mm/s",
  ];
  if (done) {
    stats.push(
      "稳定窗 " + a.hits + "/" + a.frames,
      a.pitch == null
        ? "未检测到音高"
        : "音高中位数 " + a.pitch.toFixed(2) + " Hz",
      "音量波动 " + a.sigma.toFixed(2) + " dB",
    );
    if (edit.mode === "rounds" || (edit.mode === "bows" && r.rig === 2))
      stats.push("整轮 " + r.results.filter(Boolean).length + "/3 通过");
  }
  $("stats").replaceChildren(
    ...stats.map((text) => {
      const s = document.createElement("span");
      s.textContent = text;
      return s;
    }),
  );
}
function addRows(rows) {
  const strip = $("takes"),
    select = $("jump");
  let hits = edit.takes.at(-1)?.priorHits ?? 0;
  if (edit.takes.at(-1)?.event.impact != null) hits++;
  for (const src of rows) {
    if (
      (edit.mode === "rounds" && !src.representative) ||
      (edit.mode === "standard" && src.rig !== 0)
    )
      continue;
    const base = Math.round(endTime * edit.fps);
    const delta = base - Math.round(src.start * edit.fps);
    const event = Object.fromEntries(
      Object.entries(src.event).map(([k, v]) => [k, v + delta]),
    );
    endTime = (event.ready + 3) / edit.fps;
    const row = {
      ...src,
      event,
      start: base / edit.fps,
      stop: event.verdict / edit.fps,
      end: endTime,
      priorHits: hits,
    };
    const i = edit.takes.push(row) - 1;
    if (event.impact != null) hits++;
    const b = document.createElement("button");
    const label = document.createElement("b");
    label.textContent = "第 " + row.trial + " 轮";
    const rig = document.createElement("small");
    rig.textContent = labels[row.rig];
    b.append(label, rig, document.createElement("span"));
    b.onclick = () => seek(row.start);
    strip.append(b);
    select.add(new Option(label.textContent + " · " + rig.textContent, i));
  }
  edit.duration = endTime;
  timeline.max = endTime;
  $("stream").textContent = liveSession
    ? (edit.stream ? "训练中 · " : "已完成 · ") +
      original.length / 3 +
      " / " +
      edit.budget +
      " 轮"
    : "训练回放";
}
function setMode(mode, trial) {
  edit.takes = [];
  edit.mode = mode;
  endTime = 0;
  selection = -1;
  announced = "";
  $("trend").replaceChildren();
  $("takes").replaceChildren();
  $("jump").replaceChildren();
  $("caption").textContent = descriptions[mode];
  addRows(original);
  t = edit.takes.find((r) => r.trial === trial)?.start ?? 0;
}
$("mode").value = sourceMode;
$("mode").disabled = sourceMode !== "bows" || !!$("mp4").textContent;
$("mode").onchange = () => {
  const trial = cue(t).r.trial;
  pause();
  setMode($("mode").value, trial);
  draw();
};
$("jump").onchange = () => seek(edit.takes[$("jump").selectedIndex].start);
$("before").onclick = () => seek(edit.takes[Math.max(0, cue(t).i - 1)].start);
$("after").onclick = () =>
  seek(edit.takes[Math.min(edit.takes.length - 1, cue(t).i + 1)].start);
setMode(sourceMode);
async function follow() {
  try {
    const resp = await fetch("/bows/" + original.length, { cache: "no-store" });
    if (!resp.ok) throw Error("HTTP " + resp.status);
    const update = await resp.json();
    if (update.error) throw Error("训练异常");
    original.push(...update.bows);
    edit.stream = !update.finished;
    addRows(update.bows);
    if (pending && t < endTime) {
      pending = false;
      play();
    }
    if (!playing && update.bows.length) draw();
    if (edit.stream) setTimeout(follow, update.bows.length ? 150 : 900);
    else pending = false;
  } catch (e) {
    $("stream").textContent = "训练连接中断";
    note("训练连接中断，请检查本地训练服务", true);
  }
}
if (liveSession) follow();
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
  }
  const { r } = cue(t);
  displayStaff(staff, scoreState(t), Math.min(t, r.stop) - r.start, r.stop - r.start);
}
function nextFrame() {
  if (!playing) return;
  t = Math.min(
    endTime,
    playUntil,
    videoMode ? film.currentTime : at + (audio.currentTime - began) * rate,
  );
  queueAudio();
  draw();
  if (t >= Math.min(endTime, playUntil)) {
    const wait = edit.stream && t === endTime;
    pause();
    pending = wait;
    if (videoMode && t < endTime) film.currentTime = t;
    return;
  }
  loop = requestAnimationFrame(nextFrame);
}
function pause() {
  playUntil = Infinity;
  pending = false;
  stopExample();
  playing = false;
  film.pause();
  stopAudio();
  cancelAnimationFrame(loop);
  icons();
}
function play() {
  stopExample();
  pending = false;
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
  playUntil = Infinity;
  pending = false;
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
  surface.hidden = !film.hidden;
  staff.hidden = false;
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
bindScrub(staff, () => {
  const { r } = cue(t);
  return { key: r, start: r.start, stop: r.stop, position: t, playing };
}, (time, resume) => {
  if (!resume) pause();
  seek(time);
  if (resume && !playing) play();
}, true);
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
stage.ondblclick = (e) => {
  if (!surface.hidden && e.target !== staff) cameraView();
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
