// Internal surface audit. Uses original part triangles and visible world poses.
const fs = require("fs"),
  path = require("path");
const web = path.resolve(__dirname, "../monobow/web");
const T = require(web + "/vendor/three.min.js");
const { MeshBVH } = require("three-mesh-bvh");
// Read the same recorded samples as the page. Omit the long PCM string.
function payload(file) {
  const html = fs.readFileSync(file);
  const marker = 'id="payload" type="application/json">';
  const start = html.indexOf(marker) + marker.length;
  const pcm = html.indexOf('"pcm":"', start) + 7;
  const end = html.indexOf("</script>", start);
  if (start < marker.length || pcm < start || end < pcm)
    throw Error("Missing replay");
  return JSON.parse(
    html.toString("utf8", start, pcm) +
      html.toString("utf8", html.indexOf('"', pcm), end),
  );
}
const DATA = payload(process.argv[2]);
const rig = DATA.hand_geometry?.arms;
if (!rig || !DATA.passed) throw Error("Expected a certified dual-arm replay");
const page = fs.readFileSync(web + "/melody.js", "utf8");
T.WebGLRenderer = class {
  setClearColor() {}
};
const src = ["sculpt", "director"]
  .map((n) => fs.readFileSync(web + "/" + n + ".js", "utf8"))
  .join("\n");
const { scene, pose, cue, leftSample, edit, tip, shoulder } = new Function(
  "THREE",
  "DATA",
  src +
    page.slice(page.indexOf("function dataBytes("), page.indexOf("const edit =")) +
    "const edit={takes, fps, melody:true, physical:true, violin:true, dexterous:true, hand_geometry:DATA.hand_geometry}; return {...setupStudio(null),edit,cue,leftSample}",
)(T, DATA);
const parts = {},
  groups = {};
pose(0, 1, { az: 0, el: 0, zoom: 1 });
scene.updateMatrixWorld(true);
function collect(obj, parent) {
  if (obj.name) {
    // Multiple strings have segments of the same name, each with its
    // own transform. Keep each in its own coordinate system.
    if (groups[obj.name]) obj.name += "_" + obj.id;
    parent = obj;
    groups[obj.name] = obj;
  }
  if (obj.userData.part) {
    const g = obj.userData.part.geo;
    if (!parent) throw Error("Missing part name");
    (parts[parent.name] ??= []).push({
      g,
      mat: parent.matrixWorld.clone().invert().multiply(obj.matrixWorld),
    });
  }
  obj.children.forEach((o) => collect(o, parent));
}
collect(scene, null);
function merge(parts) {
  const pts = [],
    idx = [],
    v = new T.Vector3();
  for (const { g, mat } of parts) {
    const offset = pts.length / 3;
    const p = g.attributes.position;
    for (let k = 0; k < p.count; k++) {
      v.fromBufferAttribute(p, k).applyMatrix4(mat);
      pts.push(v.x, v.y, v.z);
    }
    if (g.index) for (let i of g.index.array) idx.push(offset + i);
    else for (let k = 0; k < p.count; k++) idx.push(offset + k);
  }
  let geo = new T.BufferGeometry();
  geo.setAttribute("position", new T.Float32BufferAttribute(pts, 3));
  geo.setIndex(idx);
  return geo;
}
const meshes = {};
for (const name of Object.keys(groups)) {
  const geo =
    name === "lash" ? groups[name].geometry : parts[name] && merge(parts[name]);
  if (!geo) continue;
  geo.computeBoundingBox();
  meshes[name] = {
    geo,
    bvh: new MeshBVH(geo, {maxLeafTris: 3}),
    box: new T.Box3(),
    mat: groups[name].matrixWorld,
  };
}
// Each rigid group has been merged into its own BVH. Avoid updating
// thousands of decorative mesh leaves per frame during the audit.
const moving = new Set();
for (const obj of Object.values(groups)) {
  for (let o = obj; o; o = o.parent) moving.add(o);
}
function prune(o) {
  o.children = o.children.filter((child) => moving.has(child));
  o.children.forEach(prune);
}
prune(scene);
const pairs = [],
  names = Object.keys(meshes).sort();
const arm = /^(bow|neck)(Upper|Fore|Wrist|Elbow)$/;
// Adjacent links share bearings and fitted end caps.
const mounts = new Set(
  `
body-bowUpper bowShoulder-bowUpper bowElbow-bowFore bowElbow-bowUpper
bowFore-bowUpper bowFore-bowWrist bowWrist-fist bowFore-fist
body-neckUpper neckShoulder-neckUpper neckElbow-neckFore neckElbow-neckUpper
neckFore-neckUpper neckFore-neckWrist neckWrist-palm neckFore-palm
`
    .trim()
    .split(/\s+/),
);
if (names.filter((n) => arm.test(n)).length !== 8)
  throw Error("Missing arm mesh");
for (const a of names)
  for (const b of names)
    if (a < b && (arm.test(a) || arm.test(b)) && !mounts.has(a + "-" + b))
      pairs.push([a, b]);
// The shared waist moves the instrument with both hands. Also check the
// swept volume against the stationary boom, the whip and the moving head.
for (const a of ["boom", "lash", "tuft"])
  for (const b of ["head", "body", "violin", "bow", "hair", "fist", "palm",
                   "bowShoulder", "neckShoulder"])
    pairs.push([a, b]);
for (const b of ["violin", "bow", "hair", "fist"]) pairs.push(["head", b]);
for (const b of ["bow", "hair", "fist"]) pairs.push(["pedestal", b]);
// The base and distal link share a hinge. Contact of the distal pads
// against the frog is checked at 4 kHz by the simulator.
const grip = DATA.hand_geometry.grip;
const digits = names.filter((n) => /^grip(Base|Curl)[0-4]$/.test(n));
if (grip) {
  if (digits.length !== 10) throw Error("Missing right-hand links");
  for (const a of digits) {
    for (const b of ["head", "body", "hair", "violin", "palm", "pedestal",
                     "boom", "lash", "tuft", "bowShoulder", "neckShoulder"])
      pairs.push([a, b]);
    if (a.startsWith("gripBase")) pairs.push([a, "bow"]);
    else pairs.push([a, "fist"]);
    for (const b of digits)
      if (a < b && a.at(-1) !== b.at(-1)) pairs.push([a, b]);
  }
}
if (DATA.hand_geometry.free_bow) {
  for (const a of ["bow", "fist", "hair"]) {
    for (const b of ["violin", "body", "palm"]) pairs.push([a, b]);
  }
}
if (DATA.pickup) {
  const rack = ["rack", ...Object.keys(DATA.hand_geometry.rack).map(k => "rack_" + k)];
  for (const part of rack) {
    if (!meshes[part]) throw Error("Missing rack mesh " + part);
    for (const obj of ["bow", "hair", "body", "head", "violin", "palm", "fist",
                       "boom", "lash", "tuft", ...digits])
      pairs.push([part, obj]);
  }
}
// The soft pressure markers (pressureN) are UI overlays. The rigid
// phalanges, fingertip skins and the thumb pad are real scene geometry.
const leftLinks = names.filter(n => /^(proximal|middle|distal|skin)[0-4]$|^thumbPad$/.test(n));
const fingerIndex = n => n === "thumbPad" ? 4 : Number(n.at(-1));
if (grip && DATA.pickup) {
  if (leftLinks.length !== 20) throw Error("Missing left-hand geometry");
  for (const a of leftLinks) {
    for (const b of leftLinks)
      if (a < b && fingerIndex(a) !== fingerIndex(b)) pairs.push([a, b]);
    for (const b of ["head", "body", "bow", "hair", "fist", "boom", "lash",
                     "tuft", "rack", ...digits])
      pairs.push([a, b]);
    // Pads can press strings or the neck. The hard links must stay clear.
    if (!a.startsWith("skin") && a !== "thumbPad") pairs.push([a, "violin"]);
  }
}
const clearanceMm = { practice: {}, recoil: {}, recital: {} };
const result = {},
  M = new T.Matrix4(),
  ranges = {};
function record(name, value, frame) {
  if (!isFinite(value)) throw Error(name + " not finite");
  const a = (ranges[name] ??= {
    min: value,
    max: value,
    low: frame,
    high: frame,
  });
  if (value < a.min) {
    a.min = value;
    a.low = frame;
  }
  if (value > a.max) {
    a.max = value;
    a.high = frame;
  }
}
// AABB projections of several curled fingers overlap in world space. Test
// their local bounds as well before descending both triangle trees.
const localBox = new T.Box3(), inverse = new T.Matrix4();
// Reject disjoint triangle boxes in the same local frame before the
// expensive narrow-phase intersection test. Keep all touching boxes.
const triA = new T.Box3(), triB = new T.Box3();
function bounds(box,t) {
  return box.makeEmpty().expandByPoint(t.a).expandByPoint(t.b).expandByPoint(t.c);
}
const callbacks = {
  intersectsTriangles: (a,b) => bounds(triA,a).intersectsBox(bounds(triB,b)) && a.intersectsTriangle(b),
};
// Reject a long, thin part if no triangle on the other object can reach
// even its bounding box. Transform the hierarchy into the narrow frame.
// Expand the query slightly to preserve borderline contacts.
const testBox = new T.Box3(), tmpBox = new T.Box3(), tmpTri = new T.Triangle();
const castBox = {
  intersectsBounds: box => tmpBox.copy(box).applyMatrix4(M).intersectsBox(testBox),
  intersectsTriangle: tri => {
    tmpTri.copy(tri);
    tmpTri.a.applyMatrix4(M);
    tmpTri.b.applyMatrix4(M);
    tmpTri.c.applyMatrix4(M);
    return testBox.intersectsTriangle(tmpTri);
  },
};
// For near-rigid pairs, certify separation over a neighbourhood of poses.
// In B's local frame, motion of every point of A is bounded by the largest
// displacement of a corner of its local box (affine motion, convex norm).
const exhaustive = process.argv.includes("--exhaustive");
const lastClear = new Map(), oldPoint = new T.Vector3(), newPoint = new T.Vector3();
function stillClear(key, A, B, transform) {
  const cache = lastClear.get(key);
  const { min, max } = A.geo.boundingBox;
  if (cache) {
    let clear = true;
    for (let j = 0; j < 8; j++) {
      oldPoint.set(j & 1 ? min.x : max.x, j & 2 ? min.y : max.y, j & 4 ? min.z : max.z);
      newPoint.copy(oldPoint).applyMatrix4(transform);
      if (oldPoint.applyMatrix4(cache.pose).distanceTo(newPoint) >= cache.radius) {
        clear = false;
        break;
      }
    }
    if (clear) return true;
  }
  A.geo.boundsTree = A.bvh;
  const hit = B.bvh.closestPointToGeometry(A.geo, transform, {}, null, 0, 1);
  const radius = Math.min(hit?.distance ?? 1, 1) - 1e-4;
  if (!(radius > 0)) return false;
  lastClear.set(key, { pose: transform.clone(), radius });
  return true;
}
const feedback = { contacts: 0, recoils: 0, rebounds: 0, resets: 0 };
let checks = 0,
  frames = 0,
  final = 0;
const v = () => new T.Vector3();
const trans = new T.Matrix3().set(...rig.stage.flat()).transpose();
const point = (p) =>
  v()
    .set(...p)
    .applyMatrix3(trans)
    .multiplyScalar(rig.scale)
    .add(v().set(...rig.origin));
const motions = [...edit.takes];
if (DATA.pickup) {
  const p = DATA.pickup;
  if (p.poses.length !== p.steps * 100 / p.hz || p.poses.length !== p.rest_N.length)
    throw Error("Incomplete pickup trace");
  motions.unshift({k: "pickup", left: p.poses});
}
for (const r of motions) {
  for (const h of r.left)
    for (let j = 0; j < 4; j++) {
      const [x, y, z] = edit.hand_geometry.knuckles[j],
        [u, w, t] = edit.hand_geometry.roots[j];
      const [yaw, base, middle, tip] = h.slice(95 + 4 * j, 99 + 4 * j);
      const met = Math.atan2(
        z - t,
        (u - x) * Math.cos(yaw) + (w - y) * Math.sin(yaw),
      );
      if (Math.max(base - met, middle, tip) > 0)
        throw Error("Finger hyperextension at trial " + r.k);
    }
}
const prep = DATA.pickup ? Math.round(DATA.pickup.steps / DATA.pickup.hz * edit.fps) : 0;
const release = DATA.pickup
  ? (DATA.pickup.last_support_step + 1) / DATA.pickup.hz
  : 0;
for (let i = -prep; i < DATA.frames; i++) {
  const time = i / edit.fps;
  if (i % 10000 === 0) console.error(i, "of", DATA.frames);
  const { r, phase, dt } = cue(time);
  const hand = leftSample(r, i < 0 ? time : phase * dt);
  if (i >= 0) frames++;
  if (r.run) final++;
  pose(time, 1, { az: 0, el: 0, zoom: 1 });
  scene.updateMatrixWorld(true);
  const { impact, ready } = r.event;
  const roll = groups.body.parent.rotation.z * 180 / Math.PI;
  const touch = tip.getWorldPosition(v()).distanceTo(shoulder.getWorldPosition(v())) < 1e-4;
  if (touch !== (i === impact)) throw Error("Whip contact timing at " + i);
  if (touch) feedback.contacts++;
  if ((impact == null || i <= impact || i >= ready) && Math.abs(roll) > 1e-7)
    throw Error("Unexpected waist motion at " + i);
  if (i === impact + 7) {
    if (!(roll < -6)) throw Error("Missing recoil at " + i);
    feedback.recoils++;
  }
  if (i === impact + 25) {
    if (!(roll > 0)) throw Error("Missing rebound at " + i);
    feedback.rebounds++;
  }
  if (impact != null && i === ready) feedback.resets++;
  record("waistDeg", roll, i);
  if (grip) {
    if (impact != null && !r.waist) throw Error("Missing waist response");
    if (r.waist && i >= impact && i < ready &&
        Math.abs(roll - r.waist.angles[i - impact][1] * 180 / Math.PI) > 1e-6)
      throw Error("Mismatched waist pose at " + i);
    for (let j = 0; j < 10; j++) {
      const name = (j % 2 ? "gripCurl" : "gripBase") + Math.floor(j / 2);
      const q = groups[name].rotation.y;
      if (Math.abs(q - hand[grip.start + j]) > 1e-7 || Math.abs(q) > .32)
        throw Error("Mismatched grip at " + i);
      record("gripHingeDeg", q * 180 / Math.PI, i);
    }
    const f = hand.slice(grip.start + 10, grip.start + 15);
    const opposition = Math.min(f[4], f[0] + f[1] + f[2] + f[3]);
    record("sampledOppositionN", opposition, i);
    if (r.run && !(opposition > 0)) throw Error("Released bow at " + i);
  }
  if (DATA.hand_geometry.free_bow) {
    // Reconstruct the wrist from the unconstrained bow + measured grasp.
    // Compare it with the independent right-arm endpoint, even in recoil.
    const wrist = groups.bowWrist.getWorldPosition(v());
    const socket = groups.fist.localToWorld(v().set(-35, 0, 2));
    const mismatch = socket.distanceTo(wrist);
    record("graspConnectionMm", mismatch, i);
    if (mismatch > 0.25) throw Error("Right wrist separated at " + i + " " + mismatch);
  }
  for (const [side, id] of ["bow", "neck"].entries()) {
    const elbow = groups[id + "Elbow"],
      wrist = groups[id + "Wrist"];
    const p = rig.start + 14 + 6 * side;
    const a = point(rig.shoulders[side]),
      b = elbow.position,
      c = wrist.position;
    const degrees =
      (a.clone().sub(b).negate().angleTo(c.clone().sub(b)) * 180) / Math.PI;
    const measured = (hand[rig.start + side * 7 + 3] * 180) / Math.PI;
    if (!(measured > 0 && Math.abs(measured - degrees) < 0.25))
      throw Error("Elbow mismatch at " + i);
    record(id + "ElbowDeg", degrees, i);
    for (const [j, pos] of [b, c].entries()) {
      const gap = pos.distanceTo(point(hand.slice(p + j * 3, p + j * 3 + 3)));
      record(id + "InterpolationMm", gap, i);
      if (gap > 0.25) throw Error("Detached link at " + i + " " + gap);
    }
    if (side === 1) {
      const W = wrist.getWorldPosition(v());
      const axis = groups.proximal1
        .getWorldPosition(v())
        .lerp(groups.proximal2.getWorldPosition(v()), 0.5)
        .sub(W);
      const angle =
        (W.sub(elbow.getWorldPosition(v())).angleTo(axis) * 180) / Math.PI;
      record("palmAngleDeg", angle, i);
      if (angle > 20) throw Error("Bent wrist at " + i);
    }
  }
  // The recorded arms hold their local angles while the mount recoils.
  meshes.lash.geo.computeBoundingBox();
  meshes.lash.bvh.refit();
  const clearance = r.run
    ? clearanceMm.recital
    : impact != null && i > impact && i < ready
      ? clearanceMm.recoil
      : clearanceMm.practice;
  for (const [name, m] of Object.entries(meshes)) {
    m.box.copy(m.geo.boundingBox).applyMatrix4(m.mat);
    // A rotated bounding box gives a lower bound. Only visit vertices
    // when a new minimum or a floor crossing is still possible.
    const watch = name === "bow" || name === "fist" || name === "bowWrist";
    const best = watch ? (clearance[name]?.min ?? Infinity) : 0;
    if (m.box.min.y < Math.max(best, 0)) {
      const v = new T.Vector3(),
        pos = m.geo.attributes.position;
      let low = Infinity;
      for (let k = 0; k < pos.count; k++)
        low = Math.min(
          low,
          v.fromBufferAttribute(pos, k).applyMatrix4(m.mat).y,
        );
      if (watch && low < best)
        clearance[name] = { min: low, frame: i, note: r.index + 1 };
      if (low < -0.001) record("floor-" + name, low, i);
    }
  }
  for (const [a, b] of pairs) {
    // Only the designated physical contact surfaces may touch the bow during
    // the initial pickup. MuJoCo audits their depths and release at 4 kHz.
    if (i < 0 && (i + prep) / edit.fps <= release
      && ((a === "rack_ledge" && b === "hair") ||
          ((a === "rack_saddle" || a === "rack_heel") && b === "bow"))) continue;
    const key = a + "-" + b;

    const A = meshes[a],
      B = meshes[b];
    checks++;
    if (!A.box.intersectsBox(B.box)) continue;
    M.copy(A.mat).invert().multiply(B.mat);
    if (!localBox.copy(B.geo.boundingBox).applyMatrix4(M).intersectsBox(A.geo.boundingBox))
      continue;
    inverse.copy(M).invert();
    if (!localBox.copy(A.geo.boundingBox).applyMatrix4(inverse).intersectsBox(B.geo.boundingBox))
      continue;
    if (!exhaustive && a === "hair" && b === "violin") {
      testBox.copy(A.geo.boundingBox).expandByScalar(1e-5);
      if (!B.bvh.shapecast(castBox)) continue;
    }
    if (!exhaustive &&
        ((a.startsWith("gripBase") && b === "bow") ||
         (a === "neckWrist" && b === "proximal4")) &&
        stillClear(key, A, B, inverse)) continue;
    if (A.bvh.bvhcast(B.bvh, M, callbacks)) {
      const hit = (result[key] ??= { frames: 0, first: i, last: i });
      hit.frames++;
      hit.last = i;
    }
  }
}
console.log(
  JSON.stringify(
    {
      frames, ...(prep ? { pickupFrames: prep } : {}), final, checks, feedback, lift: rig.lift, clearanceMm,
      ranges, intersections: result,
    },
    null,
    2,
  ),
);
if (
  !final ||
  Object.values(feedback).some(n => n !== edit.takes.filter(r => r.event.impact != null).length) ||
  Object.keys(result).length ||
  Object.keys(ranges).some((k) => k.startsWith("floor-"))
)
  process.exitCode = 1;
