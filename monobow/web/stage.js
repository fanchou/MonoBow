// Z-up; every length below is in metres. The housings are cosmetic.
// The contact line, link frames and fingerboard are in the MuJoCo coordinate frame.
function createStage(canvas) {
  const T = THREE,
    V = T.Vector3,
    scene = new T.Scene(),
    cam = new T.PerspectiveCamera(31, 1, 0.007, 9);
  cam.up.set(0, 0, 1);
  const renderer = new T.WebGLRenderer({
    canvas,
    alpha: true,
    antialias: true,
    preserveDrawingBuffer: true,
  });
  renderer.outputColorSpace = T.SRGBColorSpace;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFSoftShadowMap;
  const mat = (color, metalness = 0.08, roughness = 0.38, extra = {}) =>
    new T.MeshStandardMaterial({ color, metalness, roughness, ...extra });
  const white = mat(0xe1e7e8, 0.13, 0.28),
    ink = mat(0x202936, 0.39, 0.32),
    metal = mat(0x7f919e, 0.65, 0.24),
    black = mat(0x121923, 0.24, 0.32),
    warm = mat(0xf0792b, 0.25, 0.23),
    bronze = mat(0xe7ac65, 0.45, 0.3),
    led = mat(0x6af5dd, 0, 0.25, { emissive: 0x2bccbb }),
    edge = mat(0x7e3216, 0.08, 0.33);
  function set(p, o, x = 0, y = 0, z = 0) {
    p.add(o);
    o.position.set(x, y, z);
    return o;
  }
  const group = (p, ...a) => set(p, new T.Group(), ...a);
  function make(p, geo, m, ...a) {
    let o = set(p, new T.Mesh(geo, m), ...a);
    o.castShadow = o.receiveShadow = true;
    return o;
  }
  function cyl(p, x, y, z, r, h, m, r2 = r, n = 40) {
    let o = make(p, new T.CylinderGeometry(r2, r, h, n), m, x, y, z);
    o.rotation.x = Math.PI / 2;
    return o;
  }
  function ball(p, x, y, z, r, m) {
    return make(p, new T.SphereGeometry(r, 20, 12), m, x, y, z);
  }
  function bar(p, a, b, r, m, r2 = r, n = 16) {
    let u = new V(...a),
      v = new V(...b),
      mid = u.clone().lerp(v, 0.5),
      d = v.sub(u);
    let mesh = make(p, new T.CylinderGeometry(r2, r, d.length(), n), m, ...mid.toArray());
    mesh.quaternion.setFromUnitVectors(new V(0, 1, 0), d.normalize());
    return mesh;
  }
  function roundBox(p, x, y, z, w, h, d, r, m) {
    if (!r) return make(p, new T.BoxGeometry(w, h, d), m, x, y, z);
    r = Math.min(w * 0.46, h * 0.46, d * 0.45, r);
    const geo = new T.BoxGeometry(w, h, d, 4, 4, 4),
      a = geo.attributes.position,
      b = geo.attributes.normal;
    const outer = new V(w * 0.5 - r, h * 0.5 - r, d * 0.5 - r),
      inner = outer.clone().negate();
    for (let i = 0; i < a.count; i++) {
      let q = new V().fromBufferAttribute(a, i),
        k = q.clone().clamp(inner, outer),
        n = q.sub(k).normalize();
      q = k.addScaledVector(n, r);
      a.setXYZ(i, q.x, q.y, q.z);
      b.setXYZ(i, n.x, n.y, n.z);
    }
    return make(p, geo, m, x, y, z);
  }
  function tube(p, points, r, m, closed = false) {
    let path = new T.CatmullRomCurve3(
      points.map((q) => new V(...q)),
      closed,
    );
    return make(p, new T.TubeGeometry(path, Math.max(22, points.length * 3), r, 7, closed), m);
  }
  function svgTexture(w, h, draw) {
    const cv = document.createElement('canvas');
    cv.width = w;
    cv.height = h;
    draw(cv.getContext('2d', { willReadFrequently: true }), w, h);
    const map = new T.CanvasTexture(cv);
    map.colorSpace = T.SRGBColorSpace;
    map.anisotropy = 2;
    return map;
  }
  function stencil(p, text, x, y, z, w, h, color, rx = 0, rz = 0) {
    let map = svgTexture(512, 96, (c) => {
      c.fillStyle = color;
      c.textAlign = 'center';
      c.font = 'bold 66px Arial';
      c.fillText(text, 256, 71, 502);
    });
    let o = make(
      p,
      new T.PlaneGeometry(w, h),
      new T.MeshBasicMaterial({ map, transparent: true, depthWrite: false, side: T.DoubleSide }),
      x,
      y,
      z,
    );
    o.castShadow = false;
    o.rotation.set(rx, 0, rz);
    return o;
  }
  function ring(p, x, y, z, r, t, m) {
    return make(p, new T.TorusGeometry(r, t, 8, 56), m, x, y, z);
  }
  // A dark, calibrated stage with a shadow-catching grid.
  const grid = svgTexture(1024, 1024, (c, w, h) => {
    c.fillStyle = '#202d39';
    c.fillRect(0, 0, w, h);
    for (let i = 0; i < 20; i++) {
      c.fillStyle = i % 5 ? '#293846' : '#344452';
      c.fillRect((i * w) / 20, 0, 1.5, h);
      c.fillRect(0, (i * w) / 20, w, 1.5);
    }
    for (let x = 0; x < 20; x += 5)
      for (let y = 0; y < 20; y += 5) {
        c.fillStyle = '#647684';
        c.fillRect((w * x) / 20 - 6, (h * y) / 20 - 1, 12, 2);
        c.fillRect((w * x) / 20 - 1, (h * y) / 20 - 6, 2, 12);
      }
  });
  grid.wrapS = grid.wrapT = T.RepeatWrapping;
  grid.repeat.set(8, 8);
  make(scene, new T.PlaneGeometry(8, 8), mat(0xffffff, 0.1, 0.76, { map: grid })).castShadow = false;
  scene.fog = new T.FogExp2(0x10202d, 0.164);
  const shadow = svgTexture(128, 128, (c, w, h) => {
    let g = c.createRadialGradient(64, 64, 0, 64, 64, 64);
    g.addColorStop(0, 'rgba(0,0,0,1)');
    g.addColorStop(0.52, 'rgba(0,0,0,.56)');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    c.fillStyle = g;
    c.fillRect(0, 0, w, h);
  });
  function ao(p, x, y, z, w, h, opacity = 0.84) {
    const o = make(
      p,
      new T.PlaneGeometry(w, h),
      new T.MeshBasicMaterial({ map: shadow, transparent: true, depthWrite: false, opacity }),
      x,
      y,
      z,
    );
    o.castShadow = false;
    o.receiveShadow = false;
  }
  ao(scene, -0.53, 0.255, 0.00025, 0.48, 0.44);
  ao(scene, 0, -0.025, 0.0004, 0.45, 0.91);
  const base = group(scene, -0.53, 0.255, 0);
  roundBox(base, 0, 0, 0.014, 0.244, 0.224, 0.028, 0.012, ink);
  for (let x of [-1, 1])
    for (let y of [-1, 1]) {
      cyl(base, x * 0.093, y * 0.082, 0.031, 0.009, 0.007, metal);
      cyl(base, x * 0.093, y * 0.082, 0.035, 0.004, 0.001, ink, 0.004, 6);
    }
  cyl(base, 0, 0, 0.052, 0.103, 0.047, metal, 0.084);
  cyl(base, 0, 0, 0.085, 0.085, 0.035, black, 0.08);
  cyl(base, 0, 0, 0.107, 0.08, 0.009, warm);
  cyl(base, 0, 0, 0.189, 0.081, 0.157, white, 0.071);
  cyl(base, 0, 0, 0.264, 0.071, 0.012, metal);
  cyl(base, 0, 0, 0.282, 0.069, 0.027, ink);
  cyl(base, 0, 0, 0.299, 0.07, 0.007, led);
  cyl(base, 0, 0, 0.313, 0.07, 0.021, black);
  roundBox(base, 0, -0.075, 0.19, 0.067, 0.012, 0.081, 0.005, ink);
  stencil(base, 'M  /  01', 0, -0.0812, 0.2, 0.057, 0.018, '#F0FBFF', Math.PI / 2);
  for (let i = 0; i < 3; i++)
    roundBox(base, (i - 1) * 0.013, -0.082, 0.18, 0.008, 0.002, 0.003, 0.0004, i === 0 ? led : metal);
  const upper = group(base, 0, 0, 0.34),
    lower = group(upper, 0.3, 0, 0.06),
    wrist = group(lower, 0.3, 0, 0),
    car = group(wrist);
  function link(p, scale, style) {
    const s = scale;
    roundBox(p, 0.15, 0, -0.009, 0.302, 0.092 * s, 0.053 * s, 0.017, ink);
    roundBox(p, 0.15, 0, 0.012, 0.302, 0.098 * s, 0.067 * s, 0.019, white);
    roundBox(p, 0.15, 0, 0.044 * s, 0.208, 0.058 * s, 0.009, 0.004, metal);
    roundBox(p, 0.15, 0, 0.047 * s, 0.2, 0.052 * s, 0.007, 0.003, white);
    roundBox(p, 0.12, -0.049 * s, 0.014, 0.073, 0.0025, 0.018, 0.001, ink);
    stencil(p, 'M O N O', 0.12, -0.051 * s, 0.014, 0.062, 0.014, '#f1fbff', Math.PI / 2);
    for (let i = 0; i < 4; i++)
      roundBox(p, 0.209 + 0.008 * i, -0.049 * s, 0.011, 0.0035, 0.003, 0.022, 0.001, style);
    for (let i of [0.04, 0.245])
      for (let y of [-1, 1]) cyl(p, i, 0.032 * y * s, 0.046 * s, 0.0038, 0.003, ink);
    for (let x of [0, 0.3]) {
      cyl(p, x, 0, 0.003, 0.059 * s, 0.08 * s, white);
      cyl(p, x, 0, 0.04 * s, 0.052 * s, 0.008, metal);
      cyl(p, x, 0, 0.048 * s, 0.046 * s, 0.014, ink);
      cyl(p, x, 0, 0.055 * s, 0.037 * s, 0.005, style);
      cyl(p, x, 0, 0.06 * s, 0.03 * s, 0.009, black);
      ring(p, x, 0, 0.065 * s, 0.018 * s, 0.0019, metal);
      for (let k = 0; k < 6; k++)
        cyl(
          p,
          x + 0.024 * s * Math.sin((k * Math.PI) / 3),
          0.024 * s * Math.cos((k * Math.PI) / 3),
          0.065 * s,
          0.0022,
          0.002,
          metal,
          0.0022,
          6,
        );
    }
  }
  link(upper, 1, warm);
  link(lower, 0.84, led);
  cyl(lower, 0, 0, -0.038, 0.059, 0.029, ink);
  cyl(lower, 0, 0, -0.03, 0.06, 0.008, warm);
  // End effector. Two rails guide an independent vertical force axis.
  cyl(wrist, 0, 0, -0.042, 0.046, 0.053, ink);
  cyl(wrist, 0, 0, -0.065, 0.0465, 0.011, warm);
  cyl(wrist, 0, 0, -0.084, 0.038, 0.03, white, 0.041);
  for (let x of [-0.018, 0.018]) cyl(car, x, 0, -0.122, 0.0058, 0.093, metal);
  cyl(car, 0, 0, -0.117, 0.01, 0.097, black);
  roundBox(car, 0, 0, -0.163, 0.066, 0.049, 0.036, 0.008, ink);
  roundBox(car, 0, 0, -0.157, 0.069, 0.051, 0.016, 0.005, white);
  for (let y of [-0.012, 0.012]) roundBox(car, 0, y, -0.184, 0.044, 0.009, 0.039, 0.004, warm);
  roundBox(car, 0, 0, -0.193, 0.048, 0.018, 0.029, 0.004, black);
  for (let side of [-1, 1])
    bar(car, [-0.006, 0.0095 * side, -0.195], [-0.006, 0.012 * side, -0.195], 0.004, white);
  // Bow hair is a straight physical capsule; the wood is cambered.
  tube(
    car,
    [
      [0, 0, -0.185],
      [0.16, 0, -0.19],
      [0.36, 0, -0.194],
      [0.57, 0, -0.19],
      [0.642, 0, -0.189],
      [0.65, 0, -0.192],
    ],
    0.0042,
    edge,
  );
  bar(car, [0.019, 0, -0.186], [0.066, 0, -0.187], 0.005, metal);
  bar(car, [-0.035, 0, -0.185], [0.006, 0, -0.185], 0.006, metal);
  for (let i = 0; i < 5; i++)
    bar(car, [0.027 + i * 0.007, 0, -0.186], [0.03 + i * 0.007, 0, -0.186], 0.0056, bronze);
  roundBox(car, 0.642, 0, -0.198, 0.015, 0.01, 0.022, 0.003, edge);
  roundBox(car, 0.642, 0, -0.208, 0.015, 0.011, 0.003, 0.001, white);
  roundBox(car, 0.329, 0, -0.20812, 0.626, 0.007, 0.00264, 0.0008, mat(0xffe7b3, 0.12, 0.34));
  for (let x of [0.018, 0.638]) roundBox(car, x, 0, -0.204, 0.007, 0.01, 0.011, 0.001, bronze);
  // Original single-string violin shell with layered outline, purfling and cutouts.
  const deck = group(scene);
  roundBox(deck, 0, 0.009, 0.015, 0.265, 0.626, 0.029, 0.012, black);
  roundBox(deck, 0, 0.009, 0.032, 0.259, 0.615, 0.01, 0.004, metal);
  roundBox(deck, 0, 0.009, 0.039, 0.252, 0.608, 0.009, 0.004, ink);
  for (let y of [-0.26, 0.019, 0.22])
    for (let x of [-0.11, 0.11]) {
      cyl(deck, x, y, 0.045, 0.005, 0.003, metal);
      cyl(deck, x, y, 0.047, 0.002, 0.002, black, 0.002, 6);
    }
  for (let i = 0; i < 23; i++)
    roundBox(
      deck,
      0.116,
      -0.223 + i * 0.021,
      0.044,
      0.006 + (i % 5 == 0 ? 0.009 : 0),
      0.0008,
      0.0006,
      0,
      metal,
    );
  for (let y of [-0.225, 0.04]) roundBox(deck, 0, y, 0.055, 0.105, 0.029, 0.025, 0.006, metal);
  const grain = svgTexture(512, 1024, (c, w, h) => {
    let g = c.createLinearGradient(0, 0, w, 0);
    for (let [f, col] of [
      [0, '#622610'],
      [0.16, '#a74814'],
      [0.41, '#da7625'],
      [0.59, '#eb9838'],
      [0.85, '#a64313'],
      [1, '#692413'],
    ])
      g.addColorStop(f, col);
    c.fillStyle = g;
    c.fillRect(0, 0, w, h);
    for (let i = 0; i < 480; i++) {
      c.beginPath();
      c.strokeStyle = 'rgba(64,14,0,' + (0.08 + 0.12 * Math.sin(i * 357) ** 4) + ')';
      for (let y = 0; y <= h; y += 12)
        c.lineTo((i * w) / 480 + 1.2 * Math.sin(y / 85 + i / 166) + 0.65 * Math.cos(i * 76), y);
      c.stroke();
    }
    for (let i = 0; i < 122; i++) {
      c.strokeStyle = 'rgba(255,226,132,0.058)';
      c.lineWidth = 4;
      c.beginPath();
      for (let j = 0; j < w; j += 4) c.lineTo(j, 8.5 * i + 5 * Math.sin(j * 0.04 + i));
      c.stroke();
    }
  });
  const maple = mat(0xffffff, 0.04, 0.34, { map: grain }),
    mapleEdge = mat(0xc06628, 0.17, 0.28);
  const side = [
    [0, 0.093],
    [0.049, 0.085],
    [0.073, 0.061],
    [0.079, 0.032],
    [0.072, 0.006],
    [0.077, -0.012],
    [0.061, -0.016],
    [0.049, -0.041],
    [0.052, -0.066],
    [0.068, -0.078],
    [0.089, -0.076],
    [0.082, -0.093],
    [0.098, -0.124],
    [0.105, -0.156],
    [0.103, -0.184],
    [0.09, -0.211],
    [0.059, -0.237],
    [0, -0.248],
  ];
  const line = side.concat(
    side
      .slice(1, -1)
      .reverse()
      .map(([x, y]) => [-x, y]),
  );
  const outline = new T.CatmullRomCurve3(
    line.map(([x, y]) => new V(x, y, 0)),
    true,
  )
    .getPoints(154)
    .slice(0, -1);
  function plate(z, h, m, s = 1) {
    const pts = outline.map((q) => new T.Vector2(q.x * s, (q.y + 0.079) * s - 0.079));
    const geo = new T.ExtrudeGeometry(new T.Shape(pts), {
      depth: h,
      bevelThickness: 0.002,
      bevelSize: 0.0016,
      bevelSegments: 3,
      steps: 1,
    });
    const uv = geo.attributes.uv,
      pos = geo.attributes.position;
    for (let i = 0; i < pos.count; i++) uv.setXY(i, 0.5 + pos.getX(i) / 0.223, (pos.getY(i) + 0.25) / 0.35);
    return make(deck, geo, m, 0, 0, z);
  }
  plate(0.067, 0.005, mapleEdge);
  plate(0.072, 0.033, edge, 0.971);
  plate(0.106, 0.007, maple);
  for (let s of [0.932, 0.952]) {
    tube(
      deck,
      outline.filter((_, i) => !(i % 2)).map((q) => [q.x * s, (q.y + 0.079) * s - 0.079, 0.11515]),
      0.00079,
      ink,
      true,
    );
  }
  const ebony = mat(0x241d1a, 0.1, 0.36);
  for (let side of [-1, 1]) {
    let pts = [
      [0.033, -0.095],
      [0.041, -0.096],
      [0.043, -0.109],
      [0.049, -0.132],
      [0.056, -0.149],
      [0.059, -0.158],
      [0.052, -0.16],
    ].map(([x, y]) => [side * x, y, 0.1159]);
    tube(deck, pts, 0.0021, ebony);
    for (let i of [0, 6]) cyl(deck, ...pts[i], 0.004, 0.0019, ebony);
  }
  // Neck, tuning scroll and one peg.
  roundBox(deck, 0, 0.14, 0.138, 0.034, 0.19, 0.028, 0.009, mapleEdge);
  roundBox(deck, 0, 0.12, 0.16, 0.045, 0.187, 0.015, 0.006, ebony);
  roundBox(deck, 0, 0.205, 0.177, 0.033, 0.009, 0.024, 0.002, black);
  roundBox(deck, 0, 0.237, 0.152, 0.032, 0.063, 0.033, 0.007, edge);
  bar(deck, [-0.03, 0.232, 0.153], [0.04, 0.232, 0.153], 0.005, black);
  ball(deck, 0.042, 0.232, 0.153, 0.013, ebony).scale.set(0.57, 1, 1);
  for (let i = 0; i < 3; i++)
    bar(
      deck,
      [-0.019 + i * 0.003, 0.268, 0.157],
      [0.019 - i * 0.003, 0.268, 0.157],
      0.021 - i * 0.004,
      i == 0 ? edge : mapleEdge,
    );
  // Tapered tailpiece and bridge.
  roundBox(deck, 0, -0.217, 0.138, 0.034, 0.06, 0.012, 0.005, ebony);
  bar(deck, [0, -0.188, 0.145], [0, -0.125, 0.19], 0.0008, metal);
  for (let x of [-0.022, 0.022]) {
    roundBox(deck, x, -0.125, 0.119, 0.023, 0.011, 0.008, 0.002, bronze);
    bar(deck, [x, -0.125, 0.122], [x * 0.6, -0.125, 0.164], 0.006, bronze, 0.008);
  }
  roundBox(deck, 0, -0.125, 0.168, 0.063, 0.006, 0.018, 0.002, bronze);
  roundBox(deck, 0, -0.125, 0.183, 0.041, 0.007, 0.0125, 0.002, mat(0xf0c27a));
  for (let x of [-0.015, 0, 0.015]) bar(deck, [x, -0.129, 0.167], [x, -0.121, 0.167], 0.0037, edge);
  bar(deck, [0, 0.205, 0.19], [0, 0.232, 0.159], 0.00076, metal);
  const wire = bar(
    deck,
    [0, -0.125, 0.19],
    [0, 0.205, 0.19],
    0.00056,
    mat(0xffe6ad, 0.15, 0.3, { emissive: 0x766039 }),
  );
  const marker = group(scene);
  const high = ring(marker, 0, 0, 0.002, 0.012, 0.0014, led);
  high.castShadow = false;
  const halo = ring(marker, 0, 0, 0.002, 0.018, 0.00055, led);
  halo.castShadow = false;
  const pathmat = mat(0x53dfc6, 0.15, 0.4, { emissive: 0x167968 });
  for (let j = -6; j <= 6; j++)
    roundBox(scene, 0.096 * j, -0.344, 0.00045, 0.001, j % 2 === 0 ? 0.021 : 0.011, 0.0004, 0, metal);
  roundBox(scene, -0.1, -0.344, 0.0004, 1.04, 0.001, 0.0005, 0, metal);
  const hemi = new T.HemisphereLight(0xd6e6fe, 0xb1b2b2, 1.38);
  hemi.position.set(0, 0, 1);
  scene.add(hemi);
  const key = set(scene, new T.DirectionalLight(0xffedcf, 2.36), 0.1, -1.2, 2.6);
  key.castShadow = true;
  Object.assign(key.shadow.camera, { left: -1.02, right: 1, top: 1, bottom: -1, near: 0.25, far: 5 });
  key.shadow.mapSize.set(1024, 1024);
  key.shadow.bias = -0.00012;
  key.shadow.normalBias = 0.00055;
  set(scene, new T.DirectionalLight(0xa8c5ff, 1.43), -1.5, 0.4, 1.05);
  set(scene, new T.DirectionalLight(0xffc987, 0.85), 0.23, 1.5, 0.7);
  const poses = [
    [0.32, 0.56, 1.675, -0.173, 0.007, 0.193],
    [0.02, 1.548, 1.61, -0.15, 0.012, 0.157],
    [0.84, 0.38, 0.53, 0, -0.066, 0.18],
  ];
  let view = poses[0].slice(),
    wid = 0,
    hei = 0;
  function render(q, n, y, offset = 0, dx = 0) {
    const width = Math.round(canvas.clientWidth),
      height = Math.round(canvas.clientHeight);
    if (width < 2 || height < 2) return;
    if (wid !== width || hei !== height) {
      wid = width;
      hei = height;
      renderer.setPixelRatio(Math.min(1.7, window.devicePixelRatio));
      renderer.setSize(wid, hei, false);
      cam.aspect = wid / hei;
      cam.updateProjectionMatrix();
    }
    upper.rotation.z = q[0];
    lower.rotation.z = q[1];
    wrist.rotation.z = q[2];
    car.position.z = q[3];
    marker.position.set(0, y - 0.125, 0.192 + offset);
    marker.visible = n > 0.002;
    halo.scale.setScalar(1 + Math.min(0.7, n * 0.35));
    wire.position.z = 0.19 + offset;
    let [az, el, span, x, yy, z] = view;
    az += dx;
    const radius = span / (2 * Math.tan((Math.PI * cam.fov) / 360) * Math.min(cam.aspect, 2.1));
    cam.position.set(
      x + Math.sin(az) * Math.cos(el) * radius,
      yy - Math.cos(az) * Math.cos(el) * radius,
      z + Math.sin(el) * radius,
    );
    cam.lookAt(x, yy, z);
    renderer.render(scene, cam);
  }
  let start, prev;
  canvas.onpointerdown = (e) => {
    canvas.setPointerCapture(e.pointerId);
    start = [e.clientX, e.clientY];
    prev = view.slice();
  };
  canvas.onpointermove = (e) => {
    if (start) {
      view[0] = prev[0] - (e.clientX - start[0]) * 0.006;
      view[1] = Math.max(0.07, Math.min(1.56, prev[1] + (e.clientY - start[1]) * 0.006));
      window.repaint?.();
    }
  };
  canvas.onpointerup = canvas.onpointercancel = () => {
    start = null;
  };
  canvas.onwheel = (e) => {
    e.preventDefault();
    view[2] = Math.max(0.27, Math.min(2.6, view[2] * Math.exp(e.deltaY * 0.001)));
    window.repaint?.();
  };
  return {
    render,
    camera: (i) => {
      view = poses[i].slice();
    },
  };
}
