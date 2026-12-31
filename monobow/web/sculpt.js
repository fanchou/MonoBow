// Studio scale: one unit is about a millimetre on this tabletop model.
// Rigid parts are merged once per articulated link by compileStudio().
function sculpt(melody = false, physical = false, four = false) {
  const T = THREE,
    pi = Math.PI,
    h = pi / 2,
    tau = pi * 2,
    V = (...a) => new T.Vector3(...a),
    Y = V(0, 1, 0);
  const W = 0xf2f1f0,
    B = 0x181b22,
    K = 0x090c11,
    S = 0xadb0b4,
    G = 0xf3a713,
    D = 0x292f3a,
    Iv = 0xedebea,
    brass = 0xc98c39,
    brown = 0x622b16,
    ebony = 0x241a19;
  const scene = new T.Scene(),
    axis = (a, b) => V(...b).sub(V(...a));
  function link(p, x = 0, y = 0, z = 0, move = false) {
    const a = new T.Group();
    a.position.set(x, y, z);
    p.add(a);
    a.userData.link = move;
    return a;
  }
  const joint = (p, ...xyz) => link(p, ...xyz, true);
  function shape(p, geo, c, x = 0, y = 0, z = 0, style = 0) {
    let a = link(p, x, y, z);
    a.userData.part = { geo, c, style };
    return a;
  }
  const cache = new Map();
  function cached(k, build) {
    if (!cache.has(k)) cache.set(k, build());
    return cache.get(k);
  }
  function ball(p, x, y, z, r, c, b = r, d = r, style = 0) {
    let a = shape(
      p,
      cached("o", () => new T.SphereGeometry(1, 24, 14)),
      c,
      x,
      y,
      z,
      style,
    );
    a.scale.set(r, b, d);
    return a;
  }
  function box(p, x, y, z, w, l, d, r, c, style = 0) {
    r = Math.min(r, w * 0.4999, l * 0.4999, d * 0.4999);
    return shape(
      p,
      cached([w, l, d, r].join("/"), () => {
        let n = r > 0 ? 7 : 1,
          g = new T.BoxGeometry(w, l, d, n, n, n);
        if (!r) return g;
        let a = g.attributes.position,
          b = g.attributes.normal;
        for (let i = 0; i < a.count; i++) {
          let u = V().fromBufferAttribute(a, i),
            v = u.clone();
          ["x", "y", "z"].forEach((k, j) => {
            const t = [w, l, d][j] / 2,
              m = Math.round((u[k] / t + 1) * 3.5);
            u[k] =
              Math.sign(u[k]) * (t - r) +
              r * ((m < 4 ? m : m - 4) / 3 - (m < 4 ? 1 : 0));
            v[k] = Math.sign(u[k]) * (t - r);
          });
          let f = u.sub(v).normalize();
          v.addScaledVector(f, r);
          a.setXYZ(i, ...v);
          b.setXYZ(i, ...f);
        }
        return g;
      }),
      c,
      x,
      y,
      z,
      style,
    );
  }
  function cyl(p, x, y, z, r, l, c, dir = "y", top = r, n = 32, style = 0) {
    let o = shape(
      p,
      cached(
        "c" + [r, top, l, n].join(),
        () => new T.CylinderGeometry(top, r, l, n),
      ),
      c,
      x,
      y,
      z,
      style,
    );
    if (dir === "z") o.rotation.x = h;
    if (dir === "x") o.rotation.z = -h;
    return o;
  }
  function ring(p, x, y, z, r, f, c, dir = "y", n = 40) {
    if (c === undefined || f <= 0 || f >= r) throw Error("invalid trim ring");
    let a = shape(
      p,
      cached("t" + [r, f, n].join(), () => new T.TorusGeometry(r, f, 7, n)),
      c,
      x,
      y,
      z,
    );
    if (dir === "y") a.rotation.x = h;
    if (dir === "x") a.rotation.y = h;
    return a;
  }
  function between(o, a, b) {
    let v = axis(a, b);
    o.position.copy(V(...a).lerp(V(...b), 0.5));
    o.quaternion.setFromUnitVectors(Y, v.normalize());
    return o;
  }
  function rod(p, a, b, r, c, top = r, n = 14) {
    return between(
      cyl(p, 0, 0, 0, r, axis(a, b).length(), c, "y", top, n),
      a,
      b,
    );
  }
  function wire(p, pts, r, c, n = 20) {
    let line = new T.CatmullRomCurve3(pts.map((a) => V(...a)));
    return shape(p, new T.TubeGeometry(line, n, r, 8, false), c);
  }
  function plate(p, s, z, d, b, c, style = 0) {
    let g = new T.ExtrudeGeometry(s, {
      depth: d,
      bevelEnabled: b > 0,
      bevelThickness: b,
      bevelSize: b,
      bevelSegments: 4,
      curveSegments: 12,
    });
    return shape(p, g, c, 0, 0, z, style);
  }
  function bolt(p, x, y, z, r = 1.5) {
    cyl(p, x, y, z, r, 0.8, S, "z", r, 12);
    cyl(p, x, y, z + 0.47, r * 0.56, 0.32, K, "z", r * 0.56, 6);
  }
  function servo(p, x, y, z, r, dir = "z", stripe = false) {
    let a = link(p, x, y, z);
    if (dir === "x") a.rotation.y = h;
    if (dir === "-x") a.rotation.y = -h;
    cyl(a, 0, 0, 0, r, r * 0.62, K, "z");
    cyl(a, 0, 0, 0.34 * r, 0.97 * r, r * 0.22, W, "z");
    cyl(a, 0, 0, 0.46 * r, 0.84 * r, r * 0.13, D, "z");
    cyl(a, 0, 0, 0.535 * r, 0.78 * r, r * 0.05, K, "z");
    ring(a, 0, 0, 0.56 * r, 0.38 * r, 0.68, S, "z");
    cyl(a, 0, 0, 0.575 * r, 0.32 * r, 0.048 * r, dir == "z" ? D : B, "z");
    if (stripe) box(a, 0, r * 0.61, r * 0.58, 1.65, r * 0.28, 0.45, 0.2, G);
    for (let i = 0; i < 6; i++)
      bolt(
        a,
        0.68 * r * Math.sin((i * tau) / 6),
        0.68 * r * Math.cos((i * tau) / 6),
        0.59 * r,
        r * 0.057,
      );
    return a;
  }
  const root = joint(scene, 0, 0, 0);
  function plinth(x, z, r, side) {
    let a = link(root, x, 0, z);
    a.rotation.y = side ? 0.07 : -0.076;
    const f = r * 1.26;
    box(a, 0, 4.9, 0, 2 * f, 6, 1.95 * f, 2, B);
    box(a, 0, 8, 0, 2 * f - 3, 1.5, 1.95 * f - 3, 0.65, D);
    for (let i of [-1, 0, 1])
      for (let j of [-1, 0, 1])
        if (i || j) {
          let b = link(a, i * (f - 7), 8.5, j * (f - 9));
          cyl(b, 0, 0, 0, 4.2, 1, K);
          cyl(b, 0, 1, 0, 3.5, 2, S, "y", 3.5, 6);
          cyl(b, 0, 2.1, 0, 1.64, 0.3, K, "y", 1.64, 6);
          if (i * j) cyl(b, 0, -7, 0, 6, 3, K);
        }
    let mid = side ? 39 : 31;
    for (let [y, r1, r2, len, col] of [
      [11, r, r, 6, Iv],
      [17, r, 0.9 * r, 7, W],
      [21, 0.9 * r, 0.87 * r, 3, W],
      [mid, 0.866 * r, 0.81 * r, 2 * (mid - 22), W],
      [2 * mid - 20, 0.82 * r, 0.84 * r, 5, Iv],
      [2 * mid - 16, 0.81 * r, 0.84 * r, 5, K],
      [2 * mid - 11, 0.86 * r, 0.86 * r, 5, D],
      [2 * mid - 8, 0.86 * r, 0.86 * r, 1.7, side ? brown : G],
      [2 * mid - 5, 0.84 * r, 0.84 * r, 4, B],
      [2 * mid - 1, 0.74 * r, 0.74 * r, 5, S],
    ])
      cyl(a, 0, y, 0, r1, len, col, "y", r2, 64);
    const n = side ? 30 : 60;
    for (let i = 0; i < n; i++) {
      let b = link(a, 0, mid, 0);
      b.rotation.y = (tau * i) / n;
      box(
        b,
        0,
        0,
        0.844 * r,
        side ? 2.6 : 1.65,
        2 * (mid - 24),
        1,
        0.47,
        K,
      ).rotation.x = -0.08;
    }
    return a;
  }
  plinth(35, 0, 53, false).name = "pedestal";
  const pivot = joint(root, 35, 57, 0),
    body = link(pivot, 0, -57, 0);
  cyl(body, 0, 88, 0, 29, 56, D);
  for (let i = 0; i < 5; i++) {
    cyl(body, 0, 67 + 10 * i, 0, 34.8, 6, K);
    ring(body, 0, 70 + 10 * i, 0, 32, 2.9, D);
  }
  for (let i of [-1, 1]) box(body, i * 33, 87, -3, 8, 53, 20, 3, B);
  cyl(body, 0, 156, 0, 26, 158, B, "x");
  box(body, 0, 150, -6, 108, 85, 62, 25, W);
  function breast(k, c, z, b) {
    let s = new T.Shape();
    s.moveTo(-49, 26);
    s.lineTo(49, 26);
    s.quadraticCurveTo(69, 23, 53, -2);
    s.lineTo(32, -33);
    s.quadraticCurveTo(29, -39, 20, -39);
    s.lineTo(-20, -39);
    s.quadraticCurveTo(-29, -39, -32, -33);
    s.lineTo(-53, -2);
    s.quadraticCurveTo(-69, 23, -49, 26);
    let a = plate(body, s, z, 4, b, c);
    a.position.y = 155;
    a.scale.set(k, k, 1);
  }
  breast(1.04, W, 21, 8);
  breast(0.997, K, 34, 3);
  breast(0.976, Iv, 39, 2.25);
  for (let x of [-1, 1]) {
    bolt(body, 43 * x, 164, 45, 2.15);
    bolt(body, 27 * x, 130, 45, 1.65);
  }
  for (let i = -6; i <= 6; i++)
    box(body, i * 3.7, 129, 45, 1.86, 7.7, 1, 0.45, B).rotation.z = -0.32;
  // Inlaid 07 badge
  let badge = link(body, 0, 151, 45);
  badge.rotation.z = -0.047;
  let zero = ring(badge, -6, 0, 0, 5.1, 1.6, D, "z");
  zero.scale.x = 0.78;
  box(badge, 5.7, 5.3, 0, 10, 2.8, 1.2, 0.4, D);
  box(badge, 6, -0.65, 0, 3.1, 13, 1.2, 0.4, D).rotation.z = -0.46;
  box(body, 0, 190, 0, 50, 57, 36, 7, D);
  cyl(body, 0, 207, 0, 24, 67, K);
  for (let i = 0; i < 9; i++)
    cyl(body, 0, 183 + i * 5.85, 0, 26, 3.4, i === 1 ? G : D);
  const head = joint(body, 0, 278, 0);
  box(head, 0, 0, -6, 130, 79, 85, 27, W);
  let band = new T.Shape();
  band.moveTo(-42, 40);
  band.lineTo(42, 40);
  band.quadraticCurveTo(66, 40, 66, 16);
  band.lineTo(66, -16);
  band.quadraticCurveTo(66, -40, 42, -40);
  band.lineTo(-42, -40);
  band.quadraticCurveTo(-66, -40, -66, -16);
  band.lineTo(-66, 16);
  band.quadraticCurveTo(-66, 40, -42, 40);
  plate(head, band, -2, 8, 0.4, B);
  box(head, 0, -3, 16, 132, 74, 60, 21, W);
  box(head, 0, -4, 43, 117, 53, 15, 7, S);
  box(head, 0, -4, 47, 115, 51, 13, 6, K);
  box(head, 0, -4, 51, 108, 46, 7, 3.4, B);
  for (let i = -6; i <= 6; i++)
    box(head, 4 * i, 39.55, -12, 1.9, 0.8, 18, 0.38, K);
  for (let i of [-1, 1]) {
    servo(head, i * 59, -2, 5, 22, i > 0 ? "x" : "-x", true);
    for (let j of [-1, 1]) bolt(head, i * 50, -4 + j * 14, 54.9, 1.55);
    let a = link(head, i * 24, -5.5, 54);
    for (let [z, r, d, c] of [
      [1, 18, 2.7, K],
      [3, 16.7, 3, S],
      [5, 16, 4, D],
      [7, 14, 3, K],
      [9, 11.7, 2, 0x243749],
      [10, 9.7, 2, 0x070e1d],
    ])
      cyl(a, 0, 0, z, r, d, c, "z", r, 44);
    ring(a, 0, 0, 7, 15, 0.8, B, "z");
    ring(a, 0, 0, 10, 8.8, 0.58, 0x3b638c, "z");
    for (let k = 0; k < 32; k++) {
      let b = link(a, 0, 0, 5);
      b.rotation.z = (k * tau) / 32;
      box(b, 0, 16, 0, 1.05, 1.2, 3.4, 0.2, B);
    }
    ball(a, 0, 0, 10.5, 8.1, 0x071127, 8.1, 2.95, 3);
    ball(a, 0, 0, 12.5, 5.8, K, 5.8, 1.64, 3);
    ball(a, -3.55, 4.1, 13.8, 1.4, 0xcfeaff, 1.3, 0.45, 4);
    ball(a, 2.5, -3.5, 14, 1, 0x3f8ff1, 1, 0.56, 4);
  }
  for (let i = -1; i <= 1; i++) box(head, 0, i * 2.7 - 4, 55, 6, 1, 1, 0.3, D);
  box(head, 0, 26, 42, 19, 3.4, 4, 1.55, K);
  const led = joint(head, 0, 26, 44);
  box(led, 0, 0, 0, 13, 2.1, 1.7, 0.73, 0x11ffb0, 4);
  const red = joint(head, 0, 26, 44);
  box(red, 0, 0, 0, 13, 2.1, 1.7, 0.73, 0xff3028, 4);

  // Carved violin. X runs from the button toward the peg box.
  const violin = joint(body, 79, 215, 114);
  // Keep the anisotropic modelling transform off moving links.
  const shell = link(violin);
  shell.scale.y = 0.855;
  const outline = new T.Shape();
  outline.moveTo(-80, 0);
  for (const i of [1, -1]) {
    const pts = [
      [-80, 43, -53, 56, -31, 51],
      [-18, 49, -20, 42, -7, 44],
      [-14, 31, -4, 28, 9, 28],
      [18, 28, 24, 31, 21, 37],
      [29, 33, 31, 43, 50, 43],
      [79, 43, 81, 14, 81, 0],
    ];
    if (i === 1)
      for (const [a, b, c, d, x, y] of pts)
        outline.bezierCurveTo(a, b, c, d, x, y);
    else
      for (let k = pts.length - 1; k >= 0; k--) {
        let [a, b, c, d] = pts[k],
          [x, y] = k ? pts[k - 1].slice(-2) : [-80, 0];
        outline.bezierCurveTo(c, -d, a, -b, x, -y);
      }
  }
  function soundboard(z, k, d, r, c) {
    let a = plate(shell, outline, z, d, r, c, 1);
    a.scale.set(k, k, 1);
    return a;
  }
  soundboard(-16, 0.99, 2, 1.4, 0x813111);
  soundboard(-13, 0.966, 20, 1.6, 0x883314);
  soundboard(9, 0.998, 2, 1.35, 0xad4218);
  for (let [k, r, c] of [
    [0.995, 0.69, 0xf1ad53],
    [0.962, 0.8, 0x48180b],
    [0.945, 0.42, 0xe1a560],
  ]) {
    let path = outline.getPoints(12).map((a) => V(a.x * k, a.y * k, 12.12));
    shape(
      shell,
      new T.TubeGeometry(new T.CatmullRomCurve3(path, true), 156, r, 6, true),
      c,
    );
  }
  for (let i of [1, -1]) {
    let curve = new T.Shape();
    curve.moveTo(-24, 21);
    curve.bezierCurveTo(-17, 13, 4, 27, 11, 23);
    curve.bezierCurveTo(16, 20, 15, 17, 11, 16);
    curve.bezierCurveTo(16, 25, -15, 12, -24, 18);
    curve.lineTo(-24, 21);
    let f = plate(shell, curve, 12.45, 0.38, 0.05, 0x210b05);
    f.scale.y = i;
    cyl(shell, -24, i * 19.6, 12.9, 2.52, 0.5, 0x1c0802, "z");
    cyl(shell, 12, i * 17, 12.9, 2.34, 0.5, K, "z");
    rod(shell, [-4, i * 17, 13], [-6, i * 23, 13], 0.92, 0x210b05, 0.08);
  }
  // Ebony chin rest, feet, tailpiece, and fine tuners.
  for (let x of [-75, -59]) {
    rod(shell, [x, 23, -11], [x, 23, 21], 1.45, S);
    cyl(shell, x, 23, 0, 2.5, 16, B, "z");
  }
  ball(shell, -59, 29, 21, 24, 0x261f1a, 13.7, 5.8, 2).rotation.z = 0.36;
  cyl(shell, -82, 0, -2, 3.25, 6, K, "x");
  let tail = new T.Shape();
  tail.moveTo(-79, 3.9);
  tail.lineTo(-39, 10.5);
  tail.lineTo(-39, -10.5);
  tail.lineTo(-79, -3.9);
  tail.closePath();
  plate(shell, tail, 15, 3.2, 0.94, ebony, 2);
  box(shell, -39, 0, 18.6, 2, 21.5, 1.43, 0.6, brass);
  // A pierced bridge and its feet.
  for (let i of [-1, 1]) {
    box(violin, -6, 12 * i, 13.6, 4, 8, 2.75, 0.6, 0xf6cc8a);
    box(violin, -6, 12 * i, 17, 3, 4.5, 6, 0.86, 0xe3aa61);
  }
  let bridge = new T.Shape();
  bridge.moveTo(-14, 17);
  bridge.bezierCurveTo(-7, 21, 7, 21, 14, 17);
  bridge.lineTo(15, 23);
  bridge.quadraticCurveTo(0, 27, -15, 23);
  bridge.closePath();
  for (let y of [-8, 0, 8]) {
    let hole = new T.Path();
    hole.absellipse(y, 21.55, 1.94, 1.29, 0, tau);
    bridge.holes.push(hole);
  }
  let bd = plate(violin, bridge, -1.22, 2.44, 0.28, 0xecc086);
  bd.rotation.set(h, 0, h, "ZXY");
  bd.position.x = -6;
  // neck, ebony fingerboard and scroll
  box(violin, 119, 0, 6, 107, 18, 17, 7, 0x9a451e, 1);
  let fb = new T.Shape();
  fb.moveTo(34, 12.9);
  fb.lineTo(149, 7.5);
  fb.lineTo(149, -7.5);
  fb.lineTo(34, -12.9);
  fb.closePath();
  plate(violin, fb, 14.6, 6, 0.87, 0x271d19, 2);
  box(violin, 148, 0, 20, 3.3, 16.8, 4.2, 0.61, K);
  box(violin, 167, 0, 10, 42, 17, 13, 4.3, 0xa44118, 1);
  box(violin, 167, 0, 16, 36, 13, 5, 2, 0x3a160b);
  for (let i of [-1, 1]) {
    box(violin, 168, i * 8.25, 14.6, 39, 2.92, 8, 1.31, 0xb84e23, 1);
    let a = link(violin, 189, i * 8.1, 10);
    cyl(a, 0, 0, 0, 10, 6, 0xa1411a, "y", 10, 36, 1);
    for (let j = 0; j < 3; j++)
      cyl(
        a,
        -j * 0.56,
        i * (3 + j * 1.65),
        j * 0.5,
        8 - j * 2.28,
        1.8,
        0xb1491b,
        "y",
        8 - j * 2.28,
        30,
        1,
      );
  }
  cyl(violin, 190, 0, 11, 9.9, 15, 0xab4216, "y", 10.3, 40, 1);
  let active;
  const spans = [],
    lines = [];
  for (let i = 0; i < 4; i++) {
    const string = link(violin);
    string.name = "string" + i;
    let off = i - 1.5,
      x = 153 + i * 8.35,
      j = i % 2 ? -1 : 1;
    cyl(violin, x, j * 4, 19, 1.85, 29, ebony);
    cyl(violin, x, j * 11.3, 19, 2.52, 2, brass);
    cyl(violin, x, j * 14.3, 19, 3.08, 2.3, K);
    ball(violin, x, 18 * j, 19, 5.8, ebony, 4.8, 3.64, 2);
    cyl(violin, x, 18 * j, 22.45, 0.97, 0.51, brass, "z");
    cyl(violin, -38.6, off * 5.7, 20, 1.65, 2.59, K, "z");
    cyl(violin, -38.6, off * 5.7, 21.32, 1.12, 1, brass, "z");
    let nodes = [
      [-39, off * 5.7, 21.9],
      [-6, off * 6.53, 25.58 - 0.38 * off * off],
      [148, off * 3.81, 22.45],
      [x, off * 3, 21],
    ];
    if (four) {
      const rise = (off * off * (154 / 0.33) * 0.01 ** 2) / 0.086;
      nodes[1] = [-6, (off * 154) / 33, 25.58 - rise];
      nodes[2] = [148, (off * 154) / 33, 22.45 - rise];
      lines.push(nodes.slice(1, 3).map((n) => V(...n)));
    }
    if (i === 1) active = nodes.slice(1, 3).map((n) => V(...n));
    for (let k = 0; k < 3; k++) {
      if (physical && (four || i === 1) && k === 1) {
        for (const label of ["toBridge", "toNut"]) {
          const span = joint(string, 0, 0, 0);
          span.name = label;
          cyl(span, 0, 0, 0, 0.267, 1, 0xf3d38e, "y", 0.267, 12);
          spans.push(span);
        }
        continue;
      }
      rod(
        string,
        nodes[k],
        nodes[k + 1],
        0.24 + i * 0.027,
        i == 1 ? 0xf3d38e : 0xe0d6cf,
        undefined,
        8,
      );
    }
  }
  // A tangent frame on the A string. The arch gives clearance to both neighbours.
  const contact = joint(violin, 0, 0, 0),
    bow = joint(contact, 0, -102, 0);
  if (four) active = [V(-6, 0, 25.58), V(148, 0, 22.45)];
  const along = active[1].clone().sub(active[0]).normalize();
  const normal = along
    .clone()
    .cross(V(0, 1, four ? 0 : 0.061))
    .normalize();
  const across = normal.clone().cross(along).normalize();
  const bowBasis = new T.Matrix4().makeBasis(along, across, normal);
  const stringRadius = 0.267,
    hairRadius = 0.53;

  contact.quaternion.setFromRotationMatrix(bowBasis);
  function placeBow(lift, distance = 0.055) {
    contact.position
      .copy(active[0])
      .lerp(active[1], distance / 0.33)
      .addScaledVector(normal, stringRadius + hairRadius + lift);
  }
  placeBow(0);
  wire(
    bow,
    [
      [0, -34, 9],
      [0, 0, 8.5],
      [-2.65, 74, 5.9],
      [-3.5, 213, 5],
      [-1.15, 280, 6],
      [0, 303, 7.9],
    ],
    1.88,
    0x73301a,
    48,
  );
  box(bow, 0, 299, 4, 4.42, 5.36, 10.8, 0.96, 0x672910);
  const hairs = link(bow);
  hairs.name = "hair";
  box(bow, 0, 296, 3, 4.1, 1, 8, 0.4, Iv);
  for (let i of [-1, 0, 1])
    rod(hairs, [i * 0.95, 13, 0], [i * 0.95, 296, 0], hairRadius, 0xf8deb2);
  box(bow, 0, 1, 4.3, 5.6, 27, 10.9, 1.2, K);
  for (let [y, r, l, c] of [
    [-31, 2.51, 12, S],
    [-26, 2.61, 1, K],
    [-11, 2.64, 19, K],
    [16, 2.76, 7, S],
    [24, 2.6, 8, B],
    [32, 2.35, 10, brass],
  ])
    cyl(bow, 0, y, 8.6, r, l, c);
  // Grip wraps around the frog. Leave the ribbon channel open.
  const fist = link(bow, -16, 0, 6);
  box(fist, -3, 0, 0, 26, 35, 23, 8, K);
  box(fist, -5, 0, 8, 24, 31, 13, 5, W);
  box(fist, -4, 0, 14.6, 2.4, 16, 0.6, 0.21, G);
  for (let i = 0; i < 4; i++) {
    const y = (i - 1.5) * 8.4;
    ball(fist, 6, y, 10.4, 4.05, B);
    box(fist, 13.7, y, 11.1, 16.2, 7.1, 7.7, 3.4, W);
    ball(fist, 21.5, y, 10.8, 3.92, K);
    box(fist, 22.7, y, 3.7, 7, 6.93, 13, 3, W);
  }
  box(fist, 8, 3, -10.6, 18, 9, 8, 3.73, W).rotation.z = 0.41;
  // Cradle the wooden neck with the thumb. On an open string no finger
  // may press the speaking length. Each fingertip rotates about a fixed hinge.
  const palm = four ? joint(violin, 114, -31, 3) : link(violin, 114, -31, 3);
  box(palm, 0, 0, 0, 48, 37, 29, 10.5, B);
  box(palm, 0, -1, -11, 42, 33, 19, 8, W);
  box(palm, 0, 18.48, 3, 37, 7, 8, 3.4, K);
  ball(palm, -10, 7, -10, 10, B);
  rod(palm, [-11, 0, -14], [-16, 31, -10.93], 5.4, W);
  ball(palm, -16, 31, -10.93, 5.3, K);
  const digits = [],
    plungers = [];
  // Stage II uses four narrow linear plungers. Each tip has a small
  // longitudinal slide, with a vertical actuator for pressing and releasing.
  const homes = [96, 109, 122, 134];
  // Map measured SI rail and skin coordinates onto the sloping instrument.
  const scale = 154 / 0.33;
  if (four) {
    for (const line of lines) {
      const deck = joint(violin, 0, 0, 0);
      deck.position.copy(line[1]).lerp(line[0], 0.32);
      deck.quaternion.setFromRotationMatrix(bowBasis);
      box(deck, 0, 0, -1.37, 98, 4.42, 1.412, 0.25, ebony);
    }
    // Open frame keeps both the slides and the pads in view.
    for (const y of [21.5, 40.5]) {
      box(palm, -2, y, 36.5, 62, 1.8, 1.7, 0.5, B);
      box(palm, -2, y, 37.4, 61, 0.7, 0.5, 0.17, brass);
    }
    for (const x of [-32, 28]) box(palm, x, 31, 36.5, 1.8, 20, 1.7, 0.42, B);
  } else if (physical) {
    const support = joint(violin, 0, 0, 0);
    support.position.copy(active[1]).lerp(active[0], 0.25);
    support.quaternion.setFromRotationMatrix(bowBasis);
    box(support, 0, 0, -1.37, 76, 3.7, 1.412, 0.25, ebony);
    box(violin, 110, -2.5, 35.7, 60, 2.9, 1.6, 0.65, K);
    box(violin, 110, -2.5, 36.5, 59, 1.6, 0.42, 0.18, brass);
  }
  function poseHand(sample, distance) {
    if (four) palm.position.x = 114 - scale * sample[25];
    let node = active[1].clone().lerp(active[0], 0.25),
      offset = 0;
    plungers.forEach(({ sled, tip, skin }, i) => {
      const j = 3 - i;
      const rail = sample[8 + j],
        plunge = sample[12 + j],
        squash = sample[16 + j];
      const p = active[1].clone().lerp(active[0], rail / 0.33);
      sled.position.set(p.x, four ? -sample[30] * scale : p.y, 0);
      if (four) sled.userData.guide.position.x = p.x;
      const depth = Math.max(0, sample[20 + j]);
      // During an exchange the nearer-to-bridge stop determines pitch.
      // Match the measured terminal instead of picking the harder press.
      const terminal = four && sample[1] > 0 && sample[0] > 0;
      if (terminal ? Math.abs(rail - sample[0]) < 0.002 : depth > offset) {
        offset = depth;
        node = p.clone();
        node.z -= depth * scale;
      }
      const h = 1.4 - 0.5 * scale * squash;
      tip.position.z = p.z + stringRadius + scale * (0.0026 - plunge) + 1.4;
      skin.position.z = scale * squash * 0.5;
      skin.scale.set(Math.sqrt(1.4 / h), Math.sqrt(1.4 / h), h / 1.4);
    });
    if (four) {
      const roll = sample[24];
      const pressed = 3 - Math.round(sample[32]);
      const center = active[0].clone().lerp(active[1], distance / 0.33);
      const lift = contact.position.z - center.z - stringRadius - hairRadius;
      let height = -Infinity;
      lines.forEach((line, i) => {
        const mid = line[1].clone().lerp(line[0], (148 - node.x) / 154);
        if (i === pressed) mid.z -= offset * scale;
        line.forEach((end, j) => {
          const segment = spans[2 * i + j],
            v = mid.clone().sub(end);
          segment.position.copy(end).lerp(mid, 0.5);
          segment.scale.y = v.length();
          segment.quaternion.setFromUnitVectors(Y, v.normalize());
        });
        const p = line[0].clone().lerp(mid, (distance * scale) / (mid.x + 6));
        height = Math.max(height, p.z - p.y * Math.tan(roll));
      });
      contact.quaternion.setFromRotationMatrix(bowBasis);
      contact.rotateX(roll);
      contact.position.z =
        height +
        (stringRadius + hairRadius) / Math.cos(roll) +
        Math.max(0, lift);
      return;
    }
    spans.forEach((span, j) => {
      span.position.copy(active[j]).lerp(node, 0.5);
      const v = node.clone().sub(active[j]);
      span.scale.y = v.length();
      span.quaternion.setFromUnitVectors(Y, v.normalize());
    });
    contact.position.z -= (offset * scale * distance) / ((node.x + 6) / scale);
  }
  function fingerStop(index, stop, press) {
    const target = active[1].clone().lerp(active[0], stop / 0.33);
    plungers.forEach(({ sled, tip }, j) => {
      const u = j === index ? press : 0;
      const x = homes[j] + u * (target.x - homes[j]);
      const point = active[0].clone().lerp(active[1], (x + 6) / 154);
      sled.position.set(x, point.y, 0);
      tip.position.z = point.z + stringRadius + 1.4 + (1 - u) * 5.4;
    });
  }
  for (let i = 0; i < 4; i++) {
    if (melody) {
      const x = four
        ? 34 - scale * [0.115, 0.083, 0.059, 0.033][i]
        : homes[i] - 114;
      ball(palm, x, 10, 13, 4.8, B);
      rod(palm, [x, 10, 13], [x, 14, 30], 3.6, W);
      box(palm, x, 20, 30, 6.5, 18, 5.8, 2.4, W);
      box(palm, x, 28.6, 30, 10, 4, 3, 1.3, K);
      const sled = joint(violin, 0, 0, 0),
        tip = joint(sled, 0, 0, 0);
      sled.name = "finger" + i;
      tip.name = "stop" + i;
      if (four) {
        const guide = joint(violin, 0, 0, 0);
        rod(guide, [0, -9.5, 38.5], [0, 9.5, 38.5], 0.8, S);
        for (const y of [-9.5, 9.5])
          box(guide, 0, y, 39.6, 4.4, 3.2, 2.8, 0.7, B);
        cyl(sled, 0, 0, 37.5, 1, 3.0, S, "z");
        box(sled, 0, 0, 38.65, 3.9, 4.3, 1.9, 0.45, D);
        box(sled, 0, 0, 39.65, 2.2, 2.5, 0.3, 0.12, 0x71ead3);
        sled.userData.guide = guide;
      }
      box(sled, 0, 0, 34, 5.2, 5.2, 6, 1.6, B);
      cyl(sled, 0, 0, 30.8, 2.2, 2, G, "z");
      rod(tip, [0, 0, 0], [0, 0, 8.7], 0.91, S);
      const skin = joint(tip, 0, 0, 0);
      skin.name = "skin" + i;
      ball(skin, 0, 0, 0, 1.4, physical ? 0xd6773a : K);
      plungers.push({ sled, tip, skin });
      continue;
    }
    const x = (i - 1.5) * 11.85;
    ball(palm, x, 10, 13, 5.32, B);
    rod(palm, [x, 10, 13], [x, 14.5, 25.7], 4.5, W);
    const a = joint(palm, x, 14.5, 25.7);
    a.name = "finger" + i;
    digits.push(a);
    ball(a, 0, 0, 0, 5, B);
    box(a, 0, 9, 1, 9.3, 17, 9.45, 4.26, W);
    ball(a, 0, 18, 1, 4.95, B);
    bolt(a, 0, 18, 5.6, 1.45);
    box(a, 0, 18, -1, 8.3, 7.8, 6, 2.94, W);
    ball(a, 0, 18, -1.25, 4, K);
  }
  // The two forearms track the instrument and frog. End bearings remain fixed size.
  function limb(p, l, r, reverse = false) {
    const a = joint(p, 0, 0, 0);
    cyl(a, 0, 0, 0, r * 0.81, l, B);
    cyl(a, 0, -l * 0.04, 0, r * 0.966, l * 0.59, W, "y", r, 32);
    for (let j of [-1, 1]) {
      cyl(a, 0, j * l * 0.334, 0, r * 0.88, l * 0.17, D);
      cyl(a, 0, j * l * 0.268, 0, r * 0.93, l * 0.026, K);
    }
    if (reverse)
      for (let j = -2; j <= 2; j++)
        box(a, j * r * 0.104, 4, r * 0.978, 1, 15, 0.71, 0.32, K).rotation.z =
          -0.31;
    wire(
      a,
      [
        [0, -l * 0.47, 0],
        [r * 1.06, -l * 0.27, 0],
        [r * 1.11, l * 0.27, 0],
        [0, l * 0.5, 0],
      ],
      1.71,
      K,
    );
    return Object.assign(
      (u, v) => {
        between(a, u, v);
        if (Math.abs(axis(u, v).length() - l) > 1e-5)
          throw Error("link length changed");
      },
      { link: a },
    );
  }
  function arm(sign) {
    let a = link(body, sign * 83, 161, 0);
    cyl(a, 0, 0, 0, 29, 38, W, "x");
    cyl(a, sign * 8, 0, 0, 29.4, 3.3, G, "x");
    servo(a, 20 * sign, 0, 0, 28, sign > 0 ? "x" : "-x", true);
    const L = sign < 0 ? (four ? 142 : 129) : 118,
      R = sign < 0 ? (four ? 157 : 145) : 116;
    const upper = limb(body, L, 18.8),
      lower = limb(body, R, 17.1, true),
      el = joint(body, 0, 0, 0),
      wr = joint(body, 0, 0, 0);
    const id = sign === -1 ? "bow" : "neck";
    a.name = id + "Shoulder";
    upper.link.name = id + "Upper";
    lower.link.name = id + "Fore";
    el.name = id + "Elbow";
    wr.name = id + "Wrist";
    ball(el, 0, 0, 0, 22, D);
    servo(el, sign * 9, 0, 12, 19.8, "z", true);
    ball(wr, 0, 0, 0, 17, D);
    cyl(wr, 0, 0, 0, 14, 21, S, "x");
    ball(wr, 0, 0, 7, 11, B);
    return (end, pole) => {
      const start = [sign * 83, 160, 8];
      const dir = axis(start, end),
        d = dir.length();
      if (d >= L + R || d <= Math.abs(L - R))
        throw Error("wrist unreachable: " + d);
      dir.normalize();
      const along = (L * L - R * R + d * d) / (2 * d);
      const ortho = axis(start, pole);
      ortho.addScaledVector(dir, -ortho.dot(dir)).normalize();
      const mid = V(...start)
        .addScaledVector(dir, along)
        .addScaledVector(ortho, Math.sqrt(L * L - along * along))
        .toArray();
      el.position.set(...mid);
      el.rotation.y = 0.78 * sign;
      el.rotation.z = sign * 0.35;
      wr.position.set(...end);
      upper(start, mid);
      lower(mid, end);
    };
  }
  const right = arm(-1),
    left = arm(1);
  function follow(s) {
    let u = body.worldToLocal(fist.localToWorld(V(-19, 0, -4))).toArray(),
      v = body.worldToLocal(palm.localToWorld(V(0, -9, -4))).toArray();
    right(u, [-104, 49, 72 + 5 * s]);
    left(v, [175, 80, 66]);
  }
  // Independent industrial arm with reinforced power cable and rotary wrist.
  let base = plinth(-384, 102, 38, true);
  box(base, 0, 83, -5, 63, 49, 49, 11, W);
  box(base, -31, 37, -2, 12, 21, 18, 3, K);
  wire(
    base,
    [
      [-33, 37, 1],
      [-58, 37, 0],
      [-74, 39, 0],
    ],
    3.6,
    K,
  );
  box(base, -83, 36, 0, 33, 16, 23, 3, K);
  box(base, -83, 44, 0, 19, 2.15, 12, 1, G);
  cyl(base, -41, 79, -10, 9, 31, S);
  for (let j = 0; j < 8; j++) cyl(base, -41, 65 + j * 3.8, -10, 10.7, 1.95, K);
  let shoulder = link(root, -384, 100, 102);
  box(shoulder, 0, 1, 4, 63, 64, 55, 15.5, W);
  box(shoulder, 0, -6, 32, 43, 53, 4, 2, B);
  const lever = joint(shoulder, 0, 0, 0);
  box(lever, 0, 59, 0, 43, 143, 32, 14.9, W);
  box(lever, 0, 68, 16, 19.5, 86, 5, 2.2, K);
  for (let i of [-1, 1]) {
    wire(
      lever,
      [
        [0, 0, 0],
        [i * 23, 26, 0],
        [i * 24, 112, 0],
        [0, 131, 0],
      ],
      1.92,
      B,
    );
    for (let y of [34, 63, 94, 115])
      box(lever, i * 21.5, y, 0, 9.1, 4.2, 7.4, 1, S);
  }
  servo(shoulder, 0, 5, 37, 26.1);
  const elbow = joint(lever, 0, 127, 0);
  box(elbow, 10, 0, -1, 91, 31, 31, 10, W);
  cyl(elbow, 68, 0, 0, 12, 42, W, "x");
  for (let j = 0; j < 6; j++)
    box(elbow, -14 + j * 3.15, 0, 14.8, 1.56, 14, 1, 0.47, K);
  cyl(elbow, -37, 0, 0, 13, 12, B, "x");
  cyl(elbow, -44, 0, 0, 9, 4, K, "x");
  for (let i of [-1, 1]) box(elbow, -40, i * 10, 9, 11, 3, 5, 1, K);
  servo(elbow, 0, 0, 14, 20);
  cyl(elbow, 0, 0, 26, 10, 2, S, "z");
  cyl(elbow, 66, 0, 0, 12, 43, W, "x");
  cyl(elbow, 61, 0, 0, 13, 4, B, "x");
  for (let j of [-1, 1]) {
    rod(elbow, [78, j * 11, 0], [126, j * 7, 0], 2.11, K);
    rod(elbow, [90, j * 9, 0], [113, j * 8, 0], 1.25, S);
    box(elbow, 123, j * 7, 0, 14, 6, 13, 1.34, B);
    bolt(elbow, 122, j * 7, 7, 1.61);
  }
  cyl(elbow, 110, 0, 0, 6, 18, Iv, "x");
  cyl(elbow, 128, 0, 0, 10, 14, B, "z");
  const handle = joint(elbow, 128, 0, 9);
  cyl(handle, 0, 0, 0, 4.24, 82, brown, "y", 4.95);
  for (let y of [-39, -34, -8, 8, 34, 39]) {
    cyl(handle, 0, y, 0, 6, 3, K);
    ring(handle, 0, y + 1, 0, 5.48, 1, brass);
  }
  for (let i = 0; i < 18; i++)
    ring(handle, 0, (i - 8) * 3.25, 0, 4.46, 0.46, 0x391806).rotation.z = 0.23;
  wire(
    handle,
    [
      [-4, -40, 0],
      [-8, -59, 0],
      [-5, -72, 0],
      [4, -71, 1],
      [7, -57, 2],
      [3, -40, 0],
    ],
    1.43,
    0x3b1d10,
  );
  let ferrule = link(handle, 0, 40, 0);
  ball(ferrule, 0, 0, 0, 4.54, brown);
  const tuft = joint(root, 0, 0, 0);
  ball(tuft, 0, 0, 0, 1.15, 0x341c11);
  for (let j = -1; j <= 1; j++)
    rod(tuft, [0, 0, 0], [j * 0.8, 5, j * 0.6], 0.38, 0x341910, 0.17);
  // Boom microphone with paired links, tension spring, shock mount & XLR loop.
  const boom = link(root, 285, 290, 41);
  boom.rotation.z = 0.452;
  cyl(boom, -26, 0, 0, 15.1, 54, 0x232329, "x", 15.1, 40, 5);
  ball(boom, -53, 0, 0, 4.4, 0x232329, 15.12, 15.12, 5);
  cyl(boom, 24, 0, 0, 14.7, 52, 0x17191e, "x");
  cyl(boom, 50, 0, 0, 14.1, 2, D, "x");
  for (let i of [-1, 1]) {
    ring(boom, 0, 0, 0, 15.3, 0.84, B, "x");
    ring(boom, i * 4, 0, 0, 15.14, 0.52, S, "x");
    rod(boom, [0, -4, i * 14], [24, -45, i * 5], 3.94, B);
    cyl(boom, 0, -1, i * 15, 5, 3, K, "z");
    bolt(boom, 0, -1, i * 17, 2.15);
  }
  for (let i = 0; i < 9; i++)
    cyl(
      boom,
      51.2,
      8 * Math.sin((i * tau) / 9),
      8 * Math.cos((i * tau) / 9),
      1.2,
      0.66,
      K,
      "x",
    );
  wire(
    boom,
    [
      [36, -10, 0],
      [35, -26, 0],
      [51, -63, 0],
      [63, -76, 0],
      [115, -38, 0],
    ],
    1.8,
    K,
  );
  let mount = boom.localToWorld(V(24, -45, 0)).toArray(),
    hinge = [465, 348, 38],
    end = [585, 113, 31];
  for (let [u, v] of [
    [mount, hinge],
    [hinge, end],
  ]) {
    for (let i of [0, 1]) {
      let a = [u[0], u[1] - i * 13, u[2]],
        b = [v[0], v[1] - i * 13, v[2]];
      rod(root, a, b, 3.61, K);
      for (let pos of [a, b]) {
        let f = link(root, ...pos);
        cyl(f, 0, 0, 0, 6.83, 11, B, "z");
        bolt(f, 0, 0, 6, 3);
      }
    }
    rod(root, u, [u[0], u[1] - 13, u[2]], 4.5, B);
  }
  for (let i = 0; i < 44; i++) {
    let m = V(...hinge).lerp(V(...end), 0.097 + 0.014 * i);
    let o = ring(root, ...m, 4.21, 0.76, D);
    o.quaternion.setFromUnitVectors(Y, axis(hinge, end).normalize());
  }
  wire(
    root,
    [mount, [352, 272, 69], [410, 302, 62], [470, 163, 62], [555, 89, 45]],
    2.09,
    K,
    33,
  );
  for (const [name, object] of Object.entries({
    root,
    body,
    head,
    violin,
    bow,
    fist,
    palm,
    base,
    shoulder,
    lever,
    elbow,
    handle,
    tuft,
    boom,
  }))
    object.name = name;
  return {
    scene,
    root,
    pivot,
    placeBow,
    fingerStop,
    poseHand,
    impactPoint: link(body, -120.92201, 165, 6),
    head,
    led,
    red,
    violin,
    bow,
    contact,
    digits,
    lever,
    elbow,
    handle,
    ferrule,
    tuft,
    follow,
  };
}
