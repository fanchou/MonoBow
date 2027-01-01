"use strict";
const $ = (id) => document.getElementById(id),
  txt = (id, v) => ($(id).textContent = v),
  fmt = (v, n = 1) => (v == null ? "—" : v.toFixed(n)),
  signed = (v, n = 0) => (v == null ? "—" : (v > 0 ? "+" : "") + fmt(v, n));
// A lesson may contain hundreds of trials. Avoid allocating one JS array
// element per decoded character when starting playback.
function dataBytes(raw) {
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(raw);
  const binary = atob(raw);
  const bytes = new Uint8Array(binary.length);
  for (let j = 0; j < bytes.length; j++) bytes[j] = binary.charCodeAt(j);
  return bytes;
}
// Decode a take only on first use. Keep older self-contained lessons readable.
function poseFrames(packed, count, fields) {
  const words = new Int32Array(dataBytes(packed.i32).buffer);
  if (words.length !== count * fields) throw Error("Incomplete joint recording");
  const frames = Array.from({ length: count }, (_, i) =>
    Float64Array.from(words.subarray(i * fields, (i + 1) * fields), x => x / 1e8),
  );
  for (const [col, values] of Object.entries(packed.extra)) {
    if (values.length !== count || +col >= fields)
      throw Error("Invalid joint channel");
    for (let i = 0; i < count; ++i) frames[i][col] = values[i] / 1e8;
  }
  return frames;
}
const { notes, score, rows, fps, sr } = DATA;
const wires = "GDAE";
function fingerDistance(b) {
  return (b.stop + (b.shift || 0)) * 1000;
}
function fingerLabel(r) {
  const str = DATA.violin ? wires[Math.round(r.bow.lateral * 100 + 1.5)] : "A";
  return (
    str +
    " 弦 · " +
    (r.finger < 0
      ? "空弦"
      : 4 - r.finger + " 指　" + fmt(fingerDistance(r.bow)) + " mm")
  );
}
const fingers = { A4: -1, B4: 3, C5: 2, "C#5": 2, D5: 1, E5: 0, "F#5": 0 };
const takes = rows.map((row, k) => {
  const n = notes[row.index],
    start = row.start / fps;
  return {
    ...row,
    waist: DATA.waist?.[row.event.impact - row.event.wind],
    get left() {
      if (row.left?.i32)
        row.left = poseFrames(row.left, row.motion.length, DATA.hand_fields.length);
      return row.left;
    },
    k,
    n,
    start,
    stop: start + n.duration,
    end: start + row.frames / fps,
    event: Object.fromEntries(
      Object.entries(row.event).map(([key, v]) => [key, v + row.start]),
    ),
    finger: DATA.physical
      ? row.bow.finger
        ? 4 - row.bow.finger
        : -1
      : fingers[n.name],
    trial: row.index + 1,
    rig: row.run,
    strokes: 1,
    marks: 1,
    target: n.hz,
    pos: row.motion.map((q) => q[4]),
    gap: row.motion.map(
      (q) => (Math.max(0, q[0] - DATA.rig.height) * 154) / 0.33,
    ),
    bridge: row.motion.map((q) => q[3]),
  };
});
for (const r of takes)
  r.returnTo = clamp(((takes[r.k + 1] || r).pos[0] + 0.59) / 0.52);
const edit = {
    fps,
    melody: true,
    physical: DATA.physical,
    violin: DATA.violin,
    dexterous: DATA.dexterous,
    hand_geometry: DATA.hand_geometry,
    takes,
  },
  sheet = $("sheet"),
  surface = $("scene"),
  finalRun = DATA.passed ? takes.at(-1).run : -1,
  firstFinal = takes.find((r) => r.run === finalRun),
  duration = DATA.frames / fps,
  pan = { az: 0, el: 0, zoom: 1, lab: true };
let referenceMode = false;
let stage,
  camera = 1;
try {
  stage = setupStudio(surface, true);
} catch (e) {
  console.warn(e);
  surface.hidden = true;
  $("views").textContent = "WebGL 不可用 · 听音模式";
}
let position = 0,
  running = false,
  contextLost = false,
  recital = false,
  rate = 1,
  origin = 0,
  ctx,
  source,
  gain,
  raf,
  muted = false,
  buffer,
  current,
  viewKey = "";
const pickupTime = DATA.pickup ? DATA.pickup.steps / DATA.pickup.hz : 0;
const track = () => (referenceMode ? 1 : finalRun);
const endTime = () =>
  !recital
    ? duration
    : referenceMode
      ? firstFinal.start - 0.5 / sr
      : takes.at(-1).stop;
let preview = null, manualShot = null;
const widePan = { az: 0, el: 0, zoom: 1, lab: true };
const clock = () =>
  running ? Math.min(endTime(), origin + ctx.currentTime * rate) : position;
// A fresh pickup belongs to the final run too. Its silent lead-in
// overlaps the *indices* of earlier attempts, never their PCM or poses.
const musicStart = () => recital
  ? (referenceMode ? takes.find((x) => x.run === 1) : firstFinal).start
  : 0;
const startTime = () =>
  musicStart() - (!recital || DATA.pickup?.rack_seed != null ? pickupTime : 0);
const icon = (d) =>
  '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>';
function icons() {
  $("play").innerHTML = icon(
    running ? "M6 4h4v16H6zM14 4h4v16h-4z" : "M6 3l15 9-15 9z",
  );
  $("play").ariaLabel = running ? "暂停" : "播放";
  $("sound").innerHTML = icon(
    "M2 9h4l6-5v16l-6-5H2z" +
      (muted
        ? "M15 8l7 7-1 1-7-7zM21 8l1 1-7 7-1-1z"
        : "M14 8a5 5 0 010 8v-2a3 3 0 000-4zM17 5a8 8 0 010 14v-2a6 6 0 000-10z"),
  );
  $("sound").ariaLabel = muted ? "取消静音" : "静音";
}
function stopTransport() {
  running = false;
  cancelAnimationFrame(raf);
  if (source) {
    source.stop();
    source.disconnect();
    source = null;
  }
}
// Web Audio keeps running independently of requestAnimationFrame. A failed
// draw must stop both clocks without calling seek() on the same bad pose.
function interruptPlayback(message) {
  stopTransport();
  icons();
  viewKey = "";
  $("sceneState").classList.add("fail");
  txt("phase", message);
}
if (stage) {
  surface.addEventListener("webglcontextlost", (event) => {
    event.preventDefault();
    contextLost = true;
    interruptPlayback("画面中断，已暂停，等待恢复");
  });
  surface.addEventListener("webglcontextrestored", () => {
    contextLost = false;
    draw();
  });
}
function seek(t, resume = false, solo = null) {
  stopTransport();
  preview = solo;
  position = Math.max(startTime(), Math.min(t, endTime()));
  running = resume && !contextLost && position < endTime();
  if (running) {
    if (!ctx) {
      ctx = new AudioContext();
      gain = ctx.createGain();
      gain.connect(ctx.destination);
      buffer = ctx.createBuffer(1, (DATA.frames * sr) / fps, sr);
      const channel = buffer.getChannelData(0);
      // Each 8 base64 characters encode exactly 3 PCM16 samples.
      const block = 262144;
      let offset = 0;
      for (let k = 0; k < DATA.pcm.length; k += block) {
        const samples = new Int16Array(
          dataBytes(DATA.pcm.slice(k, k + block)).buffer,
        );
        for (let j = 0; j < samples.length; j++)
          channel[offset++] = samples[j] / 32768;
      }
      if (offset !== channel.length) throw Error("Incomplete recording");
      DATA.pcm = null;
    }
    ctx.resume();
    gain.gain.value = muted ? 0 : 0.67;
    source = ctx.createBufferSource();
    source.buffer = buffer;
    source.playbackRate.value = rate;
    source.connect(gain);
    const now = ctx.currentTime;
    origin = position - now * rate;
    // Schedule the first note after the remaining silent approach.
    const offset = Math.max(musicStart(), position);
    source.start(now + (offset-position) / rate, offset, (preview?.end ?? endTime()) - offset);
  }
  icons();
  tick();
}
function tick() {
  if (running) position = clock();
  // Hold the last sample on a comparison. Never start the next note
  // or display its statistics when auditioning just one attempt.
  if (running && preview && position >= preview.end)
    return seek(preview.end - 0.5 / sr);
  if (running && position >= endTime()) return seek(endTime());
  draw();
  if (running) raf = requestAnimationFrame(tick);
}
function toggle() {
  seek(position >= endTime() ? startTime() : clock(), !running, preview);
}
function go(r, play = running, solo = false) {
  if (!r) return;
  if (recital && r.run !== track()) {
    recital = false;
    referenceMode = false;
  }
  seek(r.start, play, solo ? r : null);
}
function mode(whole) {
  if (whole && !firstFinal) return;
  referenceMode = false;
  recital = whole;
  seek(startTime(), true);
}
function tag(r) {
  if (DATA.phrasing)
    return r.run === 1
      ? "A 分弓"
      : r.run === 2
        ? "B 乐句"
        : "整句 " + r.attempt;
  return r.run ? "连奏 " + r.run : "单练 " + r.attempt;
}
function seen(r) {
  return position + 0.51 / sr >= r.stop;
}
function beat(n) {
  return (n.bar - 1) * 4 + n.beat;
}
function overloaded(r) {
  return r.grip_ok === false || r.review_peak_N > DATA.arm_safety?.peak_limit_N;
}
function decision(r) {
  if (r.unloaded_steps > 0) return "指腹卸力";
  if (r.grip_ok === false) return "握弓失稳";
  return overloaded(r) ? "弓压超限" : r.reason;
}
function state(r) {
  if (!seen(r)) return "";
  return overloaded(r) ? "overload" : r.audio.passed ? "pass" : "fail";
}
const matrix = $("takes"),
  buttons = [],
  byNote = notes.map(() => []);
function cell(label, cn, parent = matrix, kind = "div") {
  const el = document.createElement(kind);
  el.className = cn;
  el.textContent = label;
  parent.append(el);
  return el;
}
function records() {
  matrix.style.gridTemplateColumns =
    "60px " +
    notes
      .map(
        (_, i) =>
          "minmax(" +
          Math.max(
            44,
            takes.filter((r) => !r.run && r.index === i).length * 24,
          ) +
          "px,1fr)",
      )
      .join(" ");
  matrix.style.minWidth = 64 + notes.length * 50 + "px";
  cell("音符", "group");
  for (const n of notes) cell(n.name, "mark" + (!n.beat ? " bar" : ""));
  for (let run = 0; run <= takes.at(-1).run; run++) {
    cell(
      DATA.phrasing
        ? ["练句", "A 分弓", "B 乐句"][run]
        : run
          ? "连奏 " + run
          : "逐音练",
      "group",
    );
    const slots = notes.map(() => cell("", "stack"));
    for (const r of takes.filter((t) => t.run === run)) {
      const slot = slots[r.index];
      r.attempt = slot.children.length + 1;
      byNote[r.index].push(r);
      const b = cell("·", "", slot, "button");
      b.title = tag(r) + " · 第 " + (r.index + 1) + " 音 " + r.n.name;
      b.onclick = () => go(r);
      buttons.push(b);
    }
  }
}
// A passed audition can lose to another. Reveal the decision only once
// the last comparison has finished, even when scrubbing backwards.
function chosen(r) {
  if (!r.selected) return false;
  const last = byNote[r.index].findLast((x) => !x.run);
  return seen(DATA.phrasing ? takes[last.groupEnd] : last);
}
function modulation(r) {
  return DATA.autonomous ? r.bow.depth > 0 : r.n.beats === 2;
}
function recordState(r) {
  for (const x of takes) {
    const b = buttons[x.k];
    b.className = state(x) + (r === x ? " active" : "");
    b.textContent = chosen(x)
      ? "★"
      : seen(x)
        ? overloaded(x)
          ? "!"
          : x.audio.passed ? "✓" : "×"
        : r === x
          ? "▶"
          : "·";
    b.ariaLabel =
      b.title + " " + (chosen(x) ? "入选" : seen(x) ? decision(x) : "待听");
  }
  const rail = matrix.parentElement,
    slot = buttons[r.k].parentElement;
  const box = slot.getBoundingClientRect(),
    bounds = rail.getBoundingClientRect();
  if (box.left < bounds.left + 62 || box.right > bounds.right)
    rail.scrollLeft += box.left - (bounds.left + bounds.width / 2);
  const related = byNote[r.index];
  txt(
    "changeTitle",
    "第 " + (r.index + 1) + " 音 · " + r.n.name + "　点击试听",
  );
  $("alternatives").replaceChildren();
  for (const x of related) {
    const b = cell(
      "",
      state(x) + (x === r ? " on" : ""),
      $("alternatives"),
      "button",
    );
    cell(
      tag(x) + "　" + (chosen(x) ? "★ 入选" : seen(x) ? decision(x) : "待听"),
      "",
      b,
      "b",
    );
    if (DATA.phrasing) {
      const complete = x.run || seen(takes[x.groupEnd]);
      cell(
        fingerLabel(x) + (x.bow.direction === 1 ? "　下弓" : "　上弓"),
        "",
        b,
        "small",
      );
      cell(
        technique(x) + "　" + (seen(x) ? fmt(x.audio.level) + " dBFS" : "待听"),
        "",
        b,
        "small",
      );
      if (!x.run)
        cell(
          complete
            ? "全句 " +
                (x.errors ? "失误 " + x.errors + " 音" : "通过") +
                "　评分 " +
                fmt(x.utility ?? x.audio.score)
            : "等待全句评估",
          "",
          b,
          "small",
        );
    } else if (DATA.autonomous) {
      cell(fingerLabel(x), "", b, "small");
      if (x.bow.squeeze != null)
        cell((DATA.pad_safety ? "基础握力 " : "目标握力 ") +
          fmt(x.bow.squeeze, 2) + " N　食指分配 " +
          fmt(100 * (0.28 + x.bow.balance), 1) + "%", "", b, "small");
      if (x.bow.brace)
        cell("换弦增握 +" + fmt(x.bow.brace, 1) + " N　上限 6 N", "", b, "small");
      if (x.bow.brace && x.bow.brace_rise_ms < 12)
        cell("增握提前至 " + x.bow.brace_rise_ms + " ms 达峰", "", b, "small");
      if (x.bow.roll_scale > 1)
        cell("转腕时间延长 " + fmt(100 * (x.bow.roll_scale - 1), 0) + "% · 推迟落弓", "", b, "small");
      if (x.review_peak_N != null && seen(x)) {
        const over = overloaded(x);
        if (x.unloaded_steps != null) {
          const contact = x.unloaded_steps
            ? "卸力 " + x.unloaded_steps + " 步" +
              (x.first_unload_step ? " · 首次 " + fmt(x.first_unload_step * 1000 / DATA.physics_hz, 2) + " ms" : "")
            : "五指最低 " + fmt(x.min_pad_N, 3) + " N";
          cell(contact + "　最大偏移 " + fmt(x.peak_slip_mm, 3) + " mm",
            x.unloaded_steps ? "overload" : "", b, "small");
        } else if (x.opposition_N != null)
          cell("最低对握 " + fmt(x.opposition_N, 2) + " N　最大偏移 " +
            fmt(x.drift_mm, 2) + " mm", "", b, "small");
        cell(
          "4 kHz 复核峰值 " + fmt(x.review_peak_N, 3) + " N" +
            (over ? "　" + decision(x) + "，未选用" : "　合格"),
          over ? "overload" : "",
          b,
          "small",
        );
      }
      cell(
        (x.bow.direction === 1 ? "下弓" : "上弓") +
          "　起弓 " +
          fmt(1000 * x.bow.onset, 0) +
          " ms　提前收弓 " +
          fmt(1000 * x.bow.cutoff, 0) +
          " ms",
        "",
        b,
        "small",
      );
      if (seen(x))
        cell(
          "起收偏差 " +
            signed(x.audio.attack_ms) +
            " / " +
            signed(x.audio.release_ms) +
            " ms" +
            (x.run ? "" : "　得分 " + fmt(x.utility ?? x.audio.score)),
          "",
          b,
          "small",
        );
    }
    cell(
      seen(x)
        ? fmt(x.audio.pitch, 2) +
            " Hz　" +
            signed(x.audio.cents, 1) +
            " ¢　" +
            x.audio.hits +
            "/" +
            x.audio.frames
        : "— Hz　·　— ¢",
      "",
      b,
      "small",
    );
    cell(
      "按弦 " +
        fmt(fingerDistance(x.bow)) +
        " mm　弓压 " +
        fmt(x.bow.stroke.load, 3) +
        " N",
      "",
      b,
      "small",
    );
    cell(
      "距桥 " + fmt(x.bow.stroke.distance * 1000) + " mm　" + x.rule,
      "",
      b,
      "small",
    );
    if (x.hand)
      cell(
        seen(x)
          ? "实测指力 " +
              fmt(x.hand.normal_force, 2) +
              " N　压缩 " +
              fmt(1000 * x.hand.pad_compression, 2) +
              " mm"
          : "目标指力 " + fmt(x.bow.force, 2) + " N",
        "",
        b,
        "small",
      );
    if (DATA.violin) {
      cell(
        (seen(x) ? "实触 " + (x.hand.wire || "—") + " 弦" : "尝试") +
          "　弓角 " +
          signed((x.bow.angle * 180) / Math.PI, 1) +
          "°　移把 " +
          fmt(x.bow.shift * 1000) +
          " mm",
        "",
        b,
        "small",
      );
      if (modulation(x)) {
        const signal = x.modulation || x.audio;
        cell(
          seen(x)
            ? "实测揉弦 " +
                (signal.fit >= 0.8
                  ? fmt(signal.rate, 2) + " Hz　" + fmt(signal.depth) + " ¢"
                  : "未检出稳定周期")
            : DATA.autonomous
              ? "揉弦起点 " + fmt(x.bow.vibrato_in * 1000, 0) + " ms"
              : "长音 · 听辨揉弦",
          "",
          b,
          "small",
        );
      }
    }
    b.onclick = () => go(x, true, true);
  }
  const a = r.audio,
    done = seen(r),
    s = r.bow.stroke;
  txt("action", done ? decision(r) : r.rule);
  txt(
    "note",
    done
      ? a.passed
        ? "音准、稳定性和节拍均通过"
        : "未通过 · " + r.reason
      : DATA.phrasing
        ? "听音中，等待本音结束"
        : "听音中，收弓后判定",
  );
  txt("verdict", done ? (a.passed ? "通过" : "未通过") : "听音中");
  $("verdict").className = "badge" + (done && a.passed ? " good" : "");
  if (done && a.passed && overloaded(r)) {
    txt("note", "声音通过，弓压峰值 " + fmt(r.review_peak_N, 3) + " N 超限，重试");
    if (r.grip_ok === false) txt("note", "手指对握或弓根相对位移超限，重试");
    if (r.unloaded_steps > 0)
      txt("note", "声音通过，指腹卸力 " + r.unloaded_steps +
        " 步（共 " + fmt(r.unloaded_steps / 4, 2) + " ms），重新握弓");
    txt("verdict", decision(r));
    $("verdict").className = "badge";
  }
  txt("score", tag(r) + " · " + r.n.name + "　" + r.rule);
  txt(
    "message",
    "按弦 " +
      fmt(fingerDistance(r.bow)) +
      " mm　弓压 " +
      fmt(s.load, 3) +
      " N　距桥 " +
      fmt(s.distance * 1000) +
      " mm　" +
      (done
        ? a.passed
          ? overloaded(r) ? decision(r) + "，未选用" : "通过"
          : r.reason + (DATA.phrasing ? "，句末反馈" : "，挥鞭一次")
        : "等待本音结束"),
  );
  for (const [key, v] of Object.entries({
    level: fmt(a.level) + " dBFS",
    sigma: fmt(a.sigma, 2) + " dB",
    err: fmt(a.p95) + " ¢",
    attack: signed(a.attack_ms) + " ms",
    release: signed(a.release_ms) + " ms",
  }))
    txt(key, done ? v : "—");
  const count = takes.filter(
    (x) =>
      x.run === r.run &&
      (DATA.autonomous && !r.run ? chosen(x) : seen(x) && x.audio.passed),
  ).length;
  const hits = takes.filter(
    (x) =>
      (!recital || x.run === track()) &&
      x.event.impact <= position * fps + 1e-6,
  ).length;
  txt(
    "tally",
    (DATA.autonomous && !r.run ? "已选定 " : "本遍通过 ") +
      count +
      " / " +
      notes.length +
      "　累计击打 " +
      hits,
  );
  txt(
    "session",
    position >= endTime()
      ? DATA.passed
        ? "完整通过 · " + notes.length + " 音"
        : r.run
          ? DATA.coverage_error
            ? "复验未覆盖四弦"
            : "连奏复验未通过"
          : "练习预算用尽"
      : tag(r) + "　·　第 " + (r.index + 1) + " / " + notes.length + " 音",
  );
  $("prev").disabled = r.start <= musicStart();
  $("next").disabled =
    r === takes.at(-1) || (recital && takes[r.k + 1]?.run !== track());
  $("lesson").classList.toggle("on", !recital);
  $("recital").classList.toggle("on", recital && !referenceMode);
  $("strike").disabled = !done || r.event.impact == null;
  $("lastMiss").disabled = !mistake(-1);
  $("nextMiss").disabled = !mistake(1);
}
function mistake(d) {
  for (let k = current.k + d; k >= 0 && k < takes.length; k += d)
    if (takes[k].event.impact != null && takes[k].start >= musicStart())
      return takes[k];
}
// Pitch height and finger index are independent. Quarter and half notes occupy
// their actual beat widths. Only completed hearings change colour.
function layout() {
  const w = (sheet.width * 128) / sheet.height;
  const span = Math.min(
    score.bars.length,
    DATA.violin && w < 595 ? 1 : w < 920 ? 2 : 4,
  );
  const first = Math.min(
    Math.floor((current.n.bar - 1) / span) * span,
    score.bars.length - span,
  );
  const margin = score.key === "A" || DATA.violin ? 128 : 92;
  const unit = (w - margin - 21) / (4 * span);
  return {
    w,
    first,
    unit,
    span,
    margin,
    heads: notes
      .map((n, j) => ({
        j,
        n,
        x: margin + (beat(n) - 4 * first + 0.42) * unit,
      }))
      .filter((o) => o.n.bar > first && o.n.bar <= first + span),
  };
}
function staff(r) {
  if (sheet.hidden) return;
  const dpr = Math.max(2, Math.min(3, devicePixelRatio));
  const width = Math.round(sheet.clientWidth * dpr),
    height = Math.round(sheet.clientHeight * dpr);
  if (!height || !width) return;
  if (sheet.width !== width || sheet.height !== height) {
    sheet.width = width;
    sheet.height = height;
  }
  const c = sheet.getContext("2d"),
    z = height / 128,
    { w, first, span, unit, heads, margin } = layout();
  c.setTransform(z, 0, 0, z, 0, 0);
  c.fillStyle = "#0e141d";
  c.fillRect(0, 0, w, 128);
  c.translate(0, -6);
  function line(x, y, a, b, color, weight = 1.2) {
    c.beginPath();
    c.moveTo(x, y);
    c.lineTo(a, b);
    c.strokeStyle = color;
    c.lineWidth = weight;
    c.stroke();
  }
  for (let j = 0; j < 5; j++)
    line(10, 45 + j * 10.4, w - 16, 45 + j * 10.4, "#53687d");
  clef(c, 6, "#e0f0fa", DATA.violin ? 2 : score.key === "A");
  c.textAlign = "center";
  for (let i = 0; i <= span; i++) {
    const x = margin + 4 * unit * i;
    line(x, 45, x, 87, "#8aa0b4", i === span ? 3 : 1.3);
    if (i < span) {
      c.fillStyle = "#859cb1";
      c.font = "14px Arial";
      c.fillText(String(first + i + 1).padStart(2, "0"), x + 6, 28);
    }
  }
  for (const { j, x, n } of heads) {
    const steps =
      "CDEFGAB".indexOf(n.name[0]) + 7 * (Number(n.name.at(-1)) - 4);
    const y = 97 - 5.2 * steps;
    if (!DATA.violin && score.key !== "A" && n.name.includes("#")) {
      c.font = "22px serif";
      c.fillStyle = "#cdd7df";
      c.fillText("♯", x - 13, y + 7);
    }
    const here = DATA.phrasing && byNote[j].find((t) => t.group === r.group);
    if (here?.bow.join) {
      const prev = heads.find((q) => q.j === j - 1);
      const from = prev?.x ?? x - 15;
      const h = Math.max(16, y - 18);
      c.strokeStyle = "#59c8e6";
      c.lineWidth = 2;
      c.beginPath();
      c.moveTo(from + 3, h);
      c.quadraticCurveTo((x + from) / 2, h - 15, x - 3, h);
      c.stroke();
    }
    const last = here
      ? seen(here)
        ? here
        : null
      : (!r.run && byNote[j].find(chosen)) ||
        byNote[j].findLast((t) => t.run === r.run && seen(t));
    let color = last ? (last.audio.passed ? "#6de4cb" : "#ff977e") : "#9caebe";
    if (j === r.index) {
      if (!seen(r)) color = "#ffbf82";
      c.fillStyle = color + "23";
      c.fillRect(x - 13, 18, 26, DATA.violin ? 94 : 79);
      line(
        x - 11,
        DATA.violin ? 112 : 97,
        x - 11 + 22 * clamp((position - r.start) / n.duration),
        DATA.violin ? 112 : 97,
        color,
        2.6,
      );
    }
    for (let k = 0; k >= steps; k -= 2)
      line(x - 10, 97 - 5.2 * k, x + 10, 97 - 5.2 * k, color);
    for (let k = 12; k <= steps; k += 2)
      line(x - 10, 97 - 5.2 * k, x + 10, 97 - 5.2 * k, color);
    const up = steps < 6;
    const stem = x + (up ? 6 : -6);
    line(stem, y, stem, y + (up ? -33 : 33), color, 2);
    c.beginPath();
    c.ellipse(x, y, 6.7, 4.2, -0.46, 0, Math.PI * 2);
    c.strokeStyle = c.fillStyle = color;
    c.lineWidth = 2;
    if (n.beats === 2) c.stroke();
    else c.fill();
    if (n.beats === 1.5) {
      c.beginPath();
      c.arc(x + 12, y - (steps % 2 ? 0 : 5), 2, 0, Math.PI * 2);
      c.fill();
    } else if (n.beats === 0.5) {
      const end = y + (up ? -33 : 33),
        dir = up ? 1 : -1;
      c.beginPath();
      c.moveTo(stem, end);
      c.bezierCurveTo(
        stem + 2,
        end + 9 * dir,
        stem + 14,
        end + 10 * dir,
        stem + 7,
        end + 21 * dir,
      );
      c.bezierCurveTo(
        stem + 10,
        end + 11 * dir,
        stem,
        end + 13 * dir,
        stem,
        end + 6 * dir,
      );
      c.fill();
    }
    c.font = DATA.violin ? "bold 13px Arial" : "bold 15px Arial";
    c.fillText(n.name.replace("#", "♯"), x, DATA.violin ? 128 : 117);
  }
  sheet.setAttribute("aria-valuenow", r.index + 1);
  sheet.setAttribute(
    "aria-valuetext",
    r.n.name + "，第 " + r.n.bar + " 小节，第 " + (r.n.beat + 1) + " 拍",
  );
}
// The solver runs forty times per animation sample. Preserve the largest
// measured load within each display pixel, including a single substep.
function drawBowForce(row, time) {
  const chart = $("pressure");
  const rate = row.bowForce ? DATA.physics_hz : 100;
  if (!row.pressure) {
    row.pressure = row.bowForce
      ? new Float32Array(dataBytes(row.bowForce).buffer)
      : row.motion.map((p) => p[1]);
    if (row.pressure.length !== Math.round(rate * row.n.duration))
      throw Error("Incomplete bow pressure trace");
  }
  const samples = row.pressure;
  const last = Math.min(samples.length - 1, Math.floor(time * rate + 1e-7));
  const width = Math.max(1, chart.clientWidth);
  const height = Math.max(1, chart.clientHeight);
  const dpr = Math.min(2, devicePixelRatio);
  const w = Math.round(width * dpr), h = Math.round(height * dpr);
  if (chart.width !== w || chart.height !== h) {
    chart.width = w;
    chart.height = h;
  }
  const ctx = chart.getContext("2d");
  ctx.clearRect(0, 0, w, h);
  const left = 3 * dpr, bottom = h - left;
  const step = (w - 2 * left) / samples.length;
  let peak = 0;
  for (let j = 1; j <= last; j++)
    if (samples[j] > samples[peak]) peak = j;
  const max = samples[peak];
  const ceiling = Math.max(0.5, Math.ceil(max * 2) / 2);
  const scale = (h - 2 * left) / ceiling;
  const y = (force) => bottom - force * scale;
  ctx.fillStyle = "#243542";
  for (let j = 0; j <= 4; j++) {
    ctx.fillRect(left + j * (w - 2 * left) / 4, left, 1, bottom - left);
    ctx.fillRect(left, y(j * ceiling / 4), w - 2 * left, 1);
  }
  ctx.strokeStyle = "#6de4cb";
  ctx.lineWidth = 1.3 * dpr;
  ctx.beginPath();
  ctx.moveTo(left, bottom);
  for (let j = 0; j <= last;) {
    const x = Math.floor(j * step);
    let value = samples[j++];
    while (j <= last && Math.floor(j * step) === x)
      value = Math.max(value, samples[j++]);
    ctx.lineTo(left + x, y(value));
  }
  ctx.stroke();
  const cursor = left + time * rate * step;
  ctx.lineTo(cursor, bottom);
  ctx.fillStyle = "#6de4cb26";
  ctx.fill();
  ctx.fillStyle = "#e3f9ff";
  ctx.fillRect(cursor, 0, dpr, h);
  if (max > 0) {
    ctx.beginPath();
    ctx.arc(left + peak * step, y(max), 2.8 * dpr, 0, 2 * Math.PI);
    ctx.fillStyle = "#ffb876";
    ctx.fill();
  }
  const peakTime = peak / rate;
  txt("forceRate", row.bowForce ? "4 kHz · 物理子步" : "100 Hz · 练习采样");
  txt("forceNow", fmt(samples[last], 3) + " N");
  txt("forcePeak", max ? fmt(max, 3) + " N" : "—");
  txt("peakAt", max ? fmt(1000 * peakTime, 2) + " ms" : "—");
  chart.setAttribute("aria-valuemax", row.n.duration);
  chart.setAttribute("aria-valuenow", time.toFixed(5));
  chart.setAttribute("aria-valuetext", fmt(time * 1000, 2) + " 毫秒，" +
    fmt(samples[last], 3) + " 牛顿");
  $("peakSeek").disabled = !max;
  $("peakSeek").onclick = () => seek(row.start + peakTime);
  return samples[last];
}
function draw() {
  if (contextLost) return;
  try {
    drawFrame();
  } catch (error) {
    interruptPlayback("画面异常，已暂停。请重试或切换音符");
    console.error("MonoBow frame failed at", position, error);
  }
}
// During acquisition, show the sensed grip point and measured wrist instead
// of the spectrum of a note that has not started yet.
function setupSearch(p) {
  const ear = document.querySelector(".front .ear");
  const panel = document.createElement("article");
  panel.id = "acquisition";
  panel.className = "ear";
  panel.hidden = true;
  panel.innerHTML = `
    <div class="between"><h2><i></i>寻弓与抓取</h2><span id="scanCount"></span></div>
    <div class="summary"><div><strong id="approachGap"></strong> <em>mm</em>
      <div class="sub">手腕距握持点</div></div><span class="badge" id="seekPhase"></span></div>
    <div class="plot"><canvas id="wristPath"></canvas></div>
    <div class="between sub"><span>实测腕部轨迹 · 侧视</span><span id="standForce"></span></div>
    <div class="between"><h2>取弓训练</h2><span id="choice"></span></div>
    <div id="searchTrials"></div><div id="trialDetail"></div>`;
  ear.after(panel);
  const trials = p.training || [], choices = $("searchTrials");
  function review(i) {
    const a = trials[i], s = a.skill, err = a.trials.find(t => !t.success)?.error || "";
    const reason = err.includes("Collision") ? "发生碰撞" :
      err.includes("Lost the bow") ? "握持失压" : err ? "未能取弓" :
      "全部通过 · 最大滑移 " + fmt(Math.max(...a.trials.map(t => t.drift_mm)), 3) + " mm";
    txt("trialDetail", "第 " + (i+1) + " 轮 · " + reason + "\n提弓补偿 " +
      fmt(s.clearance*1000) + " mm　握力 " + fmt(s.squeeze,2) + " N");
    Array.from(choices.children).forEach((b,j) => b.setAttribute("aria-pressed", j === i));
  }
  trials.forEach((a,i) => {
    const b = document.createElement("button");
    b.textContent = (i === p.selected ? "★" : "") + (i+1);
    b.className = a.cost == null ? "rejected" : "accepted";
    b.onclick = () => { if (running) seek(position); review(i); };
    choices.append(b);
  });
  if (trials.length) {
    txt("choice", trials.length + " 轮 · 采用第 " + (p.selected+1) + " 轮");
    review(p.selected);
  }
  const idx = DATA.hand_geometry.arms.start + 17;
  const grip = DATA.hand_geometry.grip.start + 15;
  const project = a => [a[1], a[2]];
  const path = p.poses.map(h => project(h.slice(idx,idx+3)));
  const c = $("wristPath"), ctx = c.getContext("2d");
  const target = project(p.search.center);
  target[0] += DATA.hand_geometry.arms.frog[1] * Math.cos(p.search.yaw || 0);
  target[1] += DATA.hand_geometry.arms.frog[2] - 0.021;
  return function visible(picking, approach) {
    panel.hidden = !picking;
    ear.hidden = !!picking;
    if (!picking) return;
    const elapsed = Math.max(0, approach + pickupTime), k = elapsed*p.hz, e = p.events;
    const phase = k < e.reach ? "深度扫描" : k < e.grasp ? "对准弓根" :
      k < e.carry ? "五指合拢" : k < e.free ? "确认离架" : k < e.ready ? "提弓就位" : "准备起奏";
    txt("seekPhase", phase);
    txt("action", phase);
    txt("scanCount", k < e.reach ? "扫描中" : p.search.views + " 个视野 · " + p.search.rays.toLocaleString("zh-CN") + " 条射线");
    if (p.posture && k >= e.reach) {
      const num = p.options.filter(o => o.cost != null).length;
      txt("scanCount", "朝向 " + fmt(p.search.yaw * 180/Math.PI, 1) + "° · 可行姿态 " + num + "/" + p.options.length);
    }
    const h = leftSample(current,approach);
    const j = Math.min(path.length-1,Math.floor(elapsed*100));
    txt("approachGap", k < e.reach ? "—" : fmt(1000*Math.hypot(...h.slice(grip,grip+3)),2));
    const adjustment = !p.posture && p.lift_m && k >= e.carry
      ? "避障增高 " + fmt((p.lift_m-p.skill.clearance)*1000) + " mm · " : "";
    txt("standForce", adjustment + "弓架受力 " + fmt(p.rest_N[j],3) + " N");
    const w = 2*c.clientWidth, height = 2*c.clientHeight;
    if (c.width !== w || c.height !== height) { c.width = w; c.height = height; }
    ctx.clearRect(0,0,w,height);
    const scale = Math.min((w-72)/.45,(height-76)/.30);
    const xy = ([y,z]) => [w/2+(.51-y)*scale,height/2+(.15-z)*scale];
    ctx.strokeStyle = "#223848"; ctx.lineWidth = 1;
    for (let n=-5;n<=5;n++) {
      const off = n*scale*.05;
      ctx.beginPath(); ctx.moveTo(0,height/2+off); ctx.lineTo(w,height/2+off);
      ctx.moveTo(w/2+off,0); ctx.lineTo(w/2+off,height); ctx.stroke();
    }
    ctx.strokeStyle = "#68dfc7"; ctx.lineWidth = 4;
    ctx.beginPath();
    for(let n=0;n<=j;n++) ctx.lineTo(...xy(path[n]));
    const wrist = xy(project(h.slice(idx,idx+3)));
    ctx.lineTo(...wrist); ctx.stroke();
    if (k >= e.reach) {
      const [x,y] = xy(target);
      if (p.posture) {
        const degrees = p.posture.swivel * p.search.yaw * 180/Math.PI;
        ctx.fillStyle="#b2c8d2"; ctx.font="23px sans-serif";
        ctx.fillText("肘部旋转 " + fmt(degrees,1) + "°　侧移 " + fmt(p.posture.side*1000, 0) + " mm",22,38);
        ctx.fillText("起弓高度 " + fmt(p.posture.lift*1000,1) + " mm　握力 " + fmt(p.skill.squeeze,2) + " N",22,75);
        if (p.rack_seed != null) ctx.fillText("随机场景 " + p.rack_seed,22,112);
        if (p.failed_trials?.length) ctx.fillText("离架回碰 · 已重试 " + p.failed_trials.length + " 次",22,p.rack_seed != null ? 149 : 112);
      }
      ctx.setLineDash([6,6]); ctx.strokeStyle = "#88c5be88"; ctx.lineWidth=2;
      if (k < e.grasp) {
        ctx.beginPath(); ctx.moveTo(...wrist); ctx.lineTo(x,y); ctx.stroke();
      }
      ctx.setLineDash([]); ctx.strokeStyle="#ffbb76"; ctx.lineWidth=3;
      ctx.beginPath(); ctx.arc(x,y,13,0,Math.PI*2); ctx.stroke();
      ctx.fillStyle="#ffbb76"; ctx.font="22px sans-serif"; ctx.fillText("弓根初始位置",x+21,y+8);
    }
    ctx.fillStyle="#68dfc7"; ctx.beginPath(); ctx.arc(...wrist,8,0,Math.PI*2); ctx.fill();
  };
}

function drawFrame() {
  const approach = position - musicStart();
  const { r, time, cents } = cue(Math.max(musicStart(), position)),
    at = position * fps;
  const phase = acting(r.event, at).phase,
    a = r.audio;
  // A finger camera moves with the hand and hides the whole recoil.
  // Cut only after the verdict. A manual camera choice always takes priority.
  const responding = r.event.impact != null && at + 1e-6 >= r.event.verdict && at + 1e-6 < r.event.ready;
  if (current !== r || !responding) manualShot = null;
  const wide = responding && manualShot !== r &&
    (preview?.reaction || camera === 3 || camera === 4 || camera === 6 || camera === 7);
  const shot = wide ? 1 : camera;
  const picking = approach < 0 && DATA.pickup;
  if (current !== r || (viewKey.startsWith("pickup/") && !picking)) {
    current = r;
    paintSpectrum(r, r.n.duration, r.target);
    txt("half", fmt(r.n.duration / 2, 2));
    txt("stop", r.n.duration + " s");
    txt(
      "target",
      "目标 " +
        r.n.name +
        " / " +
        fmt(r.target, 2) +
        " Hz　·　" +
        r.n.beats +
        " 拍",
    );
    txt("finger", (DATA.violin ? "左手 " : "") + fingerLabel(r));
    txt(
      "sceneTag",
      "第 " +
        r.n.bar +
        " 小节 · " +
        r.n.name +
        " · " +
        (r.bow.direction === 1 ? "下弓" : "上弓"),
    );
    $("spectrum").setAttribute("aria-valuemax", r.n.duration);
  }
  const key = [
    picking ? "pickup" : r.k,
    shot,
    seen(r),
    recital,
    at + 1e-6 >= r.event.impact,
    position >= endTime(),
  ].join("/");
  if (key !== viewKey) {
    viewKey = key;
    Array.from($("views").children).forEach((b, i) =>
      b.classList.toggle("on", cameraIds[i] === shot),
    );
    recordState(r);
    if (DATA.phrasing) arcPanel(r);
  }
  txt(
    "phase",
    {
      playing: "运弓",
      freeze: "收弓",
      look: "回望",
      wind: "扬鞭",
      impact: "触肩",
      recoil: "受击",
      reset: "复位",
      ready: "待命",
      waiting: "等待",
      passed: "通过",
    }[phase],
  );
  $("sceneState").classList.toggle("fail", seen(r) && !a.passed);
  const m = r.motion[Math.min(r.motion.length - 1, Math.floor(time * 100))];
  if (r.left) {
    const h = leftSample(r, picking ? approach : time);
    if (DATA.hand_geometry?.arms) {
      const start = DATA.hand_geometry.arms.start;
      for (const [name, index] of [
        ["bowLift", 1],
        ["bowFlex", 3],
        ["bowRoll", 6],
        ["neckLift", 8],
        ["neckFlex", 10],
        ["neckBend", 11],
      ])
        txt(name, fmt((h[start + index] * 180) / Math.PI) + "°");
    }
    if (DATA.hand_geometry?.grip) {
      const off = DATA.hand_geometry.grip.start + 10;
      for (let j = 0; j < 5; j++) txt("grip"+j, fmt(h[off+j], 2) + " N");
      const preloading = r.bow.brace && time < 0.160;
      txt("gripState", preloading
        ? "换弦增握中"
        : (DATA.pad_safety ? "基础 " : "目标 ") + fmt(r.bow.squeeze, 2) + " N");
      if (DATA.free_safety) {
        const delta = h.slice(off + 5, off + 8);
        txt("gripSlip", fmt(Math.hypot(...delta) * 1000, 3) + " mm");
      }
      txt("waistRoll", fmt(waistAngle(r,at,1)*180/Math.PI) + "°");
    }
    if (DATA.dexterous) txt("support", fmt(h[33], 2) + " N");
    if (DATA.violin) {
      if (shot === 4 && !seen(r)) {
        const held = ["食指", "中指", "无名指", "小指"].filter((_, j) =>
          padSeated(h, j),
        );
        txt("action", held.length ? held.join(" ＋ ") + "按弦" : "四指离弦");
      }
      const active = [];
      document.querySelectorAll(".wireBank span").forEach((el, i) => {
        const on = h[26 + i] > 0.001;
        el.classList.toggle("loaded", on);
        el.title = fmt(h[26 + i], 3) + " N";
        if (on) active.push(wires[i]);
      });
      txt(
        "liveWire",
        active.length ? "实触 " + active.join("+") + " 弦" : "弓毛离弦",
      );
      txt("angle", signed((h[24] * 180) / Math.PI, 1) + "°");
      txt("shift", fmt(Math.max(0, h[25]) * 1000) + " mm");
      // Successful long notes run straight into the next bow. Keep the
      // last measured cycle visible until the following long note.
      const held = modulation(r)
        ? r
        : takes.findLast((x) => x.run === r.run && modulation(x) && seen(x));
      const signal = held?.modulation || held?.audio;
      const complete = held && seen(held) && signal.fit >= 0.8;
      const pending = !held ? "—" : seen(held) ? "未检出" : "听辨中";
      txt(
        "vibHint",
        held && held !== r ? "第 " + (held.index + 1) + " 音揉弦" : "揉弦频率",
      );
      txt("cycle", complete ? fmt(signal.rate, 2) + " Hz" : pending);
      txt("depth", complete ? fmt(signal.depth) + " ¢" : pending);
    }
    txt(
      "touch",
      h[4] > 0.01
        ? "压实"
        : h[1] > 0.01
          ? "轻触"
          : r.finger < 0
            ? "空弦"
            : "离弦",
    );
    txt("where", h[1] > 0.01 ? fmt(h[0] * 1000) + " mm" : "—");
    txt("force", fmt(h[1], 2) + " N");
    txt("squash", fmt(Math.max(0, h[2]) * 1000, 3) + " mm");
    txt("bend", fmt(Math.max(0, h[3]) * 1000, 3) + " mm");
    txt("board", fmt(h[4], 2) + " N");
  }
  const force = $("pressurePanel").hidden ? m[1] : drawBowForce(r, time);
  txt("load", fmt(force, 3));
  txt("speed", fmt(m[2] * 1000));
  txt("dist", fmt(m[3] * 1000));
  if (stage) {
    const d = Math.min(
      devicePixelRatio,
      1.75,
      1600 / Math.max(1, surface.clientWidth),
    );
    const w = Math.max(1, Math.round(surface.clientWidth * d)),
      h = Math.max(1, Math.round(surface.clientHeight * d));
    if (surface.width !== w || surface.height !== h) {
      stage.R.setSize(w, h, false);
      stage.camera.aspect = w / h;
      stage.camera.fov =
        (2 *
          Math.atan(
            Math.tan((16.77 * Math.PI) / 360) * Math.max(1.04, (1.87 * h) / w),
          ) *
          180) /
        Math.PI;
      stage.camera.updateProjectionMatrix();
    }
    stage.pose(picking ? approach : position, shot, wide ? widePan : pan);
    stage.draw();
  }
  staff(r);
  const j = completedWindow(r.ear, time),
    win = r.ear[j];
  const frames = r.ear
    .slice(0, j + 1)
    .filter((f) =>
      r.n.duration === 0.5
        ? f[0] >= 0.22 && f[0] <= 0.38
        : f[0] >= 0.3 && f[0] <= r.n.duration - 0.2,
    );
  txt("hit", frames.filter((v) => v[5]).length + " / " + frames.length);
  // The last release window may contain only the decay of the string.
  // Once the note is complete, match the pitch above with its sustain report.
  txt(
    "readout",
    seen(r)
      ? a.cents == null
        ? "未检出基频"
        : "持续段 " + signed(a.cents, 1) + " ¢　" + fmt(a.level) + " dBFS"
      : win
        ? cents == null
          ? "未检出基频"
          : signed(cents) + " ¢　" + fmt(win[2]) + " dBFS"
        : "等待起音",
  );
  txt("pitch", fmt(seen(r) ? a.pitch : win?.[1] || null, 2));
  $("cursor").style.left = (100 * time) / r.n.duration + "%";
  $("spectrum").setAttribute("aria-valuenow", time.toFixed(3));
  if (picking) {
    const elapsed = Math.max(0, approach + pickupTime);
    const step = elapsed * picking.hz;
    const load = picking.rest_N[Math.min(picking.rest_N.length-1, Math.round(elapsed*100))];
    const onStand = step <= picking.last_support_step;
    const closing = step < picking.contact_step;
    txt("sceneTag", "演奏准备 · 右手取弓");
    txt("action", closing ? "靠近弓根" : onStand ? "五指合拢" : "提弓就位");
    txt("phase", onStand ? "弓架承托" : "持弓");
    txt("session", "取弓 · " + fmt(elapsed,2) + " / " + fmt(pickupTime,2) + " s");
    txt("gripState", closing ? "接近中" : "五指握弓");
    txt("note", "弓架接触力合计 " + fmt(load,3) + " N");
    txt("readout", "等待起弓");
    txt("finger", "左手 · 拇指支撑");
    txt("verdict", "准备中");
    txt("target", "首音 " + r.n.name + " / " + fmt(r.target,2) + " Hz");
    for (const id of ["speed","dist","pitch"]) txt(id, "—");
  }
  showSearch?.(picking, approach);
  $("seek").max = endTime() - startTime();
  $("seek").value = position - startTime();
  txt(
    "clock",
    fmt(position - startTime(), 2) +
      " / " +
      fmt(endTime() - startTime(), 2) +
      " s",
  );
}
$("play").onclick = toggle;
$("prev").onclick = () => go(takes[current.k - 1]);
$("next").onclick = () => go(takes[current.k + 1]);
$("recital").onclick = () => mode(true);
$("recital").disabled = !firstFinal;
$("lesson").onclick = () => mode(false);
$("lastMiss").onclick = () => go(mistake(-1));
$("nextMiss").onclick = () => go(mistake(1));
$("strike").onclick = (event) => {
  if (current.event.impact == null || !seen(current)) return;
  manualShot = null;
  if (event.shiftKey) return seek(current.event.impact / fps);
  seek(current.event.verdict / fps, true, { reaction: true, end: current.end });
};
$("info").onclick = () => $("help").showModal();
$("close").onclick = () => $("help").close();
$("sound").onclick = () => {
  muted = !muted;
  if (gain) gain.gain.value = muted ? 0 : 0.67;
  icons();
};
$("rate").onchange = () => {
  const at = clock();
  rate = +$("rate").value;
  seek(at, running, preview);
};
let resume = false;
$("seek").oninput = (e) => {
  resume = resume || running;
  seek(startTime() + Number(e.target.value));
};
$("seek").onchange = (e) => {
  seek(startTime() + Number(e.target.value), resume);
  resume = false;
};
bindScrub(
  $("spectrum"),
  () => ({
    key: current,
    start: current.start,
    stop: current.stop,
    position,
    playing: running,
  }),
  (t, play) => seek(Math.min(current.stop - 1 / sr, t), play),
);
$("notation").onclick = () => {
  sheet.hidden = !sheet.hidden;
  $("notation").classList.toggle("on", !sheet.hidden);
  $("notation").setAttribute("aria-pressed", !sheet.hidden);
  draw();
};
const lab = document.querySelector(".lab");
$("full").onclick = async () => {
  if (document.fullscreenElement) return document.exitFullscreen();
  try {
    await lab.requestFullscreen();
  } catch {
    lab.classList.toggle("expanded");
  }
};
function match(j) {
  const group = byNote[j] || [];
  if (DATA.phrasing) {
    const exact = group.find((x) => x.group === current.group);
    if (exact) return exact;
  }
  return group.find((r) => r.run === current.run) || group[0];
}
sheet.setAttribute("aria-valuemax", notes.length);
sheet.onpointerdown = (e) => {
  if (e.button !== 0 || !e.isPrimary) return;
  e.preventDefault();
  sheet.focus({ preventScroll: true });
  sheet.setPointerCapture(e.pointerId);
  resume = running;
  pick(e, false);
};
function pick(e, play) {
  const b = sheet.getBoundingClientRect(),
    { w, heads } = layout();
  const x = ((e.clientX - b.left) * w) / b.width;
  const nearest = heads.reduce((a, h) =>
    Math.abs(x - h.x) < Math.abs(x - a.x) ? h : a,
  );
  const r = match(nearest.j);
  if (r) go(r, play);
}
sheet.onpointermove = (e) => {
  if (sheet.hasPointerCapture(e.pointerId)) pick(e, false);
};
sheet.onpointerup = sheet.onpointercancel = (e) => {
  if (!sheet.hasPointerCapture(e.pointerId)) return;
  if (resume) seek(position, true);
  resume = false;
};
sheet.onkeydown = (e) => {
  const i = {
    Home: 0,
    End: notes.length - 1,
    ArrowRight: current.index + 1,
    ArrowLeft: current.index - 1,
  }[e.key];
  if (i == null) return;
  e.stopPropagation();
  e.preventDefault();
  go(match(i));
};
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape") lab.classList.remove("expanded");
  if ($("help").open || ["SELECT", "INPUT"].includes(e.target.tagName)) return;
  if (e.code === "Space") {
    e.preventDefault();
    toggle();
  }
  if (e.key === "ArrowLeft" && !$("prev").disabled) $("prev").click();
  if (e.key === "ArrowRight") $("next").click();
});
const cameraIds = [1, 2, 3, 4, 0];
if (DATA.dexterous && stage) {
  cameraIds.splice(4, 0, 6);
  const button = document.createElement("button");
  button.textContent = "拇指";
  $("views").insertBefore(button, $("views").lastElementChild);
}
if (DATA.hand_geometry?.grip && stage) {
  cameraIds.splice(-1, 0, 7);
  const button = document.createElement("button");
  button.textContent = "握弓";
  $("views").insertBefore(button, $("views").lastElementChild);
}
function view(j) {
  manualShot = current;
  camera = cameraIds[j];
  Object.assign(pan, { az: 0, el: 0, zoom: 1 });
  draw();
}
Array.from($("views").children).forEach((b, j) => (b.onclick = () => view(j)));
let drag;
surface.onpointerdown = (e) => {
  surface.setPointerCapture(e.pointerId);
  drag = { ...pan, x: e.clientX, y: e.clientY };
};
surface.onpointermove = (e) => {
  if (!drag) return;
  pan.az = drag.az - (e.clientX - drag.x) * 0.005;
  pan.el = Math.max(
    -0.22,
    Math.min(0.87, drag.el + (e.clientY - drag.y) * 0.005),
  );
  if (!running) draw();
};
surface.onpointerup = surface.onpointercancel = () => (drag = null);
surface.ondblclick = () => view(cameraIds.indexOf(camera));
surface.onwheel = (e) => {
  e.preventDefault();
  pan.zoom = Math.max(
    0.5,
    Math.min(2.1, pan.zoom * Math.exp(e.deltaY * 0.001)),
  );
  if (!running) draw();
};
if (DATA.physical) {
  $("handPanel").hidden = false;
  txt(
    "model",
    "MuJoCo 每秒求解 4,000 次。四指分别有移位、下压、指腹弹性和局部弦位移自由度。实测接触位置和指板反力改变弦的振动。左手面板显示当前仿真读数，对比卡显示持续段中位数。",
  );
  document.querySelector(".engine").textContent = "MuJoCo · 4 kHz";
}
$("source").hidden =
  score.source !==
  "Song Stories for the Kindergarten (1896), Twinkle, Twinkle, Little Star";
txt("title", "《" + score.title + "》");
txt(
  "tempo",
  (DATA.violin
    ? "D 大调　四弦　"
    : (score.key === "A" ? "A 大调　" : "") + "A 弦　") +
    "4/4　♩ = " +
    score.bpm +
    "　·　" +
    notes.length +
    " 音",
);
if (DATA.violin) {
  $("odeSource").hidden = !score.source?.includes("1864, B.9");
  $("violinPanel").hidden = $("brief").hidden = false;
  document.title = "MonoBow · 四弦演奏《" + score.title + "》";
  txt("stageLabel", "03　四弦演奏");
  txt(
    "policy",
    "先逐音练习，每次失败后挥鞭一次，从这一音开始前的物理状态重试。听到邻弦就调整弓角，偏高或偏低就移动指尖或整只手。所有音通过后冻结动作，从头连续演奏，最后重新读取录音逐音验收。",
  );
  txt(
    "model",
    "MuJoCo 以 4 kHz 解算弓毛与四弦的接触、左手移把和指腹受力。四路弦波汇入同一琴体发声。弦名高亮显示实际受弓的弦，左手弦名表示目标弦。长音结束后显示由录音测得的揉弦。",
  );
}
if (DATA.autonomous && !DATA.phrasing) {
  txt("stageLabel", "03　自主选奏");
  txt(
    "policy",
    "只读音高和时值。先试弓 " +
      DATA.probes.length +
      " 次，测得空弦 " +
      DATA.stations.map((x) => fmt(x.hz, 1)).join("、") +
      " Hz。每音从同一个状态试听不同动作，通过后仍可比较，组内结束后标 ★ 的动作入选。得分综合音色、节奏、音准、周期性和动作代价。冻结整谱动作后连续演奏，两拍长音的揉弦要求只在连奏复验时使用。",
  );
  txt(
    "model",
    "MuJoCo 以 4 kHz 解算四弦接触。每次失败挥鞭一次。对比卡片显示弓的动作时刻和实测声音相对目标的时间差。短音可能不足以测出揉弦周期。",
  );
}
function technique(x) {
  const t = x.bow;
  if (t.join)
    return t.transfer
      ? (t.transfer > 0 ? "提前换指 " : "延后换指 ") +
          fmt(Math.abs(t.transfer) * 1000, 0) +
          " ms"
      : "同弓换音";
  if (t.lead)
    return (
      "提前移把 " +
      fmt(t.lead * 1000, 0) +
      " ms" +
      (x.audio.join_out ? " · 连弓起点" : "")
    );
  return x.audio.join_out ? "连弓起点" : "分弓";
}
function segment(r) {
  const section = Math.floor((r.n.bar - 1) / 2);
  return takes.filter(
    (x) => x.group === r.group && Math.floor((x.n.bar - 1) / 2) === section,
  );
}
function compare(run) {
  const item = byNote[current.index].find((x) => x.run === run);
  if (!item || !firstFinal) return;
  const restart = current.run && position >= endTime() - 1 / sr;
  const delta = Math.min(
    current.n.duration - 1 / sr,
    Math.max(0, position - current.start),
  );
  referenceMode = run === 1;
  recital = true;
  seek(restart ? startTime() : item.start + delta, true);
}
function arcPanel(r) {
  const group = segment(r);
  const chart = $("levels");
  chart.replaceChildren();
  txt(
    "arcLabel",
    "第 " + group[0].n.bar + "–" + group.at(-1).n.bar + " 小节　·　" + tag(r),
  );
  for (const x of group) {
    const h = cell(
      "",
      (x === r ? "hot " : "") + (x.bow.join ? "linked" : ""),
      chart,
      "button",
    );
    h.style.flex = x.n.duration + " 1 0";
    h.onclick = () => go(x);
    h.title = x.n.name + " · " + technique(x);
    const completed = seen(x);
    const bar = cell("", "", h, "i");
    bar.style.height = completed
      ? 9 + 38 * clamp((x.audio.level + 30) / 11) + "px"
      : "3px";
    cell(completed ? fmt(x.audio.level) : "·", "", h, "small");
    cell(x.n.name, "", h, "b");
  }
  txt(
    "arcStatus",
    technique(r) + (r.event.impact && seen(r) ? "　全句未过，挥鞭一次" : ""),
  );
  for (const [id, run] of [
    ["aTrack", 1],
    ["bTrack", 2],
  ])
    $(id).classList.toggle("on", r.run === run);
}
if (DATA.phrasing) {
  document.title = "MonoBow · 乐句学习《" + score.title + "》";
  $("help").querySelector("h2").textContent = "逐音听辨，整句选奏";
  $("arcPanel").hidden = false;
  $("aTrack").onclick = () => compare(1);
  $("bTrack").onclick = () => compare(2);
  $("phrasePlay").onclick = () => {
    const g = segment(current);
    const end = g.at(-1);
    seek(g[0].start, true, { end: end.event.impact ? end.end : end.stop });
  };
  $("aTrack").disabled = $("bTrack").disabled = !firstFinal;
  txt("lesson", "乐句练习");
  txt("stageLabel", "03　乐句学习");
  txt(
    "policy",
    "按两小节为一组，从相同状态比较指法、弓向、换指时刻和力度。★ 在本组最后一次试听完成时揭晓。保留逐音练习中听到的规律揉弦。句内有失误才在句末挥鞭一次，评分先于拟音。A / B 在同一拍切换。",
  );
  txt(
    "model",
    "连弓处改测前后两个音高的过拍时刻，允许偏差各 50 ms。过拍前后各 100 ms 的 10 ms 音窗不低于 −40 dBFS。实测弓速须同向，弓毛必须持续压在同一根弦上。",
  );
}
if (DATA.dexterous) {
  $("support").parentElement.hidden = false;
  $("handPanel").classList.add("dex");
  txt("stageLabel", "03　五指协奏");
  txt(
    "model",
    "五指共 20 个主动关节和 5 个弹性指腹。MuJoCo 以 4 kHz 求解指弦、指板和拇指与琴颈的接触。青色亮环表示指腹与弦下沉均超过 0.05 mm，拇指亮环表示有支撑力。指尖和拇指视角使用实测轨迹。每次听音失败后挥鞭一次。",
  );
  if (DATA.hand_geometry?.arms) {
    $("armPanel").hidden = false;
    if (firstFinal?.bowForce) {
      $("pressurePanel").hidden = false;
      bindScrub(
        $("pressure"),
        () => ({
          key: current, start: current.start, stop: current.stop,
          position, playing: running,
        }),
        (t, play) => seek(Math.min(current.stop - 1 / sr, t), play, preview),
      );
      $("model").append(
        " 弓毛先减速接近弦面，再逐渐加压。练习曲线取自 100 Hz 回放采样，演奏曲线保留 4 kHz 物理子步。橙点标出本音已播放部分的峰值，时间从该音开始计算。候选动作在 4 kHz 复核时超过 " +
          fmt(DATA.arm_safety.peak_limit_N, 1) +
          " N 会被淘汰，只有听音失败才会挥鞭。",
      );
    }
    txt("stageLabel", "03　双臂协奏");
    $("model").append(
      DATA.pickup?.search
        ? " 左掌由肩、肘和腕驱动。取弓时使用标定过的深度扫描器识别水平弓根，按实测位置生成接近动作。五指连续受力 60 毫秒后才允许提弓。取弓训练中点轮次可暂停查看该轮结果。"
        : DATA.shift_safety
        ? " 左掌直接连接腕部，肩、肘和腕共七个关节驱动换把。右手依据已知弓架位置接近，五指受力后提弓。学习过程开头可慢放取弓，弓架接触力显示各接触点法向力之和。"
        : DATA.free_safety
        ? " 双臂各有肩 3 轴、肘 1 轴和腕 3 轴。左手保留移把机构。角度与琴弓位姿按 100 Hz 采样插值。"
        : " 双臂各有肩 3 轴、肘 1 轴和腕 3 轴，与运弓和移把导轨共同受力。角度为实测值，回放按 100 Hz 采样插值。",
    );
  }
} else if (DATA.violin) {
  $("model").append(
    " 「指尖」视角下，青色亮环表示指腹压缩和弦下沉均超过 0.05 mm。指节由指腹轨迹反推，关节本身未做动力学仿真。",
  );
}
if (DATA.hand_geometry?.grip) {
  $("gripPanel").hidden = false;
  const memory = DATA.transfer_size
    ? "从过往演奏带入 " + DATA.transfer_size + " 个独立动作，按音高和时值检索，每个动作都重新试奏。"
    : "从零开始，未使用过往演奏动作。";
  txt("policy", memory + "先用 " + DATA.probes.length +
    " 次耳测标定四弦。逐音比较握力、指间分配、指法、弓速和节奏，两拍长音要求听出稳定揉弦。听音失败才挥鞭。对握力消失、单指受力达到 12 N、弓根相对位移达到 2 mm 或弓压超过 1 N 均淘汰。★ 标记入选动作。整曲复演从初始状态连续执行，最后重新读取录音验收。");
  if (DATA.free_safety) {
    txt("stageLabel", "04　自由运弓");
    $("gripPanel").querySelector("h2").textContent = "无导轨握弓";
    const slip = document.createElement("div");
    slip.textContent = "弓根偏移";
    const value = document.createElement("b");
    value.id = "gripSlip";
    slip.append(value);
    $("gripPanel").insertBefore(slip, $("waistRoll").parentElement);
    $("gripPanel").classList.add("freeBow");
    if (DATA.pad_safety) {
      const a = DATA.pad_safety;
      $("policy").append(" 每秒检查 4,000 次五指受力。任一指腹卸力都要重试，听音合格时不挥鞭。换弦时短暂增握并放缓手腕转动，目标握力不超过 6 N。");
      $("model").append(" 连奏共 " + a.steps.toLocaleString("zh-CN") +
        " 个物理步，单指最低受力 " + fmt(Math.min(...a.min_digit_N), 3) +
        " N，最大偏移 " + fmt(a.max_drift_m * 1000, 3) +
        " mm。五指读数按 100 Hz 回放，单次试奏结果列出 4 kHz 复核值。");
    }
    $("model").append(" 琴弓重 " + fmt(DATA.free_safety.bow_mass_kg * 1000, 0) +
      " g，具有六个自由度，无导轨、焊接或弓上电机。右手从弓根两侧合拢，10 个指关节靠接触与摩擦持弓。弓根偏移为手腕与握持参考点的实测距离。");
  } else {
    txt("stageLabel", "04　握弓与技能迁移");
    $("model").append(" 右手 10 个主动关节通过指腹接触握弓，运弓导轨辅助定位。");
  }
  $("model").append(" 握弓栏显示五指实测法向力。失误后，单独的 MuJoCo 模型求解鞭梢等效质量碰撞与腰部双轴回弹，弦音评分不包含鞭声。");
}
const showSearch = DATA.pickup?.search ? setupSearch(DATA.pickup) : null;
if (DATA.pickup) {
  const pickup = document.createElement("button");
  pickup.id = "pickup";
  pickup.textContent = showSearch ? "自主取弓" : "取弓";
  pickup.title = "从弓架取弓，接着播放学习过程";
  if (DATA.pickup.rack_seed != null) {
    $("recital").title = "从随机弓架取弓，直接连续演奏整曲";
    $("model").append(" 场景种子 " + DATA.pickup.rack_seed +
      "。控制器从深度测量估计弓根位置和朝向。最终演奏从重新取弓开始，连续执行冻结的动作。");
  }
  $("strike").after(pickup);
  pickup.onclick = () => { view(5); mode(false); };
  txt("stageLabel",showSearch ? "04　寻弓与自由运弓" : "04　取弓与自由运弓");
}
records();
seek(startTime());
const resize = new ResizeObserver(() => {
  if (!running) draw();
});
resize.observe($("space"));
resize.observe(sheet);
