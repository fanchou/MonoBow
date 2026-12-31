// Original two-measure open-A drill. Each bar totals four quarter beats.
// Tick marks summarize complete measured takes. The cursor is an edit cue.
function scoreState(t) {
  const { r, m, cents } = cue(t);
  const frame = t * edit.fps + 1e-7,
    e = r.event;
  const fault = e.impact != null && frame >= e.verdict;
  const done = e.confirm != null && frame >= e.confirm;
  const checks = [0, 0, 0];
  // Each mark is a measured condition. Never disclose future results.
  if (r.results && edit.mode === "bows")
    for (let j = 0; j < r.rig; j++) checks[j] = r.results[j] ? 1 : -1;
  if (fault || done) {
    if (edit.mode === "rounds")
      r.results.forEach((pass, j) => (checks[j] = pass ? 1 : -1));
    else checks[r.rig] = fault ? -1 : 1;
  }
  const meter = done
    ? "✓"
    : fault
      ? Math.round(r.audio.stable * 100) + "%"
      : cents == null
        ? "–"
        : (cents > 0 ? "+" : "") + cents + "¢";
  return { i: r.trial - 1, rig: r.rig, m, fault, done, meter, checks };
}
// Drawing and hit testing share the same staff coordinates. The beamed
// pairs are closer together, so a linear canvas percentage misses notes.
function staffLayout(canvas) {
  const scale = canvas.height / 128;
  const width = canvas.width / scale;
  const compact = width < 915;
  const left = compact ? 98 : 153;
  const right = width - (compact ? 126 : 182);
  const x0 = left + 107;
  const xs = [0, 65, 115, 180, 245, 295, 350, 415, 465, 530, 595, 645].map(
    (x) => x0 + ((right - 13 - x0) * x) / 645,
  );
  return { scale, width, left, right, xs, compact };
}
function staffFraction(canvas, ratio) {
  const { width, xs } = staffLayout(canvas);
  const x = width * ratio;
  if (x <= xs[0]) return 0;
  const count = xs.length;
  xs.push(Math.min(width, 2 * xs[count - 1] - xs[count - 2]));
  const next = xs.findIndex((v) => v > x);
  if (next < 0) return 1;
  const f = (x - xs[next - 1]) / (xs[next] - xs[next - 1]);
  // Give each head a small snap zone and interpolate through the gaps.
  return (next - 1 + clamp((f - 0.18) / 0.64)) / count;
}
function paintScore(canvas, state, dark = false) {
  const { i, m, fault, done, meter, checks } = state;
  const { scale, width, left, right, xs, compact } = staffLayout(canvas);
  const paper = dark ? "#0e141d" : "#fcfcfc",
    ink = dark ? "#e2eff6" : "#171b21",
    light = dark ? "#8196ab" : "#a6acb1",
    active = dark ? "#ffb876" : "#d87a00",
    red = dark ? "#ff8e77" : "#ee3028",
    green = dark ? "#6de4cb" : "#008962";
  const c = canvas.getContext("2d");
  c.setTransform(scale, 0, 0, scale, 0, 0);
  c.fillStyle = paper;
  c.fillRect(0, 0, width, 128);
  function line(x, y, a, b, w = 1, color = ink) {
    c.strokeStyle = color;
    c.lineWidth = w;
    c.beginPath();
    c.moveTo(x, y);
    c.lineTo(a, b);
    c.stroke();
  }
  function ellipse(x, y, a, b, rot, color) {
    c.fillStyle = color;
    c.beginPath();
    c.ellipse(x, y, a, b, rot, 0, Math.PI * 2);
    c.fill();
  }
  function text(s, x, y, size, col) {
    c.font =
      "bold " +
      size +
      "px 'SFMono-Regular', Consolas, 'Liberation Mono', monospace";
    c.textAlign = "center";
    c.fillStyle = col;
    c.fillText(s, x, y);
  }
  function mark(x, y, yes, scale = 1) {
    c.save();
    c.translate(x, y);
    c.scale(scale, scale);
    c.lineCap = "round";
    if (yes) {
      line(-5, 0, -1, 4, 1.85, green);
      line(-1, 4, 6, -3, 1.85, green);
    } else {
      line(-4, -4, 4, 4, 1.87, red);
      line(-4, 4, 4, -4, 1.87, red);
    }
    c.restore();
  }
  const center = left / 2;
  const meterX = (width + right) / 2;
  text(String(i + 1).padStart(2, "0"), center, 74, i >= 99 ? 28 : 40, ink);
  text(
    state.label || ["STD", "LOW", "HIGH"][state.rig],
    center,
    103,
    18,
    light,
  );
  for (let j = 0; j < 5; j++)
    line(
      left,
      45 + j * 10.4,
      right,
      45 + j * 10.4,
      1.2,
      dark ? "#506379" : "#a4a6a8",
    );
  const middle = (xs[5] + xs[6]) / 2;
  for (const x of [left, middle, right - 7, right])
    line(x, 44.6, x, 87.1, x === right ? 3.6 : 1.36);
  clef(c, left, ink);
  for (let j = 0; j < 12; j++) {
    let x = xs[j],
      y = 71,
      color = j < m || done ? ink : j === m ? (fault ? red : active) : light;
    if (dark && j === m && !done) {
      c.fillStyle = fault ? "#ff8e7729" : "#ffb87626";
      c.fillRect(x - 11, 29, 24, 64);
    }
    let up = x + 5.86;
    ellipse(x, y, 7.36, 4.45, -0.496, color);
    line(up, y, up, 38, 1.87, color);
    if (j % 3 === 1)
      line(up - 1, 38, xs[j + 1] + 7, 38, 4, j < m || done ? ink : light);
    if (j === m && !done) {
      c.fillStyle = color;
      c.beginPath();
      c.moveTo(x - 5.6, 16.5);
      c.lineTo(x + 5.6, 16.5);
      c.lineTo(x, 23);
      c.fill();
    }
    if (j % 4 === 3) {
      const gate = Math.floor(j / 4);
      if (checks[gate]) mark(x, 108, checks[gate] === 1);
    }
  }
  if (done) mark(meterX, 66, true, 2.84);
  else
    text(
      meter,
      meterX,
      76,
      compact && meter.length > 5 ? 25 : 32,
      fault ? red : ink,
    );
}

function displayStaff(canvas, state, seconds, duration, dark = false) {
  canvas.setAttribute("aria-valuemax", duration.toFixed(3));
  canvas.setAttribute("aria-valuenow", seconds.toFixed(3));
  const label = state.label || ["标准工况", "低弦位", "高弦位"][state.rig];
  const value = state.done
    ? "通过"
    : state.fault
      ? "未通过，稳定窗 " + state.meter
      : state.meter;
  canvas.setAttribute(
    "aria-valuetext",
    "第 " +
      (state.i + 1) +
      " 轮，" +
      label +
      "，第 " +
      (state.m + 1) +
      " / 12 格，" +
      seconds.toFixed(2) +
      " 秒，" +
      value,
  );
  paintScore(canvas, state, dark);
}

// Both views of the bow use the same transport. Lock one take during a
// gesture so that a late pointerup cannot seek a newly selected recording.
function bindScrub(element, read, move, staff = false) {
  let drag = null,
    frame;
  function target(e) {
    const box = element.getBoundingClientRect();
    const x = clamp((e.clientX - box.left) / box.width);
    return (
      drag.start +
      (drag.stop - drag.start) * (staff ? staffFraction(element, x) : x)
    );
  }
  element.onpointerdown = (e) => {
    if (drag || e.button !== 0 || !e.isPrimary) return;
    e.preventDefault();
    e.stopPropagation();
    element.focus({ preventScroll: true });
    element.setPointerCapture(e.pointerId);
    drag = { ...read(), id: e.pointerId };
    move(target(e), false);
  };
  element.onpointermove = (e) => {
    if (drag?.id !== e.pointerId) return;
    const time = target(e);
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      if (drag && drag.key === read().key) move(time, false);
    });
  };
  function finish(e) {
    if (drag?.id !== e.pointerId) return;
    cancelAnimationFrame(frame);
    const now = read();
    const time = e.type === "pointerup" ? target(e) : now.position;
    const { key, playing } = drag;
    drag = null;
    if (now.key === key && !now.playing) move(time, playing);
  }
  element.onpointerup =
    element.onpointercancel =
    element.onlostpointercapture =
      finish;
  element.onkeydown = (e) => {
    if (!["Home", "End", "ArrowLeft", "ArrowRight"].includes(e.key)) return;
    e.stopPropagation();
    e.preventDefault();
    const { start, stop, position, playing } = read();
    const duration = stop - start;
    const t = Math.min(duration, position - start);
    const step = e.shiftKey ? 0.1 : 0.02;
    const note = (t * 12) / duration;
    const values = {
      Home: 0,
      End: duration,
      ArrowLeft: staff
        ? ((Math.ceil(note - 1e-7) - 1) * duration) / 12
        : t - step,
      ArrowRight: staff
        ? ((Math.floor(note + 1e-7) + 1) * duration) / 12
        : t + step,
    };
    move(start + Math.max(0, Math.min(duration, values[e.key])), playing);
  };
}

function clef(c, left, ink, sharps = false) {
  c.save();
  c.translate(left - 153, 0);
  // Hand-drawn treble clef, barlines and signature.
  c.fillStyle = ink;
  c.fill(
    new Path2D(
      "M185 23 C168 38 184 69 186 94 C188 108 177 108 174 104 C180 104 181 96 175 96 C168 96 170 108 179 108 C188 108 189 101 187 92 C182 68 173 39 185 31 C191 28 191 39 182 48 C173 57 163 63 165 75 C167 91 193 96 197 78 C200 61 175 58 175 73 C175 79 179 81 181 81 C174 74 181 66 188 69 C199 74 192 93 176 86 C160 77 178 61 185 53 C194 43 195 30 185 23Z",
    ),
  );
  if (sharps) {
    for (const [x, y] of [
      [209, 45],
      [221, 60.6],
      [233, 39.8],
    ].slice(0, sharps === 2 ? 2 : 3)) {
      for (const d of [-2, 2]) c.fillRect(x + d, y - 10, 1.25, 20);
      c.save();
      c.translate(x, y);
      c.rotate(-0.27);
      for (const d of [-4, 2]) c.fillRect(-4.6, d, 10, 2.5);
      c.restore();
    }
    c.translate(36, 0);
  }
  for (let y of [46, 67]) {
    c.save();
    c.translate(208, y);
    c.fill(
      new Path2D(
        "M10 0 L16 0 L3 13 L10 13 L10 10 L14 8 L14 13 L19 13 L19 15 L14 15 L14 17 L17 17 L17 19 L7 19 L7 17 L10 17 L10 15 L0 15 L0 12 Z",
      ),
    );
    c.restore();
  }
  c.restore();
}
