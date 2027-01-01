// Studio scale: one unit is about a millimetre on this tabletop model.
// Rigid parts are merged once per articulated link by compileStudio().
function padSeated(sample, j) {
  // Require both 50 µm of pad compression and 50 µm of wire travel.
  return sample[16 + j] > 0.00005 && sample[20 + j] > 0.00005;
}
function sculpt(
  melody = false,
  physical = false,
  four = false,
  dex = false,
  hand = null,
) {
  const rig = hand?.arms,
    rise = rig?.lift || 0;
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
  // The rack is fixed in the stage frame, outside the recoiling torso.
  if (hand?.rack) {
    const rack = joint(root);
    rack.name = "rack";
    const rotation = new T.Matrix3().set(...rig.stage.flat()).transpose();
    const toStage = p => V(...p).applyMatrix3(rotation).multiplyScalar(rig.scale)
      .add(V(...rig.origin)).add(V(35, rise, 0));
    const heading = hand.rack_yaw || 0;
    const axes = [V(-1,0,0), V(0,1,0), V(0,0,1)].map(v =>
      v.applyAxisAngle(V(0,0,1), heading).applyMatrix3(rotation));
    const basis = new T.Matrix4().makeBasis(...axes);
    const post = V(-155,0,265);
    cyl(rack, post.x, 3.5, post.z, 28, 7, D);
    cyl(rack, post.x, 8, post.z, 17, 4, B);
    let height = 0;
    for (const [key, [,pos,size]] of Object.entries(hand.rack)) {
      const center = toStage(pos);
      const rest = joint(root, ...center.toArray());
      rest.name = "rack_" + key;
      rest.quaternion.setFromRotationMatrix(basis);
      box(rest,0,0,0,...size.map(x => 2*x*rig.scale),0.48,brass);
      if (key.startsWith("tip_") || key.startsWith("end_")) {
        // An open pair of lips on the existing support, no extra posts.
        const seat = toStage(hand.rack[key.startsWith("tip_") ? "ledge" : "heel"][1]);
        const bottom = center.clone().addScaledVector(axes[2], -size[2]*rig.scale);
        if (key.startsWith("tip_")) {
          const base = bottom.clone().addScaledVector(axes[2], -2);
          rod(rack, bottom.toArray(), base.toArray(), .83, brass);
        } else {
          const base = seat.clone().addScaledVector(axes[2], -4);
          const foot = bottom.clone().addScaledVector(axes[2], -3);
          rod(rack, bottom.toArray(), foot.toArray(), .82, brass);
          rod(rack, foot.toArray(), base.toArray(), .82, brass);
        }
        continue;
      }
      const lower = center.clone().addScaledVector(axes[2],key === "heel" ? -16 : -6);
      rod(rack, center.toArray(), lower.toArray(), 1.55, B);
      const foot = post.clone().setY(lower.y);
      const elbow = lower.clone().addScaledVector(axes[1], 72);
      if (key !== "ledge") elbow.y -= hand.rack_yaw != null ? 85 : 50;
      rod(rack, lower.toArray(), elbow.toArray(), 1.65, D);
      rod(rack, elbow.toArray(), foot.toArray(), 1.85, D);
      ball(rack,...elbow.toArray(),2.45,S);
      cyl(rack,foot.x,foot.y,foot.z,5,9,K);
      height = Math.max(height,foot.y);
    }
    cyl(rack,post.x,height/2+4,post.z,3.1,height-8,B);
    cyl(rack,post.x,21,post.z,5,22,S);
    cyl(rack,post.x,32,post.z,5.1,1.8,G);
  }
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
    const mid = (side ? 39 : 31) + rise / 2;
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
    // Keep the vents on the lower skirt, following the actual taper.
    const height = 2 * (mid - 22),
      slope = (0.866 - 0.81) * r / height,
      vent = rig ? 17 : height - 4,
      centre = rig ? 37 : mid,
      radius = rig ? 0.866 * r - (centre - 22) * slope : 0.844 * r,
      n = side ? 30 : rig ? 44 : 60;
    if (rig) {
      cyl(a, 0, 24, 0, 0.874 * r, 3, D, "y", 0.874 * r, 64);
      const rim = 0.866 * r - 28 * slope + 0.5;
      cyl(a, 0, 50, 0, rim, 1.5, S, "y", rim, 64);
    }
    for (let i = 0; i < n; i++) {
      const b = link(a, 0, centre, 0);
      b.rotation.y = (tau * i) / n;
      box(b, 0, 0, radius, side ? 2.6 : 1.65, vent, 1, 0.47, K).rotation.x =
        rig ? -Math.atan(slope) : -0.08;
    }
    return a;
  }
  plinth(35, 0, rig ? 59 : 53, false).name = "pedestal";
  const pivot = joint(root, 35, 57 + rise, 0),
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
  soundboard(-13, 0.966, 20, 1.6, 0x793115);
  // Spruce top with real apertures. Keep the crown under the existing
  // bridge feet, and leave the neck, string and bow coordinates unchanged.
  const top = new T.Shape(outline.getPoints(14));
  for (const side of [-1, 1]) {
    const f = new T.Path();
    const move = (x, y) => f.moveTo(x, side * (y + 2.15));
    const line = (x, y) => f.lineTo(x, side * (y + 2.15));
    const bend = (x, y, u, v, a, b) =>
      f.bezierCurveTo(
        x,
        side * (y + 2.15),
        u,
        side * (v + 2.15),
        a,
        side * (b + 2.15),
      );
    move(-21, 21.4);
    bend(-26, 17.7, -28.4, 26, -22.5, 25.6);
    bend(-18.3, 25.1, -20.4, 16, -13.8, 16.9);
    bend(-11, 17.3, -8.6, 18.3, -6.3, 19.3);
    line(-6.9, 17.15);
    line(-4.6, 20.03);
    bend(6, 24.6, 10.9, 25.3, 13.5, 19.1);
    bend(18.3, 20.5, 17.5, 13.15, 13.2, 15.14);
    bend(10.1, 16.5, 12.7, 24.1, 5, 21.5);
    bend(1.8, 20.45, -2.3, 18.2, -5.2, 16.95);
    line(-4.9, 14.9);
    line(-6.8, 16.24);
    bend(-17, 11.8, -21.2, 15.4, -21, 21.4);
    top.holes.push(f);
  }
  function height(x, y) {
    const width = 48 - 20 * Math.exp(-(((x - 4) / 23) ** 2));
    const t = Math.max(0, 1 - (x / 80) ** 2 - (y / width) ** 2);
    return 10.45 + 2.48 * t * t;
  }
  // The default triangulation spans the whole plate. Bisect long edges
  // before bending it, sharing each new vertex with its neighbour.
  const cap = new T.ShapeGeometry(top, 12);
  const pos = cap.attributes.position,
    index = cap.index.array;
  const points = Array.from(
    { length: pos.count },
    (_, i) => new T.Vector2(pos.getX(i), pos.getY(i)),
  );
  const faces = [],
    halves = new Map();
  function refine(a, b, c) {
    const ab = points[a].distanceToSquared(points[b]),
      bc = points[b].distanceToSquared(points[c]),
      ca = points[c].distanceToSquared(points[a]);
    if (Math.max(ab, bc, ca) <= 25) {
      faces.push(a, b, c);
      return;
    }
    if (bc > ab && bc >= ca) [a, b, c] = [b, c, a];
    else if (ca > ab && ca > bc) [a, b, c] = [c, a, b];
    const key = Math.min(a, b) + "/" + Math.max(a, b);
    if (!halves.has(key)) {
      halves.set(key, points.length);
      points.push(points[a].clone().lerp(points[b], 0.5));
    }
    const m = halves.get(key);
    refine(a, m, c);
    refine(m, b, c);
  }
  for (let i = 0; i < index.length; i += 3)
    refine(index[i], index[i + 1], index[i + 2]);
  const spruce = new T.BufferGeometry().setFromPoints(
    points.map(({ x, y }) => V(x, y, height(x, y))),
  );
  spruce.setIndex(faces);
  // Use the local slope even at the lip of an opening.
  const normals = points.flatMap(({ x, y }) =>
    V(
      height(x - 0.05, y) - height(x + 0.05, y),
      height(x, y - 0.05) - height(x, y + 0.05),
      0.1,
    )
      .normalize()
      .toArray(),
  );
  spruce.setAttribute("normal", new T.Float32BufferAttribute(normals, 3));
  shape(shell, spruce, 0xb15a22, 0, 0, 0, 1.2);
  // A recessed, dark interior behind the apertures and maple edge walls.
  const recess = plate(shell, outline, 8.44, 0.18, 0, 0x170b06);
  recess.scale.set(0.99, 0.99, 1);
  for (const loop of [top, ...top.holes]) {
    const edge = loop.getPoints(12),
      vertices = [],
      indices = [];
    for (const { x, y } of edge) {
      const i = vertices.length / 3;
      vertices.push(x, y, 8.45, x, y, height(x, y));
      if (i) indices.push(i - 2, i - 1, i, i, i - 1, i + 1);
    }
    const wall = new T.BufferGeometry();
    wall.setAttribute("position", new T.Float32BufferAttribute(vertices, 3));
    wall.setIndex(indices);
    wall.computeVertexNormals();
    shape(shell, wall, loop === top ? 0x9b4215 : 0x401909, 0, 0, 0);
  }
  // Raised amber edge and two thin dark purfling strips.
  for (const [k, r, c] of [
    [0.999, 0.59, 0xda8739],
    [0.958, 0.34, 0x40180a],
    [0.943, 0.26, 0x532211],
  ]) {
    const path = outline
      .getPoints(14)
      .slice(0, -1)
      .map(({ x, y }) => V(x * k, y * k, height(x * k, y * k) - 0.07));
    shape(
      shell,
      new T.TubeGeometry(new T.CatmullRomCurve3(path, true), 248, r, 8, true),
      c,
    );
  }
  // Ebony chin rest, feet, tailpiece, and fine tuners.
  for (let x of [-75, -59]) {
    rod(shell, [x, 23, -11], [x, 23, 21], 1.45, S);
    cyl(shell, x, 23, 0, 2.5, 16, B, "z");
  }
  ball(shell, -59, 29, 21, 24, 0x211812, 13.7, 5.8, 2).rotation.z = 0.36;
  for (const side of [-1, 1]) {
    wire(
      shell,
      [
        [-77, side * 2.5, 16],
        [-81.6, side * 2.4, 13],
        [-82.9, side * 2.15, 1],
        [-82.6, side * 1.35, -2],
      ],
      0.68,
      K,
    );
  }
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
    // Fit each maple sole to the curved surface without changing string height.
    const foot = new T.BoxGeometry(3.6, 6.2, 1, 3, 8, 1);
    const p = foot.attributes.position;
    for (let k = 0; k < p.count; k++) {
      const x = -6 + p.getX(k),
        y = 10.6 * i + p.getY(k);
      p.setXYZ(
        k,
        x,
        y,
        p.getZ(k) > 0 ? 14.75 : height(x, y / shell.scale.y) - 0.02,
      );
    }
    foot.computeVertexNormals();
    shape(violin, foot, 0xf1c581, 0, 0, 0, 2);
    box(violin, -6, 10.6 * i, 17, 3, 4.5, 6, 0.86, 0xe3aa61);
  }
  // The bridge crown follows the four-string arc. Cut out the heart
  // and the two kidneys instead of painting holes on the front.
  const bridge = new T.Shape();
  bridge.moveTo(-14.4, 16.5);
  bridge.quadraticCurveTo(-9.5, 18.5, -7, 18.8);
  bridge.quadraticCurveTo(0, 20.5, 7, 18.8);
  bridge.quadraticCurveTo(9.5, 18.5, 14.4, 16.5);
  bridge.lineTo(12.6, 19.1);
  bridge.bezierCurveTo(9.4, 20.1, 10.2, 22.7, 13.8, 22.45);
  if (four) {
    for (let i = 14; i >= -14; i--) {
      bridge.lineTo(i, 25.58 - 0.267 - 0.1 - (i * i) / (0.086 * (154 / 0.33)));
    }
  } else {
    bridge.lineTo(14, 23);
    bridge.quadraticCurveTo(0, 27, -14, 23);
  }
  bridge.lineTo(-13.8, 22.45);
  bridge.bezierCurveTo(-10.2, 22.7, -9.4, 20.1, -12.6, 19.1);
  bridge.closePath();
  for (const side of [-1, 1]) {
    const cut = new T.Path();
    cut.moveTo(4.6 * side, 21);
    cut.bezierCurveTo(3 * side, 23.2, 9.1 * side, 23.4, 8.9 * side, 21.5);
    cut.bezierCurveTo(8.6 * side, 19.4, 6.2 * side, 19.5, 4.6 * side, 21);
    bridge.holes.push(cut);
  }
  const heart = new T.Path();
  heart.moveTo(0, 20.4);
  heart.bezierCurveTo(-5.7, 22.7, -1.5, 24.7, 0, 23);
  heart.bezierCurveTo(1.5, 24.7, 5.7, 22.7, 0, 20.4);
  bridge.holes.push(heart);
  const bd = plate(violin, bridge, -1.12, 2.24, 0.1, 0xeabd7b, 2);
  bd.rotation.set(h, 0, h, "ZXY");
  bd.position.x = -6;
  // neck, ebony fingerboard and scroll
  if (dex) {
    // Match the 24 mm underside clearance and longitudinal slope in SI.
    const neck = box(
      violin,
      99,
      0,
      22.45 + (49 * 3.13) / 154 - (0.017 * 154) / 0.33,
      99,
      16.8,
      (14 * 154) / 330,
      1.6,
      0x9a451e,
      1,
    );
    neck.rotation.y = Math.atan(3.13 / 154);
    box(violin, 160, 0, 8, 25, 18, 18, 5, 0x9a451e, 1);
  } else box(violin, 119, 0, 6, 107, 18, 17, 7, 0x9a451e, 1);
  let fb = new T.Shape();
  fb.moveTo(34, 12.9);
  fb.lineTo(149, 7.5);
  fb.lineTo(149, -7.5);
  fb.lineTo(34, -12.9);
  fb.closePath();
  if (four) {
    // Follow the same longitudinal slope and 43 mm transverse radius as
    // the wires. The support is one continuous ebony surface, not four rails.
    const board = new T.BoxGeometry(1, 1, 1, 3, 48, 1);
    const pos = board.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      const f = pos.getX(i) + 0.5;
      const x = 34 + 113.3 * f;
      const y = pos.getY(i) * 2 * (12.8 - 4 * f);
      const z =
        25.58 - ((x + 6) * 3.13) / 154 - (y * y) / (0.086 * (154 / 0.33));
      pos.setXYZ(
        i,
        x,
        y,
        pos.getZ(i) > 0
          ? z - 0.267 - 0.00085 * (154 / 0.33)
          : dex
            ? 25.58 - ((x + 6) * 3.13) / 154 - 4.7
            : 14.45,
      );
    }
    board.computeVertexNormals();
    shape(violin, board, ebony, 0, 0, 0, 2);
    if (dex) {
      // The close-up looks across the nut. Its crown follows the four
      // strings, so a flat top cannot occlude the two outer wires.
      const nut = new T.BoxGeometry(1.6, 17, 1, 2, 48, 1);
      const v = nut.attributes.position;
      for (let i = 0; i < v.count; i++) {
        const drop = v.getY(i) ** 2 / (0.086 * (154 / 0.33));
        v.setZ(
          i,
          v.getZ(i) > 0
            ? 22.45 - 0.267 - drop - 0.26 * Math.abs(v.getX(i))
            : 15.28,
        );
      }
      nut.computeVertexNormals();
      shape(violin, nut, K, 148, 0, 0);
    } else box(violin, 148, 0, 18.83, 1.6, 17, 7.1, 0.37, K);
  } else {
    plate(violin, fb, 14.6, 6, 0.87, 0x271d19, 2);
    box(violin, 148, 0, 20, 3.3, 16.8, 4.2, 0.61, K);
  }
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
      if (dex) {
        for (let loop = -1; loop <= 1; loop++)
          ring(violin, x, off * 3 + loop * 0.54, 19, 2.04, 0.267, 0xe0d6cf);
      }
      lines.push(nodes.slice(1, 3).map((n) => V(...n)));
    }
    if (i === 1) active = nodes.slice(1, 3).map((n) => V(...n));
    for (let k = 0; k < 3; k++) {
      if (physical && (four || i === 1) && k === 1) {
        for (const label of four
          ? ["toBridge", "toNut", "betweenStops"]
          : ["toBridge", "toNut"]) {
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
  const oriented = hand?.rack_yaw != null;
  wire(
    bow,
    oriented ? [
      [0, -34, 8.4], [0, 0, 8.4], [0, 74, 8.03],
      [0, 194, 7.23], [0, 280, 6.66], [0, 300, 6.53],
    ] : [
      [0, -34, 9],
      [0, 0, 8.5],
      [-2.65, 74, 5.9],
      [-3.5, 213, 5],
      [-1.15, 280, 6],
      [0, 303, 7.9],
    ],
    oriented ? 1.63 : 1.88,
    0x73301a,
    48,
  );
  box(bow, 0, 299, 4, 4.42, 5.36, 10.8, 0.96, 0x672910);
  const hairs = link(bow);
  hairs.name = "hair";
  box(bow, 0, 296, 3, 4.1, 1, 8, 0.4, Iv);
  for (let i of [-1, 0, 1])
    rod(hairs, [i * (oriented ? .39 : .95), 13, 0], [i * (oriented ? .39 : .95), 296, 0], oriented ? .21 : hairRadius, 0xf8deb2);
  if (hand?.grip) {
    box(bow, 0, 0, 5.13, 5.6, 37.33, 9.33, 0.85, ebony);
    for (const y of [-17.7, 17.7]) box(bow, 0, y, 5.13, 5.63, 1, 9.4, 0.3, brass);
  } else box(bow, 0, 1, 4.3, 5.6, 27, 10.9, 1.2, K);
  for (let [y, r, l, c] of [
    [-31, 2.51, 12, S],
    [-26, 2.61, 1, K],
    [-11, 2.64, 19, K],
    [16, 2.76, 7, S],
    [24, 2.6, 8, B],
    [32, 2.35, 10, brass],
  ])
    cyl(bow, 0, y, 8.6, r, l, c);
  // Both hands share the same black core, white dorsal plate, amber
  // inlay and rounded digit covers. The legacy grip has a fixed curl.
  function handCase(parent, length, width, depth) {
    box(parent, 0, 0, 0, length, width, depth, depth * 0.35, K);
    box(
      parent,
      -length * 0.077,
      0,
      depth * 0.35,
      length * 0.925,
      width * 0.89,
      depth * 0.565,
      depth * 0.217,
      W,
    );
    box(
      parent,
      -length * 0.038,
      0,
      depth * 0.635,
      length * 0.092,
      width * 0.46,
      0.6,
      0.21,
      G,
    );
  }
  function fingerCase(parent, x, y, z, length, width, depth, alongX = false) {
    return box(
      parent,
      x,
      y,
      z,
      alongX ? length : width,
      alongX ? width : length,
      depth,
      Math.min(width, depth) * 0.46,
      W,
    );
  }
  // Grip wraps around the frog. Leave the ribbon channel open.
  const fist = hand?.grip ? joint(bow) : link(bow, -16, 0, 6);
  const rightHinges = [];
  // The mirror maps violin (x,y,z) to bow (-y,-x,z). A physical X
  // rotation therefore becomes a positive local Y rotation.
  const frogPoint = ([x, y, z]) => V(-y, -x, z).multiplyScalar(rig.scale);
  if (hand?.grip) {
    handCase(link(fist, -23.3, 0, 4.67), 12.2, 34.2, 18.2);
    for (const [j, points] of hand.grip.points.entries()) {
      const [a, b, c, d] = points.map(frogPoint);
      const base = joint(fist, ...a.toArray());
      const curl = joint(base, ...b.clone().sub(a).toArray());
      base.name = "gripBase" + j;
      curl.name = "gripCurl" + j;
      rightHinges.push(base, curl);
      function shell(part, v, w, radius) {
        const end = w.clone().lerp(v, 0.1);
        rod(part, v.toArray(), w.toArray(), radius * 0.75, D);
        rod(part, v.clone().lerp(w, 0.11).toArray(), end.toArray(), radius, W, radius * 0.94, 24);
        ball(part, ...v.toArray(), radius * 1.05, B);
        cyl(part, v.x, v.y, v.z, radius * 0.67, radius * 2.15, S);
      }
      shell(base, V(), b.clone().sub(a), 2.95);
      shell(curl, V(), c.clone().sub(b), 2.72);
      shell(curl, c.clone().sub(b), d.clone().lerp(c, 0.25).sub(b), 2.48);
      ball(curl, ...d.clone().sub(b).toArray(), 0.006 * rig.scale, D);
    }
  } else {
    handCase(link(fist, -3), 26, 35, 23);
    for (let i = 0; i < 4; i++) {
      const y = (i - 1.5) * 8.4;
      ball(fist, 6, y, 10.4, 4.05, B);
      fingerCase(fist, 13.7, y, 11.1, 16.2, 7.1, 7.7, true);
      ball(fist, 21.5, y, 10.8, 3.92, K);
      box(fist, 22.7, y, 3.7, 7, 6.93, 13, 3, W);
    }
    box(fist, 8, 3, -10.6, 18, 9, 8, 3.73, W).rotation.z = 0.41;
  }
  function holdBow(h) {
    if (!hand?.grip) return;
    const i = hand.grip.start;
    rightHinges.forEach((part, j) => { part.rotation.y = h[i+j]; });
    const [x, y, z] = h.slice(i + 18, i + 21);
    fist.quaternion.set(y, x, -z, Math.sqrt(Math.max(0, 1-x*x-y*y-z*z))).normalize();
    const wrist = frogPoint([0, rig.frog[1], rig.frog[2]]);
    fist.position.copy(frogPoint(h.slice(i + 15, i + 18)))
      .add(wrist).sub(wrist.clone().applyQuaternion(fist.quaternion));
  }
  // Project the simulator's axes onto the tilted string plane.
  const scale = 154 / 0.33;
  function project(x, y, z) {
    return V(
      148 - scale * y,
      -scale * x,
      22.45 + (y * 3.13) / 0.33 + scale * z,
    );
  }
  function inPalm(position) {
    return project(...position).sub(project(...hand.palm));
  }
  const wristMount = hand
    ? inPalm(hand.wrist)
    : dex
      ? V(0, -21, 7)
      : V(0, -9, -4);
  // Cradle the wooden neck with the thumb. On an open string no finger
  // may press the speaking length. Each fingertip rotates about a fixed hinge.
  const palm = four ? joint(violin, 114, -36, 6) : link(violin, 114, -31, 3);
  const roots = hand?.roots;
  let palmAxis;
  if (roots) {
    const knuckles = hand.knuckles.map(inPalm);
    const center = knuckles[1].clone().lerp(knuckles[2], 0.5);
    palmAxis = center.clone().sub(wristMount);
    // Local X goes from the wrist towards the MCP row. Local Z is
    // the back of the hand, opposite the direction of finger flexion.
    const forward = palmAxis.clone().normalize();
    const lateral = knuckles[3].clone().sub(knuckles[0]).normalize();
    const dorsal = forward.clone().cross(lateral).normalize();
    const casing = link(
      palm,
      ...center.clone().lerp(wristMount, 0.465).toArray(),
    );
    casing.quaternion.setFromRotationMatrix(
      new T.Matrix4().makeBasis(forward, dorsal.clone().cross(forward), dorsal),
    );
    handCase(casing, 29.8, 32, 13.4);
    rod(palm, wristMount.toArray(), casing.position.toArray(), 7.6, D, 6.4, 24);
    for (const [j, k] of knuckles.entries()) {
      const base = inPalm(roots[j]);

      rod(palm, base.toArray(), k.toArray(), 3.13, K, 3);
      ball(palm, ...k.clone().lerp(base, 0.12).toArray(), 3.84, D);
    }
  } else if (hand) {
    // Older captures have unrotated palms and no metacarpal origins.
    box(palm, 0, 0, 0, 38, 22, 10, 4.5, W);
    rod(palm, wristMount.toArray(), [0, 0, 0], 7.3, D, 5.6);
    for (const k of hand.knuckles) {
      const knuckle = inPalm(k);
      rod(palm, [knuckle.x * 0.8, 3, 0], knuckle.toArray(), 3.6, W);
    }
    rod(
      palm,
      inPalm([0.059, 0.044, -0.015]).toArray(),
      inPalm([0.052, 0.044, -0.029]).toArray(),
      3.73,
      W,
    );
  } else if (dex) {
    // Shell and wrist are in the palm frame of the MuJoCo hand.
    box(palm, 0, 0, 0, 51, 21.4, 14, 6.6, B);
    box(palm, 0, -0.5, -3, 49, 19, 8.1, 3.9, D);
    box(palm, 0, -1, 6.84, 23, 3, 0.4, 0.2, K);
    box(palm, 0, -1, 7.04, 13, 1.1, 0.3, 0.15, G);
    rod(palm, [0, -4, 1], [0, -21, 7], 6.5, D);
    rod(palm, [13.53, -2.33, -4.48], [13.53, 0.93, -11], 3.73, W);
  } else if (four) {
    box(palm, 0, 0, 0, 48, 29, 26, 9, B);
    box(palm, 0, -1, -8, 45, 26, 16, 7, W);
    box(palm, 0, 6, 9.5, 44, 11, 9, 4, D);
    box(palm, 0, 0, 13, 24, 4, 1, 0.5, K);
    box(palm, 0, 0, 13.5, 14, 1.35, 0.45, 0.2, G);
    // The thumb braces the underside of the neck on the index side.
    ball(palm, 11, 6, -11, 7, D);
    rod(palm, [11, 6, -12], [13, 24, -16], 4.8, W);
    ball(palm, 13, 24, -16, 4.75, B);
    rod(palm, [13, 24, -16], [13, 36, -13.3], 4.2, W);
    ball(palm, 13, 36, -13.3, 4.8, K);
  } else {
    box(palm, 0, 0, 0, 48, 37, 29, 10.5, B);
    box(palm, 0, -1, -11, 42, 33, 19, 8, W);
    box(palm, 0, 18.48, 3, 37, 7, 8, 3.4, K);
    ball(palm, -10, 7, -10, 10, B);
    rod(palm, [-11, 0, -14], [-16, 31, -10.93], 5.4, W);
    ball(palm, -16, 31, -10.93, 5.3, K);
  }
  const digits = [],
    plungers = [];
  // Stage II uses four narrow linear plungers. Each tip has a small
  // longitudinal slide, with a vertical actuator for pressing and releasing.
  const homes = [96, 109, 122, 134];
  // Map measured SI rail and skin coordinates onto the sloping instrument.
  if (physical && !four) {
    const support = joint(violin, 0, 0, 0);
    support.position.copy(active[1]).lerp(active[0], 0.25);
    support.quaternion.setFromRotationMatrix(bowBasis);
    box(support, 0, 0, -1.37, 76, 3.7, 1.412, 0.25, ebony);
    box(violin, 110, -2.5, 35.7, 60, 2.9, 1.6, 0.65, K);
    box(violin, 110, -2.5, 36.5, 59, 1.6, 0.42, 0.18, brass);
  }
  // Older lessons only recorded slide positions. Keep their IK path separate.
  // The five-digit rig supplies four measured points per digit, including the
  // compliant pad centre. No target pitches or posture solver drive these links.
  function point(sample, j, k) {
    const p = 35 + 12 * j + 3 * k;
    return project(sample[p], sample[p + 1], sample[p + 2]);
  }
  function articulatedFinger(i) {
    const root = V(
      [-17.5, -5.6, 6.8, 18.1][i],
      [13, 15, 16, 15][i],
      [12, 13, 13, 12][i],
    );
    // The viewer labels sleds little-to-index, the detector index-to-little.
    const digit = i === 4 ? 4 : 3 - i;
    const lengths = hand
      ? hand.links[digit].map((n) => n * scale)
      : dex
        ? (i === 4 ? [0.024, 0.02, 0.012] : [0.039, 0.033, 0.02]).map(
            (n) => n * scale,
          )
        : [
            [17.5, 14.1, 10.5],
            [18.5, 14.9, 11.2],
            [19, 15.4, 11.6],
            [18.2, 14.5, 11.3],
          ][i];
    const [upper, middle, nail] = lengths;
    if (!dex) ball(palm, ...root.toArray(), 4.4, B);
    const playingFinger = dex && i !== 4;
    const links = lengths.map((length, k) => {
      const a = joint(violin, 0, 0, 0);
      a.name = ["proximal", "middle", "distal"][k] + i;
      if (playingFinger && hand) {
        const r = [4.12, 3.84, 2.29][k] * [0.95, 1, 0.97, 0.86][digit];
        const hub = k === 2 ? 2.88 : r * 0.9;
        // A dark flexure joins rounded, tapered phalanx covers. The axis
        // is transverse to both links even when the finger spreads.
        ball(a, 0, 0, 0, hub, B);
        cyl(a, 0, 0, 0, hub * 0.67, hub * 1.95, D, "x");
        for (const sign of [-1, 1]) {
          cyl(a, sign * hub * 0.98, 0, 0, hub * 0.44, 0.28, S, "x");
          cyl(
            a,
            sign * hub * 1.02,
            0,
            0,
            hub * 0.25,
            0.17,
            K,
            "x",
            hub * 0.25,
            6,
          );
        }
        const start = hub * 0.66,
          end = length - (k === 2 ? 2.1 : 1.98);
        cyl(
          a,
          0,
          length * 0.5,
          0,
          r * 0.7,
          length,
          K,
          "y",
          k === 2 ? 1.12 : r * 0.72,
        );
        const edge = k === 2 ? 0.52 : 1.05;
        fingerCase(
          a,
          0,
          (start + end) / 2,
          0,
          end - start + 2 * edge,
          1.78 * r,
          1.86 * r,
        );
        return a;
      }
      if (playingFinger) {
        // Keep the smooth white covers inside the collision capsules. The
        // black knuckle spans both links, leaving the bearing visible.
        const r = [4.2, 3.96, 2.33][k];
        const end = length - (k === 2 ? 2.35 : 1.8);
        const pivot = [4.2, 4.2, 3.96][k];
        ball(a, 0, 0, 0, pivot, B);
        cyl(a, 0, 0, 0, pivot * 0.55, pivot * 1.93, D, "x");
        for (const side of [-1, 1]) {
          cyl(a, side * pivot * 0.965, 0, 0, 1.26, 0.32, S, "x");
          cyl(a, side * pivot, 0, 0, 0.72, 0.19, K, "x", 0.72, 6);
        }
        cyl(
          a,
          0,
          length * 0.5,
          0,
          r * 0.8,
          length,
          K,
          "y",
          k === 2 ? 1.16 : r * 0.8,
        );
        cyl(
          a,
          0,
          (end + 1.6) * 0.5,
          0,
          r,
          end - 1.6,
          W,
          "y",
          k === 2 ? 1.8 : r * 0.99,
        );
        if (k !== 2) {
          cyl(a, 0, 1.24, 0, r * 0.9, 0.72, W, "y", r);
          cyl(a, 0, end + 0.32, 0, r * 0.99, 0.64, W, "y", r * 0.9);
        }
        if (k === 2) cyl(a, 0, end + 0.48, 0, 1.78, 1.03, K, "y", 1.52);
        return a;
      }
      const w = dex ? [5.1, 4.15, 2.75][k] : [6.7, 5.9, 4.55][k];
      const radius = w * 0.52;
      // Axles run crosswise, with the last link narrowing to the silicone tip.
      cyl(a, 0, 0, 0, radius, w * 0.9, D, "x");
      for (const side of [-1, 1]) {
        cyl(a, side * w * 0.47, 0, 0, radius * 0.71, 0.38, K, "x");
        cyl(a, side * w * 0.51, 0, 0, radius * 0.45, 0.35, brass, "x");
        cyl(
          a,
          side * w * 0.55,
          0,
          0,
          radius * 0.21,
          0.25,
          S,
          "x",
          radius * 0.21,
          6,
        );
      }
      const start = radius * 0.75,
        end = length - (k === 2 ? 2.45 : radius * 0.8);
      cyl(
        a,
        0,
        length * 0.47,
        0,
        w * 0.36,
        length * 0.94,
        B,
        "y",
        k === 2 ? 1.28 : w * 0.36,
      );
      box(a, 0, (start + end) / 2, 0, w, end - start, w * 0.95, w * 0.35, W);
      cyl(a, 0, end, 0, w * 0.4, 0.8, D);
      if (k === 2) {
        cyl(a, 0, length - 1.55, 0, 1.68, 1.1, K, "y", 1.46);
        cyl(a, 0, length - 1.06, 0, 1.52, 0.36, brass);
      } else {
        box(
          a,
          0,
          (start + end) * 0.5,
          w * 0.456,
          1.48,
          (end - start) * 0.56,
          0.41,
          0.19,
          D,
        );
        box(
          a,
          0,
          start + (end - start) * 0.35,
          w * 0.486,
          0.85,
          1.45,
          0.27,
          0.13,
          G,
        );
      }
      return a;
    });
    const indicator = joint(links[2], 0, nail - 2.3, 0);
    indicator.name = "pressure" + i;
    cyl(indicator, 0, 0, 0, 1.91, 1.1, 0x49ebc4, "y", 1.83, 24, 4);
    const light = joint(links[1], 0, middle * 0.5, 0);
    if (playingFinger) {
      const r = hand ? 3.85 * [0.95, 1, 0.97, 0.86][digit] : 4.01;
      cyl(light, 0, 0, 0, r, 0.74, 0x49ebc4, "y", r, 32, 4);
    } else
      box(
        light,
        0,
        0,
        0,
        dex ? 4.34 : 6.12,
        1.1,
        dex ? 4.3 : 6.05,
        0.48,
        0x49ebc4,
        4,
      );
    function align(part, from, to, hinge = V(1, 0, 0)) {
      // Lock the roll of the shells to their transverse joint axes.
      const tangent = to.clone().sub(from).normalize();
      const normal = hinge.clone().cross(tangent).normalize();
      const axis = tangent.clone().cross(normal);
      part.position.copy(from);
      part.quaternion.setFromRotationMatrix(
        new T.Matrix4().makeBasis(axis, tangent, normal),
      );
    }
    if (dex)
      return (sample, j, pressed) => {
        indicator.visible = light.visible = pressed;
        const points = Array.from({ length: 4 }, (_, k) => point(sample, j, k));
        // A yawed digit has one transverse axis for all three hinges.
        const yaw = sample[95 + 4 * j];
        const hinge = V(Math.cos(yaw), -Math.sin(yaw), 0);
        for (let k = 0; k < 3; k++)
          align(links[k], points[k], points[k + 1], hinge);
        return points[3];
      };
    return (target, plunge, pressed) => {
      indicator.visible = light.visible = pressed;
      const base = palm.position.clone().add(root);
      const curl = 0.52 - 0.42 * Math.max(0, Math.min(1, plunge / 0.0036));
      // Reach across to the far string by opening the distal joint. Solve
      // the cosine law for the least extension that leaves elbow clearance.
      const delta = target.clone().sub(base);
      const span = upper + middle - 2.1;
      const ratio =
        (delta.lengthSq() + nail * nail - span * span) /
        (2 * nail * Math.hypot(delta.y, delta.z));
      const extension =
        Math.atan2(delta.z, delta.y) + Math.asin(Math.max(-1, ratio));
      const bend = Math.max(curl, extension);
      const dip = target
        .clone()
        .add(V(0, -nail * Math.sin(bend), nail * Math.cos(bend)));
      // Split the small finger spread between both links. Intersect circles
      // in YZ, always taking the outward elbow to keep the knuckle above wood.
      const dx = dip.x - base.x,
        dy = dip.y - base.y,
        dz = dip.z - base.z;
      const u = (dx * upper) / (upper + middle);
      const d = Math.hypot(dy, dz),
        l2 = upper * upper - u * u;
      const along = (l2 - middle * middle + (dx - u) ** 2 + d * d) / (2 * d);
      const h = Math.sqrt(l2 - along * along);
      if (!Number.isFinite(h)) throw Error("Unreachable finger " + i);
      const pip = V(
        base.x + u,
        base.y + (dy * along - dz * h) / d,
        base.z + (dz * along + dy * h) / d,
      );
      align(links[0], base, pip);
      align(links[1], pip, dip);
      align(links[2], dip, target);
    };
  }
  const thumb = dex && articulatedFinger(4);
  const support = dex && joint(violin, 0, 0, 0);
  if (dex) {
    support.name = "thumbPad";
    ball(support, 0, 0, 0, scale * 0.005, 0xd6773a);
  }
  function poseHand(sample, distance) {
    if (dex) {
      palm.position.z =
        22.45 +
        ((0.073 + sample[25]) * 3.13) / 0.33 +
        scale * (sample[34] - 0.006);
      palm.position.y = -0.054 * scale;
      support.position.copy(thumb(sample, 4, sample[33] > 0.01));
    }
    if (hand) {
      const [x, y, z] = hand.palm;
      if (hand.palm_pose != null) {
        const i = hand.palm_pose;
        const [dx,dy,dz,w,a,b,c] = sample.slice(i, i+7);
        const p = V(x,y,z).applyQuaternion(new T.Quaternion(a,b,c,w).normalize());
        palm.position.copy(project(p.x+dx,p.y+dy,p.z+dz));
        palm.quaternion.set(b,a,-c,w).normalize();
      } else palm.position.copy(project(x, y + sample[25], z + sample[34]));
    } else if (four) palm.position.x = 114 - scale * sample[25];
    let node = active[1].clone().lerp(active[0], 0.25),
      offset = 0;
    const seated = [];
    plungers.forEach(({ sled, tip, skin, pose }, i) => {
      const j = 3 - i;
      const rail = sample[8 + j],
        plunge = sample[12 + j],
        squash = sample[16 + j];
      const p = active[1].clone().lerp(active[0], rail / 0.33);
      sled.position.set(p.x, four ? -sample[30] * scale : p.y, 0);

      const depth = Math.max(0, sample[20 + j]);
      // Plungers are stored from the little finger towards the index.
      const pressing = four && padSeated(sample, j);
      if (pressing) seated.push({ x: p.x, depth });
      if (!four && depth > offset) {
        offset = depth;
        node = p.clone();
        node.z -= depth * scale;
      }
      const h = 1.4 - 0.5 * scale * squash;
      tip.position.z = p.z + stringRadius + scale * (0.0026 - plunge) + 1.4;
      if (dex) {
        const measured = pose(sample, j, pressing);
        sled.position.set(measured.x, measured.y, 0);
        tip.position.z = measured.z;
      } else if (four)
        pose(sled.position.clone().add(tip.position), plunge, pressing);
      skin.position.z = dex ? h - 1.4 : scale * squash * 0.5;
      skin.scale.set(Math.sqrt(1.4 / h), Math.sqrt(1.4 / h), h / 1.4);
    });
    if (four) {
      const roll = sample[24];
      // Two pads can be seated briefly during the same slur. Keep the
      // bridge-side stop and route the other end through the second pad.
      // Interpolating across first contact can produce a fractional wire ID.
      const pressed =
        Number.isInteger(sample[32]) && sample[32] >= 0
          ? 3 - sample[32]
          : Math.round(1.5 - sample[30] * 100);
      const center = active[0].clone().lerp(active[1], distance / 0.33);
      const lift = contact.position.z - center.z - stringRadius - hairRadius;
      let height = -Infinity;
      function span(segment, start, end) {
        const v = end.clone().sub(start);
        segment.position.copy(start).lerp(end, 0.5);
        segment.scale.y = v.length();
        segment.quaternion.setFromUnitVectors(Y, v.normalize());
      }
      lines.forEach((line, i) => {
        const stops = i === pressed ? seated : [];
        const point = ({ x, depth }) => {
          const v = line[1].clone().lerp(line[0], (148 - x) / 154);
          v.z -= depth * scale;
          return v;
        };
        const first = stops.length
          ? point(stops[0])
          : line[1].clone().lerp(line[0], 0.25);
        const last = stops.length > 1 ? point(stops.at(-1)) : first;
        span(spans[3 * i], line[0], first);
        span(spans[3 * i + 1], line[1], last);
        const link = spans[3 * i + 2];
        link.visible = stops.length > 1;
        if (link.visible) span(link, first, last);
        const p = line[0]
          .clone()
          .lerp(first, (distance * scale) / (first.x + 6));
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
      if (!four) {
        const x = homes[i] - 114;
        ball(palm, x, 10, 13, 4.8, B);
        rod(palm, [x, 10, 13], [x, 14, 30], 3.6, W);
        box(palm, x, 20, 30, 6.5, 18, 5.8, 2.4, W);
        box(palm, x, 28.6, 30, 10, 4, 3, 1.3, K);
      }
      const sled = joint(violin, 0, 0, 0),
        tip = joint(sled, 0, 0, 0);
      sled.name = "finger" + i;
      tip.name = "stop" + i;
      if (!four) {
        box(sled, 0, 0, 34, 5.2, 5.2, 6, 1.6, B);
        cyl(sled, 0, 0, 30.8, 2.2, 2, G, "z");
        rod(tip, [0, 0, 0], [0, 0, 8.7], 0.91, S);
      }
      const skin = joint(tip, 0, 0, 0);
      skin.name = "skin" + i;
      ball(skin, 0, 0, 0, 1.4, physical ? 0xd6773a : K);
      plungers.push({
        sled,
        tip,
        skin,
        pose: four ? articulatedFinger(i) : null,
      });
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
    let a = link(body, sign * 83, rig ? 160 : 161, rig ? 8 : 0);
    cyl(a, 0, 0, 0, 29, 38, W, "x");
    cyl(a, sign * 8, 0, 0, 29.4, 3.3, G, "x");
    servo(a, 20 * sign, 0, 0, 28, sign > 0 ? "x" : "-x", true);
    const side = sign < 0 ? 0 : 1;
    const [L, R] = rig
      ? rig.lengths[side].map((x) => x * rig.scale)
      : sign > 0
        ? [118, 116]
        : four
          ? [142, 157]
          : [129, 145];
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
    ball(
      wr,
      0,
      0,
      0,
      rig && (sign === 1 || hand.grip)
        ? rig.scale * 0.022
        : hand && sign === 1
          ? 12
          : dex && sign === 1
            ? 14.4
            : 17,
      D,
    );
    const bearing =
      rig && (sign === 1 || hand.grip)
        ? (rig.scale * 0.022) / 17
        : hand && sign === 1
          ? 12 / 17
          : 1;
    cyl(wr, 0, 0, 0, 14 * bearing, 21 * bearing, S, "x");
    ball(wr, 0, 0, 7 * bearing, 11 * bearing, B);
    if (rig) {
      // Project the recorded joint centres. Normalize only the chord error
      // between consecutive 100 Hz samples. No pole-vector IK on this path.
      const mat = (rows) =>
        new T.Matrix4().set(
          ...rows[0],
          0,
          ...rows[1],
          0,
          ...rows[2],
          0,
          0,
          0,
          0,
          1,
        );
      const view = mat(rig.stage).transpose();
      const point = (xyz) =>
        V(...xyz)
          .multiplyScalar(rig.scale)
          .applyMatrix4(view)
          .add(V(...rig.origin));
      const start = point(rig.shoulders[side]);
      const basis = mat(rig.bases[side]);
      const axis = V(...rig.bases[side][1]);
      const local = new T.Matrix4();
      // The stage is mirrored. Swapping local X and Y makes a right-handed
      // frame again and aligns a Y-axis cylinder with the physical X link.
      const swap = mat([
        [0, 1, 0],
        [1, 0, 0],
        [0, 0, 1],
      ]);
      const orient = (obj, m) =>
        obj.quaternion.setFromRotationMatrix(local.multiplyMatrices(m, swap));
      return (h) => {
        const i = rig.start + 14 + side * 6;
        const mid = point(h.slice(i, i + 3))
          .sub(start)
          .setLength(L)
          .add(start);
        const end = point(h.slice(i + 3, i + 6))
          .sub(mid)
          .setLength(R)
          .add(mid);
        el.position.copy(mid);
        wr.position.copy(end);
        upper(start.toArray(), mid.toArray());
        lower(mid.toArray(), end.toArray());
        const k = rig.start + 7 * side;
        const [yaw, lift, twist, flex, bend, dev, roll] = h.slice(k, k + 7);
        const m = view.clone().multiply(basis);
        const rot = new T.Matrix4();
        m.multiply(rot.makeRotationZ(yaw))
          .multiply(rot.makeRotationY(-lift))
          .multiply(rot.makeRotationX(twist));
        orient(upper.link, m);
        m.multiply(rot.makeRotationY(flex));
        orient(el, m);
        orient(lower.link, m);
        m.multiply(rot.makeRotationY(rig.offsets[side] + bend))
          .multiply(rot.makeRotationZ(dev))
          .multiply(rot.makeRotationAxis(axis, roll));
        orient(wr, m);
      };
    }
    return (end, pole, approach) => {
      const start = [sign * 83, 160, 8];
      const dir = axis(start, end),
        d = dir.length();
      if (d >= L + R || d <= Math.abs(L - R))
        throw Error("wrist unreachable: " + d);
      dir.normalize();
      const along = (L * L - R * R + d * d) / (2 * d);
      // The elbow moves on a circle around the shoulder-wrist line.
      // Project the reverse palm direction onto its plane to minimize
      // the bend at the wrist without stretching either arm link.
      const ortho = approach ? approach.negate() : axis(start, pole);
      ortho.addScaledVector(dir, -ortho.dot(dir));
      if (ortho.lengthSq() < 1e-10) {
        ortho.copy(axis(start, pole));
        ortho.addScaledVector(dir, -ortho.dot(dir));
      }
      ortho.normalize();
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
  function follow(s, measured) {
    if (rig) {
      holdBow(measured);
      right(measured);
      left(measured);
      return;
    }
    let u = body.worldToLocal(fist.localToWorld(V(-19, 0, -4))).toArray(),
      v = body.worldToLocal(palm.localToWorld(wristMount.clone())).toArray();
    right(u, [-104, 49, 72 + 5 * s]);
    const approach =
      palmAxis &&
      body
        .worldToLocal(palm.localToWorld(wristMount.clone().add(palmAxis)))
        .sub(V(...v));
    left(v, [175, 80, 66], approach);
  }
  // Independent industrial arm with reinforced power cable and rotary wrist.
  let base = link(plinth(-384, 102, rig ? 41 : 38, true), 0, rise, 0);
  box(base, 0, 83, -5, 63, 49, 49, 11, W);
  box(base, -31, 37, -2, 12, 21, 18, 3, K);
  if (rig) {
    rod(base, [-33, 34, -6], [-80, 14, -6], 3, D);
    rod(base, [-80, 14, -6], [-80, 34, -6], 3, D);
  }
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
  let shoulder = link(root, -384, 100 + rise, 102);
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
  const boom = link(root, 285, 290 + rise, 41);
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
  // Route the XLR from the rear socket to a strain relief at the lower pivot.
  cyl(boom, 56, 0, 0, 6, 11, D, "x");
  cyl(boom, 64, 0, 0, 4.4, 7, K, "x", 2.8);
  const mount = boom.localToWorld(V(24, -45, 0)).toArray(),
    hinge = [435, 348 + rise, 38],
    end = [523, 113 + rise, 31];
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
  // The two boom links terminate on the same yoke. Its weighted foot
  // sits on the studio floor at y = 0, independent of the camera crop.
  const stand = link(root, end[0], 0, end[2]);
  stand.userData.micStand = true;
  cyl(stand, 0, 1.5, 0, 46, 3, K, "y", 46, 72).userData.micFoot = true;
  cyl(stand, 0, 6.5, 0, 47, 7, B, "y", 45.5, 72);
  cyl(stand, 0, 10.5, 0, 45.5, 1, S, "y", 45, 72);
  cyl(stand, 0, 13, 0, 45, 4, D, "y", 39, 72);
  cyl(stand, 0, 18, 0, 16, 6, B, "y", 12);
  cyl(stand, 0, 23, 0, 12, 4, K);
  cyl(stand, 0, 25, 0, 11.5, 1.5, brass);
  cyl(stand, 0, 47, 0, 9.5, 44, B);
  cyl(stand, 0, 67, 0, 11.2, 10, K);
  cyl(stand, 0, 71, 0, 11.4, 1.5, S);
  cyl(stand, 0, 83, 0, 7, 22, S);
  cyl(stand, 0, 94, 0, 9, 10, B);
  box(stand, 0, end[1] - 6.5, 0, 16, 26, 10, 4, B);
  cyl(stand, 11, 66, 0, 3.1, 11, S, "x");
  cyl(stand, 17, 66, 0, 6, 6, D, "x", 6, 12);
  for (const z of [-1, 1]) {
    rod(stand, [0, 93, 6 * z], [0, end[1], 6 * z], 3, D);
    cyl(stand, 0, end[1], 7 * z, 5, 3.4, S, "z");
  }
  wire(
    root,
    [
      boom.localToWorld(V(67, 0, 0)).toArray(),
      [360, 315 + rise, 45],
      [373, 290 + rise, 52],
      [415, 329 + rise, 49],
      [441, 337 + rise, 47],
      [481, 220 + rise, 46],
      [522, 114 + rise, 43],
      [509, 83, 35],
      [510, 42, 31],
      [509, 14, 31],
    ],
    1.78,
    K,
    78,
  );
  // A separate lead exits the base. Horizontal end tangents keep the
  // cable on the ground without dipping through it.
  cyl(stand, 46, 7, 0, 3.7, 8, B, "x");
  const lead = new T.CubicBezierCurve3(
    V(50, 7, 0),
    V(58, 7, 0),
    V(59, 1.7, 0),
    V(67, 1.7, 0),
  );
  shape(stand, new T.TubeGeometry(lead, 16, 1.7, 10, false), K);
  wire(
    stand,
    [
      [67, 1.7, 0],
      [84, 1.7, 0],
      [123, 1.7, -18],
      [162, 1.7, -69],
      [217, 1.7, -88],
      [312, 1.7, -85],
    ],
    1.7,
    K,
    64,
  );
  cyl(stand, 317, 3.3, -85, 3.3, 13, D, "x");
  cyl(stand, 327, 3.3, -85, 2.9, 8, S, "x");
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
