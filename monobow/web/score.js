// Original two-measure open-A drill. Each bar totals four quarter beats.
// Tick marks summarize complete measured takes. The cursor is an edit cue.
function scoreState(t) {
  const { r, i, m, cents } = cue(t);
  const frame = t * edit.fps + 1e-7,
    e = r.event;
  const fault = e.impact != null && frame >= e.verdict;
  const done = e.confirm != null && frame >= e.confirm;
  const checks = [0, 0, 0];
  if (!edit.uncut) {
    for (let j = 0; j < i; j++) {
      const old = edit.takes[j];
      checks[old.marks / 4 - 1] = old.audio.passed ? 1 : -1;
    }
    for (let gate = 0; gate < r.marks / 4 - 1; gate++) {
      if (frame >= Math.round(r.start * edit.fps) + [80, 170][gate])
        checks[gate] = 1;
    }
    if (
      r.audio.passed &&
      r.marks === 12 &&
      frame >= Math.round(r.start * edit.fps) + 260
    )
      checks[2] = 1;
  }
  if (fault || done) checks[r.marks / 4 - 1] = fault ? -1 : 1;
  const meter = done
    ? "✓"
    : fault
      ? Math.round(edit.takes[i].audio.stable * 100) + "%"
      : cents == null
        ? "–"
        : (cents > 0 ? "+" : "") + cents + "¢";
  return { i, m, fault, done, meter, checks };
}
function paintScore(canvas, state) {
  const { i, m, fault, done, meter, checks } = state;
  const paper = "#fcfcfc",
    ink = "#171b21",
    light = "#a6acb1",
    active = "#d87a00",
    red = "#ee3028",
    green = "#008962";
  const c = canvas.getContext("2d"),
    k = canvas.width / 1100;
  c.setTransform(k, 0, 0, k, 0, 0);
  c.fillStyle = paper;
  c.fillRect(0, 0, 1100, 132);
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
  text(String(i + 1).padStart(2, "0"), 76, 80, i >= 99 ? 26 : 39, ink);
  for (let j = 0; j < 5; j++)
    line(153, 45 + j * 10.4, 918, 45 + j * 10.4, 0.89, "#a4a6a8");
  for (let x of [153, 580, 911, 918])
    line(x, 44.6, x, 87.1, x === 918 ? 3.6 : 1.36);
  // Hand-drawn treble clef, barlines and signature.
  c.fillStyle = ink;
  c.fill(
    new Path2D(
      "M185 23 C168 38 184 69 186 94 C188 108 177 108 174 104 C180 104 181 96 175 96 C168 96 170 108 179 108 C188 108 189 101 187 92 C182 68 173 39 185 31 C191 28 191 39 182 48 C173 57 163 63 165 75 C167 91 193 96 197 78 C200 61 175 58 175 73 C175 79 179 81 181 81 C174 74 181 66 188 69 C199 74 192 93 176 86 C160 77 178 61 185 53 C194 43 195 30 185 23Z",
    ),
  );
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
  const xs = [260, 325, 375, 440, 505, 555, 610, 675, 725, 790, 855, 905];
  for (let j = 0; j < 12; j++) {
    let x = xs[j],
      y = 71,
      color = j < m || done ? ink : j === m ? (fault ? red : active) : light;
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
  if (done) mark(1002, 66, true, 2.84);
  else text(meter, 1004, 76, meter.length > 5 ? 25 : 31, fault ? red : ink);
}
