// Export exactly the same mesh batches, lighting, morph & poses as the viewer.
const fs = require("fs"),
  path = require("path");
const web = path.resolve(__dirname, "../monobow/web");
const THREE = require(web + "/vendor/three.min.js");
const edit = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
let cameraSun;
THREE.WebGLRenderer = class {
  setClearColor() {}
  setRenderTarget() {}
  render(scene, camera) {
    if (camera.isOrthographicCamera) cameraSun = camera;
  }
};
const load = (name) => fs.readFileSync(web + "/" + name + ".js", "utf8");
const { studio, vshader, fshader } = new Function(
  "THREE",
  "edit",
  load("sculpt") +
    load("director") +
    ";return {studio:setupStudio(null),vshader,fshader}",
)(THREE, edit);
const { scene, camera } = studio;
studio.draw();
const nodes = [];
scene.traverse((o) => {
  if (o.isMesh) nodes.push(o);
});
function send(b) {
  let buf = Buffer.from(b.buffer, b.byteOffset, b.byteLength);
  while (buf.length) {
    let n = fs.writeSync(1, buf);
    buf = buf.subarray(n);
  }
}
const mat = (m) => m.toArray();
const sendJson = (o) => {
  const packet = Buffer.from(JSON.stringify(o));
  send(new Uint32Array([packet.length]));
  send(packet);
};
const types = ["position", "normal", "tint", "wood"];
const index = (node) => node.geometry.index.array;
sendJson({
  sun: mat(scene.overrideMaterial.uniforms.sun.value),
  vshader,
  fshader,
  sizes: nodes.map((o) => [
    o.geometry.attributes.position.count,
    index(o).length,
  ]),
});
function attr(o) {
  for (const n of types) send(o.geometry.attributes[n].array);
}
for (const o of nodes) {
  send(new Uint32Array(index(o)));
  attr(o);
}
function visible(o) {
  return !o || (o.visible && visible(o.parent));
}
for (let t of edit.movieTimes) {
  studio.pose(t, 0, { az: 0, el: 0, zoom: 1 });
  scene.updateMatrixWorld(true);
  sendJson({
    t,
    models: nodes.map((o) => (visible(o) ? mat(o.matrixWorld) : null)),
    view: mat(camera.matrixWorldInverse),
    proj: mat(camera.projectionMatrix),
  });
  attr(nodes.at(-1));
}
