'use strict';
const $ = (id) => document.getElementById(id),
  fmt = (x, n = 1) => (x == null ? '—' : x.toFixed(n)),
  pad = (i) => String(i).padStart(2, '0');
const train = DATA.trials;
let tests = DATA.test.concat(DATA.blind),
  hero = DATA.champion - 1,
  first = train.findIndex((t) => t.passed);
const film = new URLSearchParams(location.search).has('film');
if (film) document.body.classList.add('film');
const edit = { fps: 60, target: DATA.target, takes: [], mode: DATA.mode || 'bows' };
const pan = { az: 0, el: 0, zoom: 1, lab: true };
let stage;
try {
  stage = setupStudio($('scene'), true);
} catch (err) {
  console.warn('WebGL unavailable', err);
  const cv = $('scene').cloneNode();
  $('scene').replaceWith(cv);
  $('views').textContent = '二维俯视';
  // Geometry-only fallback for browsers without WebGL.
  stage = {
    render(q, n, y) {
      const w = (cv.width = cv.clientWidth * 2),
        h = (cv.height = cv.clientHeight * 2),
        c = cv.getContext('2d');
      c.translate(w * 0.57, h * 0.51);
      c.scale(w * 0.68, -w * 0.68);
      function line(a, b, col, r) {
        c.beginPath();
        c.lineWidth = r;
        c.strokeStyle = col;
        c.lineCap = 'round';
        c.moveTo(...a);
        c.lineTo(...b);
        c.stroke();
      }
      const vec = (a, ang) => [a[0] + 0.3 * Math.cos(ang), a[1] + 0.3 * Math.sin(ang)];
      const a = [-0.53, 0.255],
        b = vec(a, q[0]),
        p = vec(b, q[0] + q[1]),
        ang = q[0] + q[1] + q[2];
      line([0, -0.17], [0, 0.025], '#a65626', 0.16);
      line([0, 0], [0, 0.22], '#382b28', 0.05);
      line([0, -0.125], [0, 0.205], '#ffe7c2', 0.004);
      line(p, [p[0] + 0.65 * Math.cos(ang), p[1] + 0.65 * Math.sin(ang)], '#e8c9a4', 0.012);
      line(a, b, '#a9bcca', 0.09);
      line(b, p, '#e4e9ef', 0.072);
      [a, b, p].forEach((x) => line(x, x, '#223139', 0.055));
      if (n > 0.002) line([0, y - 0.125], [0, y - 0.125], '#6de4cb', 0.028);
    },
  };
}
let retrying = false,
  testing = false,
  idx = 0,
  rig = 0,
  position = 0.68,
  current,
  started = false,
  running = false,
  auto = true,
  silent = false,
  ctx,
  src,
  gain,
  began,
  raf,
  view = 0;
const svg = (d) => '<svg viewBox="0 0 24 24"><path d="' + d + '"/></svg>';
const dataBytes = (x) => Uint8Array.from(atob(x), (v) => v.charCodeAt(0));
const cases = DATA.retries?.cases || [];
const retryCase = () => cases[$('caseList').selectedIndex];
const list = () => (retrying ? retryCase().clips : testing ? tests : train);
const label = (i) =>
  retrying ? '第 ' + (i + 1) + ' 弓' : testing ? tests[i].key.toUpperCase() : pad(i + 1);
const act = (i) => (retrying ? train[list()[i].trial - 1] : testing ? train[hero] : train[i]);
const result = (i) => (testing ? list()[i].audio : train[i]);
const txt = (id, s) => ($(id).textContent = s);
const show = (id, on) => ($(id).style.display = on ? '' : 'none');
const pct = (v) => fmt(100 * v, 0) + '%';

let analysisWindows = [],
  lastWindow = -2;
function spec(row) {
  // Measurements become available at the end of each 60 ms window.
  let hits = 0,
    total = 0;
  lastWindow = -2;
  analysisWindows = row.ear.map(([t, hz, , , , ok]) => {
    const active = t >= 0.3 && t <= 2.3;
    if (active) {
      total++;
      hits += Number(ok);
    }
    return { end: t + 0.03, hz, hits, total, state: !active ? '' : ok ? 'pass' : 'miss' };
  });
  const c = $('spec'),
    g = c.getContext('2d'),
    a = dataBytes(row.spec);
  const w = (c.width = 750),
    h = (c.height = 320),
    tmp = document.createElement('canvas');
  tmp.width = 250;
  tmp.height = 160;
  const v = tmp.getContext('2d'),
    img = v.createImageData(250, 160);
  const stops = [
    [9, 17, 28],
    [23, 44, 71],
    [24, 85, 105],
    [44, 177, 173],
    [133, 243, 204],
    [255, 204, 117],
  ];
  for (let i = 0; i < a.length; i++) {
    const k = 4 * ((159 - (i % 160)) * 250 + Math.floor(i / 160)),
      t = a[i] / 51,
      b = Math.min(4, Math.floor(t));
    for (let j = 0; j < 3; j++)
      img.data[k + j] = stops[b][j] + (stops[b + 1][j] - stops[b][j]) * (t - b);
    img.data[k + 3] = 255;
  }
  v.putImageData(img, 0, 0);
  g.drawImage(tmp, 0, 0, w, h - 12);
  g.fillStyle = '#e7fffc28';
  for (let j = 1; j < 5; j++) g.fillRect((w * j) / 5, 0, 1, h);
  for (let j = 1; j < 4; j++) g.fillRect(0, ((h - 12) * j) / 4, w, 1);
  g.fillStyle = '#d4ebe3aa';
  for (let j = 0; j < w; j += 14) g.fillRect(j, (h - 12) * 0.89, 6, 1);
  g.fillStyle = '#223241';
  g.fillRect(0, h - 10, w, 10);
  row.ear.forEach(([t, f, d, c, b, m]) => {
    if (t >= 0.3 && t <= 2.3) {
      g.fillStyle = m ? '#58d1b0' : '#e69865';
      g.fillRect(Math.round((t - 0.01) * 300), h - 10, 6, 10);
    }
  });
}
function reasons(a) {
  const why = [];
  if (a.stable < 0.95) why.push('稳定帧不足');
  if (a.sigma > 1.2) why.push('音量起伏过大');
  if (a.p95 == null || a.p95 > 15) why.push('音高偏离目标');
  if (a.level < -30 || a.level > -19) why.push(a.level < -30 ? '音量过低' : '音量过高');
  if (a.peak > 0.99) why.push('峰值过高');
  return why.join('、');
}
function lines(items) {
  return items
    .map(
      ([name, val, p]) =>
        '<div class="line"><span>' +
        name +
        '</span><s><u style="width:' +
        pct(Math.min(1, p)) +
        '"></u></s><b>' +
        val +
        '</b></div>',
    )
    .join('');
}
function explain() {
  const t = act(idx),
    s = t.stroke,
    r = current.rig,
    a = current.audio;
  txt(
    'policyTitle',
    retrying
      ? '重试工况 · 共用同一组扰动'
      : testing
        ? '验证条件 · 动作已冻结'
        : '启发式策略 · 累计次数与平均奖励',
  );
  $('params').innerHTML = lines([
    ['目标弓压', fmt(s.load, 3) + ' N', Math.log(s.load / 0.012) / Math.log(250)],
    ['目标弓速', fmt(s.speed * 1000) + ' mm/s', s.speed / 0.208],
    ['弓桥距离', fmt(s.distance * 1000) + ' mm', s.distance / 0.084],
    ['起弓时间', fmt(s.attack * 1000, 0) + ' ms', s.attack / 0.3],
    ['起弓压力倍率', fmt(s.accent, 2) + ' ×', s.accent / 1.65],
  ]);
  $('policy').innerHTML = testing
    ? lines([
        ['弦高偏移', fmt(r.height * 1e6) + ' μm', 0.5 + r.height / 0.00012],
        ['摩擦系数', fmt(r.mu, 3), r.mu],
        ['弦张力', fmt(r.tension, 3) + ' N', r.tension / 70],
        ['速度扰动', fmt(r.tracking * 100, 2) + '%', 0.5 + r.tracking / 0.08],
        ['平均接触力', fmt(current.observed.load, 3) + ' N', current.observed.load / 3],
      ])
    : lines(
        DATA.operators.map((op, i) => [op, t.counts[i] + ' 次　' + fmt(t.weights[i], 2), t.weights[i]]),
      );
  const h = t.rows.filter((e) => e.audio.passed).length;
  txt(
    'score',
    testing ? '单次得分  ' + fmt(a.score, 2) : '综合分  ' + fmt(t.score, 2) + '　' + h + '/3 通过',
  );
  let text = '';
  if (retrying)
    text =
      '第 ' +
      (idx + 1) +
      ' 弓采用训练第 ' +
      current.trial +
      ' 轮动作。' +
      (a.passed
        ? '听音达标，停止重试。'
        : idx + 1 < list().length
          ? '听音未通过，下一弓更换动作。'
          : '重试结束，仍未通过。');
  else if (testing)
    text =
      '固定第 ' +
      pad(hero + 1) +
      ' 轮动作　·　网格扰动 ' +
      DATA.test_passes +
      '/' +
      DATA.test.length +
      ' 通过　·　随机扰动 ' +
      DATA.blind_passes +
      '/' +
      DATA.blind.length +
      ' 通过';
  else if (idx === 0) text = '从一组固定动作起步，听音器评价音准、响度和稳定性。';
  else {
    const lead = train[train[idx - 1].best - 1],
      p = lead.stroke;
    function signed(d, k) {
      return (d >= 0 ? '+' : '') + fmt(d, k);
    }
    text =
      '相对第 ' +
      pad(lead.id) +
      ' 轮优选动作，弓压 ' +
      signed(s.load - p.load, 3) +
      ' N，弓速 ' +
      signed((s.speed - p.speed) * 1000, 1) +
      ' mm/s。' +
      (idx === first
        ? '首次全通过。'
        : t.improved
          ? '更新最佳动作。'
          : '保留第 ' + pad(t.best) + ' 轮动作。');
  }
  txt('message', text);
  txt(
    'note',
    a.passed ? '本次持续段通过检测，平均电平 ' + fmt(a.level) + ' dBFS。' : reasons(a) + '。',
  );
}
function chart() {
  const data = list(),
    n = data.length;
  txt(
    'chartTitle',
    retrying
      ? '重试轨迹 · ' + n + ' 弓'
      : testing
        ? '扰动验证 · ' + n + ' 组'
        : '学习轨迹 · ' + n + ' 轮',
  );
  $('legend').innerHTML =
    '<span class="pass">' +
    (testing ? '通过' : '三组通过') +
    '</span><span>未通过</span>' +
    (testing ? '' : '<span class="best">历史最优</span>');
  $('marks').replaceChildren();
  const marks = retrying
    ? []
    : testing
      ? [
          [0, '网格扰动'],
          [DATA.test.length, '随机扰动'],
          [tests.findIndex((t, i) => !t.audio.passed && i >= DATA.test.length), '随机失稳'],
        ]
      : [
          [0, '起点'],
          [first, '首次达标'],
          [hero, DATA.live ? '当前最优' : '最终最优'],
        ];
  for (let [i, name] of marks) {
    if (i < 0 || i >= n) continue;
    const b = document.createElement('button');
    b.textContent = name + ' ' + label(i);
    b.dataset.index = i;
    b.onclick = () => select(i);
    $('marks').append(b);
  }
  $('bars').replaceChildren();
  $('axis').replaceChildren();
  let path = '';
  data.forEach((_, i) => {
    const r = result(i),
      el = document.createElement('button');
    el.title = label(i) + ' · ' + fmt(r.score, 2) + ' 分 · ' + (r.passed ? '通过' : '未通过');
    el.ariaLabel = el.title;
    el.innerHTML = '<b style="height:' + Math.max(1, r.score) + '%"></b>';
    if (r.passed) el.className = 'ok';
    el.onclick = () => select(i);
    $('bars').append(el);
    $('axis').append(document.createElement('span'));
    if (!testing)
      path += (i ? ' H' + i + ' V' : 'M0 ') + (100 - train[r.best - 1].score) + ' H' + (i + 1);
  });
  buildTrend();
  $('record').setAttribute('viewBox', '0 0 ' + n + ' 100');
  $('record').innerHTML = testing
    ? ''
    : '<path d="' +
      path +
      '" stroke="#ffc287" fill="none" vector-effect="non-scaling-stroke" stroke-width="1.8"/>';
}
function axis() {
  const n = list().length,
    short = innerWidth < 700;
  [...$('axis').children].forEach((v, i) => {
    const every = short ? 10 : 5;
    const want =
      retrying ||
      i === idx ||
      ((!short || Math.abs(idx - i) > 2) &&
        (i === 0 ||
          i === n - 1 ||
          (testing ? i === DATA.test.length || (!short && (i + 1) % 6 === 0) : (i + 1) % every === 0)));
    v.textContent = want ? label(i) : '';
    v.className = i === idx ? 'active' : '';
  });
}
// Every selector goes through the same queue. The training chart stays indexed by
// round, while playback advances one measured rig at a time.
const rigNames = ['标准工况', '低弦位', '高弦位'];
const phases = {
  playing: '运弓',
  freeze: '收弓',
  look: '回望',
  wind: '扬鞭',
  impact: '触肩',
  recoil: '受击',
  reset: '复位',
  ready: '待命',
  waiting: '等待',
  passed: '通过',
};
let queue = [],
  index = 0,
  duration = 0,
  rate = 1,
  previewEnd = Infinity,
  pending = false;
let following = false,
  resumeSeek = false,
  lastState = '',
  cameraMode = 1,
  dragging;
const selected = () => queue[index];
function representative(rows) {
  return rows.reduce((k, r, j) => {
    const a = r.audio,
      b = rows[k].audio;
    return a.passed !== b.passed ? (a.passed ? k : j) : a.score < b.score ? j : k;
  }, 0);
}
function buildTrend() {
  const strip = $('trend');
  strip.replaceChildren();
  queue = [];
  let prior = 0,
    offset = 0;
  list().forEach((round, i) => {
    const rigs = testing
      ? [0]
      : edit.mode === 'bows'
        ? [0, 1, 2]
        : [edit.mode === 'rounds' ? representative(round.rows) : 0];
    const group = document.createElement('div');
    for (const j of rigs) {
      const row = testing ? round : round.rows[j];
      const entry = { row, i, j, prior, offset };
      queue.push(entry);
      offset += row.event.ready + 3;
      prior += Number(!row.audio.passed);
      const b = document.createElement('button');
      const name = testing ? label(i) : '第 ' + (i + 1) + ' 轮 · ' + rigNames[j];
      b.title = name;
      b.ariaLabel = name;
      b.onclick = () => choose(i, j);
      entry.cell = b;
      group.append(b);
    }
    strip.append(group);
  });
  lastState = '';
}
function install(i) {
  const chosen = queue.findIndex((q) => q.i === i && (testing || edit.mode !== 'bows' || q.j === rig));
  if (chosen < 0) throw Error('找不到对应录音');
  index = chosen;
  idx = i;
  const item = selected(),
    t = act(i);
  current = item.row;
  if (!testing) rig = item.j;
  $('rig').selectedIndex = rig;
  const a = current.audio,
    e = current.event;
  const delta = item.offset;
  duration = lengthOf(current);
  $('seek').max = duration;
  const take = {
    trial: t.id,
    rig: item.j,
    results: t.rows.map((r) => r.audio.passed),
    audio: a,
    start: delta / edit.fps,
    stop: delta / edit.fps + DATA.duration,
    strokes: 1,
    marks: 12,
    event: Object.fromEntries(Object.entries(e).map(([k, v]) => [k, v + delta])),
    pos: current.pos,
    ear: current.ear,
    gap: current.motion.map((q) => Math.max(0, q[3] - current.rig.height) * (154 / 0.33)),
    bridge: current.motion.map((q) => q[6]),
  };
  edit.takes = [take];
  $('prev').disabled = index === 0;
  $('next').disabled = index === queue.length - 1;
  txt(
    'sceneTag',
    retrying
      ? '重试  /  ' + label(i) + ' · 动作 ' + pad(t.id)
      : testing
        ? '验证  /  ' + label(i) + ' · 冻结动作 ' + pad(hero + 1)
        : '第 ' + label(i) + ' 轮 / ' + (DATA.budget || train.length) + ' · ' + rigNames[rig],
  );
  txt(
    'action',
    retrying ? '同工况重试' : testing ? (i < DATA.test.length ? '网格扰动' : '随机扰动') : t.rule,
  );
  txt('pitch', fmt(a.pitch, 2));
  txt('hit', a.hits + ' / ' + a.frames);
  txt('jitter', fmt(a.sigma, 2) + ' dB');
  txt('fund', fmt(100 * a.fundamental, 1) + '%');
  txt('err', fmt(a.p95, 1) + ' 音分');
  for (const [id, bad] of [
    ['hit', a.stable < 0.95],
    ['jitter', a.sigma > 1.2],
    ['fund', a.fundamental < 0.38],
    ['err', a.p95 == null || a.p95 > 15],
  ])
    $(id).classList.toggle('warn', bad);
  spec(current);
  explain();
  axis();
  [...$('bars').children].forEach((b, j) => b.classList.toggle('now', j === idx));
  [...$('marks').children].forEach((b) => b.classList.toggle('on', +b.dataset.index === idx));
  [...$('compare').children].forEach((b, j) => b.classList.toggle('on', j === idx));
  lastState = '';
}
function statusAt(t) {
  const frame = t * 60 + 1e-7,
    e = current.event;
  const state = pending ? '等待下一轮' : phases[acting(e, frame).phase];
  if ($('phase').textContent !== state) txt('phase', state);
  const judged = frame >= (e.confirm ?? e.verdict),
    hit = frame >= (e.impact ?? Infinity);
  const signature = [index, judged, hit, running, started, frame >= e.verdict, queue.length].join('/');
  if (lastState === signature) return;
  lastState = signature;
  const a = current.audio;
  const inspect = !running && !started;
  const revealed = inspect || judged;
  $('measure').hidden = frame >= e.verdict;
  $('resultLine').hidden = frame < e.verdict;
  txt(
    'resultLine',
    '稳定帧 ' +
      a.hits +
      ' / ' +
      a.frames +
      '　·　' +
      (!judged ? '收弓，等待确认' : a.passed ? '通过，保持静止' : reasons(a)),
  );
  $('sceneState').className = judged ? (a.passed ? 'pass' : 'fail') : '';
  txt('verdict', revealed ? (a.passed ? '达标' : '未达标') : frame >= e.verdict ? '确认中' : '听音中');
  $('verdict').className = 'badge' + (!revealed ? ' listening' : a.passed ? ' good' : '');
  txt(
    'note',
    revealed
      ? a.passed
        ? '本次持续段通过检测，平均电平 ' + fmt(a.level) + ' dBFS。'
        : reasons(a) + '。'
      : '听完 2.5 秒琴声后判定，拟音不参与评分。',
  );
  $('reaction').hidden = !judged;
  $('audition').hidden = !judged || a.passed;
  txt('reaction', a.passed ? '确认通过' : '触肩');
  const count = index + Number(judged);
  const strikes = selected().prior + Number(hit);
  txt('tally', '已判 ' + count + ' / ' + queue.length + '　击打 ' + strikes);
  queue.forEach((q, n) => {
    q.cell.className =
      (n < count ? (q.row.audio.passed ? 'pass' : 'fail') : '') + (n === index ? ' active' : '');
  });
}
function showWindow(t) {
  const el = $('spectrum');
  el.setAttribute('aria-valuenow', t.toFixed(3));
  let k = analysisWindows.length - 1;
  while (k >= 0 && analysisWindows[k].end > t + 1e-6) k--;
  if (k === lastWindow) return;
  lastWindow = k;
  const w = analysisWindows[k];
  const text = w
    ? (w.hz > 0 ? fmt(w.hz, 1) + ' Hz' : '未检出基频') +
      '　' +
      (w.total ? '稳定 ' + w.hits + '/' + w.total : '起弓')
    : '等待首个分析窗';
  $('readout').dataset.state = w?.state ?? '';
  txt('readout', text);
  el.setAttribute('aria-valuetext', fmt(t, 2) + ' 秒，' + text);
}
function draw(t, angle = 0) {
  position = Math.min(Math.max(0, t), duration);
  const sample = Math.min(position, DATA.duration);
  const q = current.motion,
    u = Math.min(q.length - 1, sample * 100),
    j = Math.floor(u);
  const m = q[j].map((v, k) => lerp(v, q[Math.min(q.length - 1, j + 1)][k], u - j));
  const time = selected().offset / 60 + position;
  if (stage.pose) {
    const cv = $('scene'),
      w = cv.clientWidth,
      h = cv.clientHeight;
    const ratio = Math.min(devicePixelRatio, 1.75, 1640 / Math.max(w, 1));
    const width = Math.max(2, Math.round(w * ratio)),
      height = Math.max(2, Math.round(h * ratio));
    if (cv.width !== width || cv.height !== height) {
      stage.R.setSize(width, height, false);
      stage.camera.aspect = width / height;
      stage.camera.fov =
        (2 *
          Math.atan(Math.tan((16.77 * Math.PI) / 360) * Math.max(1.04, 1.87 / stage.camera.aspect)) *
          180) /
        Math.PI;
      stage.camera.updateProjectionMatrix();
    }
    stage.pose(time, cameraMode, { ...pan, az: pan.az + angle });
    stage.draw();
  } else stage.render(m, m[4], m[6]);
  if (!$('sheet').hidden) {
    const score = scoreState(time);
    if (testing) {
      score.checks = [0, 0, 0];
      score.label = retrying ? 'R' + (idx + 1) : label(idx);
    }
    paintScore($('sheet'), score);
  }
  statusAt(position);
  const active = position <= DATA.duration;
  txt('load', active ? fmt(m[4], 3) : '—');
  txt('speed', active ? fmt(m[5] * 1000) : '—');
  txt('dist', active ? fmt(m[6] * 1000) : '—');
  showWindow(sample);
  $('cursor').style.left = ((100 * sample) / DATA.duration).toFixed(3) + '%';
  $('seek').value = position;
  txt('clock', fmt(position, 2) + ' / ' + fmt(duration, 2) + ' s');
}
function buttons() {
  $('play').innerHTML = svg(running ? 'M6 4h4v16H6zM14 4h4v16h-4z' : 'M6 3l15 9-15 9z');
  $('play').ariaLabel = running ? '暂停' : '播放';
  $('sound').innerHTML = svg(
    'M2 9h4l6-5v16l-6-5H2z' +
      (silent
        ? 'M15 8l7 7-1 1-7-7zM14 15l7-7 1 1-7 7z'
        : 'M14 8a5 5 0 010 8v-2a3 3 0 000-4zM16 4a9 9 0 010 16v-2a7 7 0 000-12z'),
  );
  $('sound').ariaLabel = silent ? '开启声音' : '静音';
  $('auto').classList.toggle('on', auto);
  txt('auto', auto ? '连播' : '单次');
}
// Schedule sound on the Web Audio clock. The next stroke must not wait for a
// paint callback. Keep only one successor so users can cancel or change course.
let queued = null,
  pausedLimit = Infinity;
function cancelQueued() {
  if (!queued) return;
  queued.player.stop();
  queued.player.disconnect();
  queued = null;
}
function stop() {
  cancelQueued();
  if (src) {
    src.stop();
    src.disconnect();
    src = null;
  }
  cancelAnimationFrame(raf);
  running = pending = false;
  pausedLimit = previewEnd = Infinity;
  buttons();
}
function lengthOf(row) {
  return (row.event.ready + 3) / edit.fps;
}
function makeSource(row) {
  const buffer = ctx.createBuffer(1, Math.round(lengthOf(row) * DATA.audio_hz), DATA.audio_hz);
  const dst = buffer.getChannelData(0);
  function copy(raw, offset) {
    const values = new Int16Array(dataBytes(raw).buffer);
    for (let i = 0; i < values.length; i++) dst[i + offset] = values[i] / 32768;
  }
  copy(row.pcm, 0);
  if (row.tail) copy(row.tail, Math.round(DATA.duration * DATA.audio_hz));
  const player = ctx.createBufferSource();
  player.buffer = buffer;
  player.playbackRate.value = rate;
  player.connect(gain);
  return player;
}
function scheduleNext() {
  const next = queue[index + 1];
  if (!running || !auto || Number.isFinite(previewEnd) || !next) {
    cancelQueued();
    return;
  }
  if (queued?.row === next.row) return;
  cancelQueued();
  const player = makeSource(next.row);
  const when = Math.max(began + duration / rate, ctx.currentTime);
  player.start(when, 0, lengthOf(next.row));
  queued = { player, when, row: next.row };
}
function audioPosition() {
  if (!running) return position;
  if (queued && ctx.currentTime >= queued.when) {
    const next = queue[index + 1];
    src.disconnect();
    src = queued.player;
    began = queued.when;
    queued = null;
    if (!testing) rig = next.j;
    install(next.i);
    scheduleNext();
  }
  return Math.max(0, (ctx.currentTime - began) * rate);
}
function tick() {
  if (!running) return;
  const t = audioPosition();
  const end = Math.min(duration, previewEnd);
  if (t >= end && !queued) {
    const wait = DATA.live && auto && !Number.isFinite(previewEnd);
    stop();
    pending = wait;
    draw(end);
  } else {
    draw(t);
    raf = requestAnimationFrame(tick);
  }
}
function start(t, end = Infinity) {
  if (!ctx) {
    ctx = new AudioContext();
    gain = ctx.createGain();
    gain.connect(ctx.destination);
  }
  ctx.resume();
  gain.gain.value = silent ? 0 : 0.68;
  src = makeSource(current);
  const when = ctx.currentTime;
  began = when - t / rate;
  previewEnd = end;
  pausedLimit = Infinity;
  src.start(when, t, Math.min(duration, end) - t);
  started = running = true;
  scheduleNext();
  buttons();
  tick();
}
function manual() {
  if (DATA.live && $('follow')) follow(false);
  pending = false;
}
function pause() {
  if (!running) return;
  const limit = previewEnd;
  const at = Math.min(limit, audioPosition());
  stop();
  if (at < limit) pausedLimit = limit;
  draw(at);
}
function toggle() {
  manual();
  if (running) {
    pause();
    return;
  }
  start(started && position < duration - 0.001 ? position : 0, pausedLimit);
}
function choose(i, j, resume = running) {
  manual();
  if (i < 0 || i >= list().length) return;
  stop();
  if (!testing) rig = j;
  install(i);
  started = false;
  if (resume) start(0);
  else draw(0.68);
}
function select(i) {
  choose(i, rig);
}
function playEntry(n, resume = running) {
  const q = queue[n];
  if (q) choose(q.i, q.j, resume);
}
function seek(t, resume = false, end = Infinity) {
  manual();
  stop();
  started = true;
  t = Math.min(duration, Math.max(0, t));
  if (resume && t < duration) start(t, end);
  else draw(t);
}
const spectrum = $('spectrum');
let scrub = null,
  scrubFrame;
function plotTime(e) {
  const box = spectrum.getBoundingClientRect();
  return clamp((e.clientX - box.left) / box.width) * DATA.duration;
}
spectrum.onpointerdown = (e) => {
  if (scrub || e.button !== 0) return;
  e.preventDefault();
  spectrum.focus({ preventScroll: true });
  spectrum.setPointerCapture(e.pointerId);
  scrub = { id: e.pointerId, resume: running, recording: current };
  seek(plotTime(e));
};
spectrum.onpointermove = (e) => {
  if (scrub?.id !== e.pointerId) return;
  const t = plotTime(e);
  cancelAnimationFrame(scrubFrame);
  scrubFrame = requestAnimationFrame(() => {
    if (scrub?.recording === current) draw(t);
  });
};
function finishScrub(e) {
  if (scrub?.id !== e.pointerId) return;
  cancelAnimationFrame(scrubFrame);
  const { resume, recording } = scrub;
  scrub = null;
  if (recording === current && !running) seek(e.type === 'pointerup' ? plotTime(e) : position, resume);
}
spectrum.onpointerup = spectrum.onpointercancel = spectrum.onlostpointercapture = finishScrub;
spectrum.onkeydown = (e) => {
  const step = e.shiftKey ? 0.1 : 0.02;
  const t = Math.min(DATA.duration, audioPosition());
  const values = { Home: 0, End: DATA.duration, ArrowLeft: t - step, ArrowRight: t + step };
  if (!Object.hasOwn(values, e.key)) return;
  e.stopPropagation();
  e.preventDefault();
  seek(Math.min(DATA.duration, values[e.key]), running);
};
const remembered = {};
function mode(name) {
  if (DATA.live && name !== 'train') return;
  if (name === 'retry' && !cases.length) return;
  pause();
  if (current)
    remembered[retrying ? 'retry' : testing ? 'test' : 'train'] = {
      i: idx,
      j: rig,
      t: position,
      pausedLimit,
      started,
    };
  manual();
  stop();
  testing = name !== 'train';
  retrying = name === 'retry';
  for (const id of ['train', 'test', 'retry']) $(id).classList.toggle('on', name === id);
  show('rig', !testing);
  show('rigged', testing);
  $('playlist').hidden = testing;
  $('recovery').hidden = !retrying;
  txt('rigged', retrying ? '同一工况' : '冻结后独立检验');
  if (retrying) compare();
  const prev = remembered[name];
  if (prev) rig = prev.j;
  chart();
  install(prev?.i ?? 0);
  started = prev?.started ?? false;
  pausedLimit = prev?.pausedLimit ?? Infinity;
  draw(prev?.t ?? 0.68);
}
function compare() {
  const example = retryCase();
  $('compare').replaceChildren();
  example.clips.forEach((r, i) => {
    const b = document.createElement('button');
    b.textContent =
      '第 ' +
      (i + 1) +
      ' 弓 · 动作 ' +
      r.trial +
      '　' +
      r.audio.hits +
      '/' +
      r.audio.frames +
      ' ' +
      (r.audio.passed ? '通过' : '未通过');
    b.onclick = () => playEntry(i, true);
    $('compare').append(b);
  });
}
if (cases.length) {
  $('retry').hidden = false;
  const names = {
    test: '固定',
    blind: '随机',
    reserve: '扩展 A',
    fresh: '扩展 B',
    confirmation: '独立确认',
  };
  for (const c of cases)
    $('caseList').add(new Option(names[c.panel] + ' · ' + pad(c.id) + '　' + c.clips.length + ' 弓'));
  $('caseList').onchange = () => {
    stop();
    compare();
    chart();
    select(0);
  };
  const d = DATA.retries;
  txt(
    'totals',
    '首弓通过 ' +
      d.first +
      ' / ' +
      d.total +
      '　最多三弓通过 ' +
      d.passed +
      ' / ' +
      d.total +
      '　动作顺序 ' +
      d.order.join(' → '),
  );
}
for (const name of ['train', 'test', 'retry']) $(name).onclick = () => mode(name);
$('playlist').value = edit.mode;
$('playlist').onchange = () => {
  edit.mode = $('playlist').value;
  buildTrend();
  select(idx);
};
$('rig').onchange = () => {
  if (edit.mode !== 'bows') {
    edit.mode = $('playlist').value = 'bows';
    buildTrend();
  }
  choose(idx, $('rig').selectedIndex);
};
$('prev').onclick = () => playEntry(index - 1);
$('next').onclick = () => playEntry(index + 1);
$('play').onclick = toggle;
$('sound').onclick = () => {
  silent = !silent;
  if (gain) gain.gain.value = silent ? 0 : 0.68;
  buttons();
};
$('auto').onclick = () => {
  const at = audioPosition();
  auto = !auto;
  pending = false;
  scheduleNext();
  buttons();
  if (!running) draw(at);
};
$('seek').oninput = () => {
  resumeSeek = resumeSeek || running;
  seek(+$('seek').value);
};
$('seek').onchange = () => {
  if (resumeSeek && position < duration) start(position);
  resumeSeek = false;
};
$('backFrame').onclick = () => seek((Math.round(position * 60) - 1) / 60);
$('nextFrame').onclick = () => seek((Math.round(position * 60) + 1) / 60);
$('finishBow').onclick = () => seek(DATA.duration);
$('reaction').onclick = () => seek((current.event.impact ?? current.event.confirm) / 60);
$('audition').onclick = () => seek(current.event.wind / 60, true, (current.event.impact + 36) / 60);
$('rate').onchange = () => {
  const at = audioPosition();
  rate = +$('rate').value;
  if (running) seek(at, true, previewEnd);
};
$('notation').onclick = () => {
  $('sheet').hidden = !$('sheet').hidden;
  $('notation').classList.toggle('on', !$('sheet').hidden);
  $('notation').setAttribute('aria-pressed', String(!$('sheet').hidden));
  draw(position);
};
$('full').onclick = async () => {
  const lab = $('space').parentElement;
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else if (lab.requestFullscreen) await lab.requestFullscreen();
    else lab.classList.toggle('expanded');
  } catch {
    lab.classList.toggle('expanded');
  }
};
$('info').onclick = () => {
  pause();
  $('help').showModal();
};
$('close').onclick = () => $('help').close();
function setView(i) {
  view = i;
  cameraMode = [1, 2, 3, 4, 0][i];
  Object.assign(pan, { az: 0, el: 0, zoom: 1 });
  [...$('views').children].forEach((b, j) => b.classList.toggle('on', i === j));
  draw(position);
}
[...$('views').children].forEach((b, i) => (b.onclick = () => setView(i)));
const surface = $('scene');
surface.onpointerdown = (e) => {
  dragging = { x: e.clientX, y: e.clientY, ...pan, moved: false };
  surface.setPointerCapture(e.pointerId);
};
surface.onpointermove = (e) => {
  if (!dragging || !stage.pose) return;
  const dx = e.clientX - dragging.x,
    dy = e.clientY - dragging.y;
  if (Math.abs(dx) + Math.abs(dy) > 4) dragging.moved = true;
  if (!dragging.moved) return;
  pan.az = dragging.az - dx * 0.006;
  pan.el = Math.max(-0.24, Math.min(0.92, dragging.el + dy * 0.005));
  if (!running) draw(position);
};
surface.onpointerup = () => {
  dragging = null;
};
surface.onpointercancel = () => {
  dragging = null;
};
surface.ondblclick = () => setView(view);
surface.onwheel = (e) => {
  if (!stage.pose) return;
  e.preventDefault();
  pan.zoom = Math.min(2.1, Math.max(0.5, pan.zoom * Math.exp(0.001 * e.deltaY)));
  if (!running) draw(position);
};
new ResizeObserver(() => {
  if (current && !running) draw(position);
}).observe($('space'));
window.onresize = axis;
window.onkeydown = (e) => {
  if (e.key === 'Escape') $('space').parentElement.classList.remove('expanded');
  if ($('help').open || ['SELECT', 'INPUT'].includes(e.target.tagName)) return;
  if (e.code === 'Space') {
    e.preventDefault();
    toggle();
  } else if (e.key === 'ArrowLeft') playEntry(index - 1);
  else if (e.key === 'ArrowRight') playEntry(index + 1);
};
mode('train');
function follow(value) {
  following = value;
  $('follow').classList.toggle('on', value);
  txt('follow', value ? '跟随最新' : '继续跟随');
}
if (DATA.live) {
  $('test').disabled = true;
  const followBtn = document.createElement('button');
  followBtn.id = 'follow';
  $('train').parentElement.append(followBtn);
  followBtn.onclick = () => {
    follow(!following);
    if (following) {
      stop();
      install(train.length - 1);
      started = false;
      draw(0.68);
    }
  };
  follow(true);
  const status = document.querySelector('.engine');
  async function update() {
    status.textContent =
      train.length === DATA.budget ? '验证中…' : '训练中 ' + train.length + ' / ' + DATA.budget;
    try {
      const resp = await fetch('/progress/' + train.length, { cache: 'no-store' });
      if (!resp.ok) throw Error('服务不可用');
      const event = await resp.json();
      if (event.error) {
        status.textContent = '训练异常，请检查终端';
        return;
      }
      if (event.trials.length || event.end) {
        train.push(...event.trials);
        hero = train.at(-1).best - 1;
        first = train.findIndex((t) => t.passed);
        if (event.end) {
          Object.assign(DATA, event.end, { live: false });
          tests = DATA.test.concat(DATA.blind);
          $('test').disabled = false;
          followBtn.remove();
          status.textContent = '已完成 · ' + train.length + ' 轮';
        }
        chart();
        if (following) {
          install(event.end ? hero : train.length - 1);
          started = false;
          draw(0.68);
        } else {
          install(idx);
          scheduleNext();
          if (!DATA.live && index + 1 === queue.length) pending = false;
          if (pending && index + 1 < queue.length) playEntry(index + 1, true);
          else if (!running) draw(position);
        }
      }
    } catch (e) {
      status.textContent = '连接中断，正在重试';
    }
    if (DATA.live) setTimeout(update, 450);
  }
  update();
}
if (film) {
  running = true;
  buttons();
  running = false;
  window.frame = (i, t, cam, caption, angle = 0, test = false) => {
    if (testing !== test) {
      mode(test ? 'test' : 'train');
      running = true;
      buttons();
      running = false;
    }
    if (i !== idx) install(i);
    if (cam !== view) setView(cam);
    if (caption) txt('message', caption);
    for (let id of ['bars', 'record'])
      $(id).style.clipPath = test
        ? 'none'
        : 'inset(-5px ' + (100 - ((i + 1) * 100) / train.length) + '% 0 0)';
    draw(t, angle);
  };
}
