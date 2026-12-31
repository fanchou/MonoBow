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
let stage;
try {
  stage = createStage($('scene'));
} catch (err) {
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
let testing = false,
  idx = 0,
  rig = 0,
  position = 0.68,
  current,
  pcm,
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
const list = () => (testing ? tests : train);
const label = (i) => (testing ? tests[i].key.toUpperCase() : pad(i + 1));
const act = (i) => (testing ? train[hero] : train[i]);
const result = (i) => (testing ? tests[i].audio : train[i]);
const txt = (id, s) => ($(id).textContent = s);
const show = (id, on) => ($(id).style.display = on ? '' : 'none');
const pct = (v) => fmt(100 * v, 0) + '%';

function spec(row) {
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
    for (let j = 0; j < 3; j++) img.data[k + j] = stops[b][j] + (stops[b + 1][j] - stops[b][j]) * (t - b);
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
  txt('policyTitle', testing ? '验证条件 · 动作已冻结' : '启发式策略 · 累计次数与平均奖励');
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
  if (testing)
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
  txt('note', a.passed ? '本次持续段通过检测，平均电平 ' + fmt(a.level) + ' dBFS。' : reasons(a) + '。');
}
function chart() {
  const data = list(),
    n = data.length;
  txt('chartTitle', testing ? '扰动验证 · ' + n + ' 组' : '学习轨迹 · ' + n + ' 轮');
  $('legend').innerHTML =
    '<span class="pass">' +
    (testing ? '通过' : '三组通过') +
    '</span><span>未通过</span>' +
    (testing ? '' : '<span class="best">历史最优</span>');
  $('marks').replaceChildren();
  const marks = testing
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
    if (i < 0) continue;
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
    if (!testing) path += (i ? ' H' + i + ' V' : 'M0 ') + (100 - train[r.best - 1].score) + ' H' + (i + 1);
  });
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
      i === idx ||
      ((!short || Math.abs(idx - i) > 2) &&
        (i === 0 ||
          i === n - 1 ||
          (testing ? i === DATA.test.length || (!short && (i + 1) % 6 === 0) : (i + 1) % every === 0)));
    v.textContent = want ? label(i) : '';
    v.className = i === idx ? 'active' : '';
  });
}
function install(i) {
  idx = i;
  const t = act(i);
  current = testing ? tests[i] : t.rows[rig];
  pcm = new Int16Array(dataBytes(current.pcm).buffer);
  const a = current.audio;
  txt(
    'sceneTag',
    testing
      ? '验证  /  ' + label(i) + '   ·   冻结动作 ' + pad(hero + 1)
      : '第 ' +
          label(i) +
          ' 轮  /  ' +
          (DATA.budget || train.length) +
          '   ·   ' +
          (t.passed ? '三组通过' : '训练探索'),
  );
  txt('action', testing ? (i < DATA.test.length ? '网格扰动' : '随机扰动') : t.rule);
  txt('pitch', fmt(a.pitch, 2));
  txt('verdict', a.passed ? '达标' : '未达标');
  $('verdict').className = 'badge' + (a.passed ? ' good' : '');
  txt('hit', a.hits + ' / ' + a.frames);
  txt('jitter', fmt(a.sigma, 2) + ' dB');
  txt('fund', fmt(100 * a.fundamental, 1) + '%');
  txt('err', fmt(a.p95, 1) + ' 音分');
  for (let [id, bad] of [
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
  $('prev').disabled = i === 0;
  $('next').disabled = i === list().length - 1;
}
function draw(t, angle = 0) {
  position = Math.min(t, DATA.duration);
  const q = current.motion,
    u = Math.min(q.length - 1, position * 100),
    j = Math.floor(u);
  const m = q[j].map((x, k) => x + (u - j) * (q[Math.min(q.length - 1, j + 1)][k] - x));
  stage.render(m, m[4], m[6], current.rig.height, angle);
  txt('load', fmt(m[4], 3));
  txt('speed', fmt(m[5] * 1000));
  txt('dist', fmt(m[6] * 1000));
  $('cursor').style.left = pctPrecise(position / DATA.duration);
  $('seek').value = position;
  txt('clock', fmt(position, 2) + ' / 2.50 s');
}
function pctPrecise(p) {
  return (100 * p).toFixed(3) + '%';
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
function stop() {
  if (src) {
    src.stop();
    src.disconnect();
    src = null;
  }
  cancelAnimationFrame(raf);
  running = false;
  buttons();
}
function tick() {
  if (!running) return;
  const t = Math.max(0, ctx.currentTime - began);
  if (t >= DATA.duration) {
    stop();
    if (auto && idx < list().length - 1) {
      install(idx + 1);
      start(0);
    } else draw(DATA.duration);
  } else {
    draw(t);
    raf = requestAnimationFrame(tick);
  }
}
function start(t) {
  if (!ctx) {
    ctx = new AudioContext();
    gain = ctx.createGain();
    gain.connect(ctx.destination);
  }
  ctx.resume();
  gain.gain.value = silent ? 0 : 0.68;
  src = ctx.createBufferSource();
  const buf = ctx.createBuffer(1, pcm.length, DATA.audio_hz);
  const dst = buf.getChannelData(0);
  for (let i = 0; i < pcm.length; i++) dst[i] = pcm[i] / 32768;
  src.buffer = buf;
  src.connect(gain);
  began = ctx.currentTime - t;
  src.start(0, t);
  started = running = true;
  buttons();
  tick();
}
function toggle() {
  if (DATA.live) follow(false);
  if (running) {
    stop();
    return;
  }
  start(started && position < DATA.duration - 0.001 ? position : 0);
}
function select(i) {
  if (DATA.live && $('follow') && !followingUpdate) follow(false);
  if (i < 0 || i >= list().length) return;
  const resume = running;
  stop();
  install(i);
  started = false;
  if (resume) start(0);
  else draw(0.68);
}
function mode(isTest) {
  if (DATA.live && isTest) return;
  testing = isTest;
  stop();
  $('train').classList.toggle('on', !testing);
  $('test').classList.toggle('on', testing);
  show('rig', !testing);
  show('rigged', testing);
  txt('rigged', '冻结后独立检验');
  chart();
  select(0);
}
function setView(i) {
  view = i;
  stage.camera?.(i);
  [...$('views').children].forEach((b, j) => b.classList.toggle('on', j === i));
}
$('train').onclick = () => mode(false);
$('test').onclick = () => mode(true);
$('prev').onclick = () => select(idx - 1);
$('next').onclick = () => select(idx + 1);
$('play').onclick = toggle;
$('sound').onclick = () => {
  silent = !silent;
  if (gain) gain.gain.value = silent ? 0 : 0.68;
  buttons();
};
$('auto').onclick = () => {
  auto = !auto;
  buttons();
};
$('rig').onchange = () => {
  rig = $('rig').selectedIndex;
  select(idx);
};
let resumeSeek = false;
$('seek').oninput = () => {
  resumeSeek = resumeSeek || running;
  const t = Number($('seek').value);
  stop();
  started = true;
  draw(t);
};
$('seek').onchange = () => {
  if (resumeSeek && position < DATA.duration) start(position);
  resumeSeek = false;
};
$('info').onclick = () => {
  stop();
  $('help').showModal();
};
$('close').onclick = () => $('help').close();
[...$('views').children].forEach(
  (b, i) =>
    (b.onclick = () => {
      setView(i);
      draw(position);
    }),
);
window.repaint = () => draw(position);
window.onresize = () => {
  axis();
  draw(position);
};
window.onkeydown = (e) => {
  if ($('help').open || ['SELECT', 'INPUT'].includes(e.target.tagName)) return;
  if (e.code === 'Space') {
    e.preventDefault();
    toggle();
  } else if (e.key === 'ArrowLeft') select(idx - 1);
  else if (e.key === 'ArrowRight') select(idx + 1);
};
let followingUpdate = true,
  following = true;
mode(false);
followingUpdate = false;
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
      train.length === DATA.budget ? '验证中…' : '训练中  ' + train.length + ' / ' + DATA.budget;
    try {
      const resp = await fetch('/progress/' + train.length, { cache: 'no-store' });
      if (!resp.ok) throw Error('服务不可用');
      const event = await resp.json();
      if (event.error) {
        status.textContent = '训练中断，请检查终端';
        return;
      }
      if (event.trials.length || event.end) {
        train.push(...event.trials);
        hero = train[train.length - 1].best - 1;
        first = train.findIndex((t) => t.passed);
        if (event.end) {
          Object.assign(DATA, event.end, { live: false });
          tests = DATA.test.concat(DATA.blind);
          $('test').disabled = false;
          followBtn.remove();
          status.textContent = '训练完成 · ' + train.length + ' 轮';
        }
        chart();
        if (following) {
          install(event.end ? hero : train.length - 1);
          started = false;
          draw(0.68);
        } else install(idx);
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
      mode(test);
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
