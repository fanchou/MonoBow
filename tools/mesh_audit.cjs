// Internal surface audit. Uses original part triangles and visible world poses.
const fs = require("fs"),
  path = require("path");
const web = path.resolve(__dirname, "../monobow/web");
const T = require(web + "/vendor/three.min.js");
const { MeshBVH } = require("three-mesh-bvh");
const edit = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
T.WebGLRenderer = class {
  setClearColor() {}
};
const src = ["sculpt", "director"]
  .map((n) => fs.readFileSync(web + "/" + n + ".js", "utf8"))
  .join("\n");
const instance = new Function(
  "THREE",
  "edit",
  src + ";return setupStudio(null)",
)(T, edit);
const { scene, pose } = instance;
const parts = {},
  groups = {};
pose(0, 1, { az: 0, el: 0, zoom: 1 });
scene.updateMatrixWorld(true);
function collect(obj, parent) {
  if (obj.name) {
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
  const geo = name === "lash" ? groups[name].geometry : merge(parts[name]);
  geo.computeBoundingBox();
  meshes[name] = {
    geo,
    bvh: new MeshBVH(geo),
    box: new T.Box3(),
    mat: groups[name].matrixWorld,
  };
}
const pairs = [],
  names = Object.keys(meshes).sort();
for (const a of names) for (const b of names) if (a < b) pairs.push([a, b]);
// Only fixed mounts, bearings and directly joined surfaces. No fingers,
// hand/instrument, striker/robot or hair/string pair may be skipped.
const exclude = new Set(
  `
base-lever base-shoulder lever-shoulder elbow-handle elbow-lever
handle-lash lash-tuft body-head body-pedestal boom-root
bow-fist bow-hair finger0-palm finger1-palm finger2-palm finger3-palm
body-bowShoulder body-bowUpper bowShoulder-bowUpper
bowElbow-bowFore bowElbow-bowUpper bowFore-bowUpper bowFore-bowWrist
bowWrist-fist bowFore-fist
body-neckShoulder body-neckUpper neckShoulder-neckUpper
neckElbow-neckFore neckElbow-neckUpper neckFore-neckUpper neckFore-neckWrist
neckWrist-palm neckFore-palm
string0-violin string1-violin string2-violin string3-violin
`
    .trim()
    .split(/\s+/),
);
for (const key of exclude)
  if (!pairs.some(([a, b]) => a + "-" + b === key))
    throw Error("Missing assembly " + key);
function cylinder(name, i) {
  const { mat, g } = parts[name][i];
  const transform = groups[name].matrixWorld.clone().multiply(mat);
  const h = g.parameters.height / 2;
  return {
    a: new T.Vector3(0, -h, 0).applyMatrix4(transform),
    b: new T.Vector3(0, h, 0).applyMatrix4(transform),
    r: g.parameters.radiusTop,
  };
}
function clearance(hair, string) {
  const axis = hair.b.clone().sub(hair.a),
    len = axis.length();
  const ray = new T.Ray(hair.a, axis.normalize()),
    hit = new T.Vector3();
  const d = ray.distanceSqToSegment(string.a, string.b, hit);
  if (hit.distanceTo(hair.a) > len) return Infinity;
  return Math.sqrt(Math.max(0, d)) - hair.r - string.r;
}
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
const nearOnly = process.argv.includes("--near");
const fps = edit.fps;
const ticks = new Set();
for (let i = 0; !nearOnly && i < Math.round(edit.duration * fps); i++)
  ticks.add(i);

let samples = 0,
  frames = 0,
  checks = 0,
  tangent = 0;
const impacts = edit.takes.map((r) => r.event.impact).filter(Number.isFinite);
const touches = [];
function intersectsTriangles(a, b) {
  return a.intersectsTriangle(b);
}
const callbacks = { intersectsTriangles };
for (const hit of impacts) {
  for (let k = -8 * 8; k <= 8 * 8; k++) ticks.add(hit + k / 8);
}
for (const i of [...ticks].sort((a, b) => a - b)) {
  samples++;
  if (Number.isInteger(i)) frames++;
  pose(i / edit.fps, 1, { az: 0, el: 0, zoom: 1 });
  scene.updateMatrixWorld(true);
  meshes.lash.geo.computeBoundingBox();
  meshes.lash.bvh.refit();
  for (const [name, m] of Object.entries(meshes)) {
    m.box.copy(m.geo.boundingBox).applyMatrix4(m.mat);
    if (m.box.min.y < 0) {
      const v = new T.Vector3(),
        pos = m.geo.attributes.position;
      let low = Infinity;
      for (let k = 0; k < pos.count; k++)
        low = Math.min(
          low,
          v.fromBufferAttribute(pos, k).applyMatrix4(m.mat).y,
        );
      if (low < -0.001) record("floor-" + name, low, i);
    }
  }
  for (const [a, b] of pairs) {
    const key = a + "-" + b;
    if (exclude.has(key)) continue;
    const A = meshes[a],
      B = meshes[b];
    checks++;
    if (!A.box.intersectsBox(B.box)) continue;
    M.copy(A.mat).invert().multiply(B.mat);
    if (A.bvh.bvhcast(B.bvh, M, callbacks)) {
      const hit = (result[key] ??= { frames: 0, first: i, last: i });
      hit.frames++;
      hit.last = i;
    }
  }
  for (let name of ["bowUpper", "bowFore", "neckUpper", "neckFore"])
    record(name, groups[name].scale.y, i);
  const line = meshes.lash.geo.attributes.position;
  let last = null,
    length = 0;
  for (let k = 0; k < line.count; k += 8) {
    const v = new T.Vector3()
      .fromBufferAttribute(line, k)
      .lerp(new T.Vector3().fromBufferAttribute(line, k + 4), 0.5);
    if (last) length += last.distanceTo(v);
    last = v;
  }
  record("lashLength", length, i);
  const hair = [0, 1, 2].map((j) => cylinder("hair", j));
  for (let j = 0; j < 4; j++) {
    const string = cylinder("string" + j, 1);
    const gap = Math.min(...hair.map((h) => clearance(h, string)));
    record("hairGap" + j, gap, i);
    if (j === 1 && Math.abs(gap) < 0.0001) tangent++;
  }
  const tip = instance.tip.getWorldPosition(new T.Vector3());
  const shoulder = instance.shoulder.getWorldPosition(new T.Vector3());
  if (tip.distanceTo(shoulder) < 0.0001) touches.push(i);
}
const errors = [];
if (Object.keys(result).length) errors.push("intersecting surfaces");
if (Object.keys(ranges).some((k) => k.startsWith("floor-")))
  errors.push("below floor");
if (touches.join() !== impacts.join()) errors.push("incorrect shoulder timing");
if (!nearOnly && !tangent) errors.push("bow missed string");
for (const [key, r] of Object.entries(ranges)) {
  if (key.startsWith("hairGap") && r.min < (key === "hairGap1" ? -1e-4 : 0))
    errors.push(key);
  if (key.endsWith("Upper") || key.endsWith("Fore")) {
    if (r.min !== 1 || r.max !== 1) errors.push(key);
  }
  if (key === "lashLength" && (r.min < 215.999 || r.max > 216.001))
    errors.push(key);
}
console.log(
  JSON.stringify(
    {
      frames,
      samples,
      checks,
      groups: names.length,
      assemblyPairs: exclude.size,
      result,
      ranges,
      tangent,
      touches,
      errors,
    },
    null,
    1,
  ),
);
if (errors.length) process.exitCode = 1;
