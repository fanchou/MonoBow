// Batch by moving link, preserving positions on the original wood blanks for grain.
function compileStudio(scene) {
  const T = THREE,
    sets = new Map();
  scene.updateMatrixWorld(true);
  function visit(obj, link) {
    if (obj.userData.link) {
      link = obj;
      sets.set(link, []);
    }
    if (obj.userData.part) sets.get(link).push(obj);
    for (let child of obj.children) visit(child, link);
  }
  visit(scene, null);
  for (let [anchor, parts] of sets) {
    if (!parts.length) continue;
    let vertices = 0,
      indices = 0;
    for (const o of parts) {
      let g = o.userData.part.geo;
      vertices += g.attributes.position.count;
      indices += g.index ? g.index.count : g.attributes.position.count;
    }
    let G = new T.BufferGeometry(),
      k = 0,
      j = 0,
      idx = new Uint32Array(indices);
    for (let n of ["position", "normal", "tint", "wood"])
      G.setAttribute(
        n,
        new T.BufferAttribute(new Float32Array(3 * vertices), 3),
      );
    const inv = anchor.matrixWorld.clone().invert(),
      v = new T.Vector3();
    for (const o of parts) {
      const { geo: g, c, style } = o.userData.part,
        m = inv.clone().multiply(o.matrixWorld),
        nm = new T.Matrix3().getNormalMatrix(m);
      let n = g.attributes.position.count,
        off = k;
      for (let i = 0; i < n; i++, k++) {
        v.fromBufferAttribute(g.attributes.position, i);
        G.attributes.wood.setXYZ(k, v.x, v.y, style);
        v.applyMatrix4(m);
        G.attributes.position.setXYZ(k, v.x, v.y, v.z);
        v.fromBufferAttribute(g.attributes.normal, i).applyNormalMatrix(nm);
        G.attributes.normal.setXYZ(k, ...v);
        G.attributes.tint.setXYZ(
          k,
          (c >> 16) / 255,
          ((c >> 8) & 255) / 255,
          (c & 255) / 255,
        );
      }
      if (g.index) for (let a of g.index.array) idx[j++] = off + a;
      else for (let i = 0; i < n; i++) idx[j++] = i + off;
    }
    G.setIndex(new T.BufferAttribute(idx, 1));
    let a = new T.Mesh(G);
    anchor.add(a);
  }
}
const vshader = `
attribute vec3 tint;
attribute vec3 wood;
uniform mat4 sun;
varying vec3 N,C,M,P,shadowPos,world;
void main(){
 C=tint;
 M=wood;
 world=(modelMatrix*vec4(position,1.)).xyz;
 P=(modelViewMatrix*vec4(position,1.)).xyz;
 N=normalMatrix*normal;
 shadowPos=(sun*vec4(world,1.)).xyz*.5+.5;
 gl_Position=projectionMatrix*vec4(P,1.);
}`;
const fshader = `
uniform highp sampler2D shadow;
varying vec3 N,C,M,P,shadowPos,world;
float occ(vec2 off){
 float depth=texture2D(shadow,shadowPos.xy+off/1536.).x;
 return step(depth+.00154,shadowPos.z);
}
float occlusion(){
 if(any(greaterThan(abs(shadowPos.xy-.5),vec2(.49))))return 0.;
 return .25*(occ(vec2(.5,.5))+occ(vec2(-.5,.5))+occ(vec2(.5,-.5))+occ(vec2(-.5,-.5)));
}
float pwr(float x,float n){return pow(max(0.,x),n);}
vec3 floorShade(float ao){
 vec2 p=world.xz;
 float a=smoothstep(-760.,100.,p.y);
 vec3 c=mix(vec3(.985),vec3(.916,.932,.949),a);
 float r=length(p-vec2(35,0));
 float q=length(p-vec2(-384,102));
 vec2 g=abs(mod(p+vec2(1,0)+32.,64.)-32.);
 vec2 w=max(vec2(.52),fwidth(p));
 vec2 grid=1.-smoothstep(vec2(0.),w,g);
 float detail=max(grid.x,grid.y)*.015+max(grid.x*(1.-smoothstep(1.,5.,g.y)),grid.y*(1.-smoothstep(1.,5.,g.x)))*.091;
 float line=1.-smoothstep(0.,max(fwidth(r),.4),abs(r-112.));
 c-=a*(detail+.064*line*step(.0,sin(atan(p.y,p.x-35.)*23.)));
 c-=vec3(.098,.089,.06)*ao;
 float d1=length(max(abs(p-vec2(35.,0.))-vec2(59.,58.),vec2(0.)));
 float d2=length(max(abs(p-vec2(-384.,102.))-vec2(45.,41.),vec2(0.)));
 float d3=max(0.,length(p-vec2(523.,31.))-46.);
 float contact=min(min(d1,d2),d3);
 c-= .212*exp(-.092*contact)+.071*exp(-.000064*min(r*r,q*q));
 #ifdef LAB_STAGE
 float glow=exp(-dot(p,p)*.00000145);
 vec3 slate=mix(vec3(.09,.134,.19),vec3(.245,.296,.35),glow);
 slate+=.92*a*detail+.029*line;
 slate*=1.-.37*ao-.5*exp(-.061*contact);
 return slate;
 #else
 return c;
 #endif
}
void main(){
 float ao=occlusion();
 if(M.z>5.5){gl_FragColor=vec4(floorShade(ao),1.);return;}
 vec3 n=normalize(N),view=normalize(-P);
 if(!gl_FrontFacing)n=-n;
 vec3 l=normalize(vec3(-.65,.72,.48)),r=reflect(-view,n);
 vec3 base=C;
 float metal=float(base.r<.32 || abs(base.g-.62)<.017);
 float varnish=0.;
 if(M.z>.5 && M.z<2.5){
 float x=M.x,y=M.y;
 float phase=y*5.4+1.6*sin(.054*x+.17*y)+.57*sin(.22*y+.12*x)+.17*sin(.71*y+.4*x);
 float grain=.031*sin(phase)+.018*sin(phase*1.73)+.018*sin(y*2.3+.35*sin(.18*x))+.028*sin(y*.97+.17*sin(.4*x));
 if(M.z<1.5){
  varnish=1.;
  if(M.z>1.1){
   // Quarter-sawn spruce with a warm centre, darker bouts and a fine joint.
   float cut=exp(-.0021*(x-4.)*(x-4.));
   float edge=max(abs(x)/79.,abs(y)/(48.-20.*cut));
   float amber=1.-smoothstep(.4,1.06,edge);
   float stripe=.026*sin(.31*x+.15*y)+.031*sin(.11*x-.04*y);
   stripe+=.023*sin(.57*x+.18*y+.5*sin(y*.36));
   base=mix(vec3(.47,.145,.048),vec3(.835,.41,.123),amber);
   base*=1.+grain+stripe+.016*sign(y)-.13*exp(-abs(y)*6.);
   base*=1.-.27*exp(-.030*(x+6.)*(x+6.)-.023*(abs(y)-12.)*(abs(y)-12.));
  }else{
   float curl=.39*x+.29*sin(y*.33)+.7*sin(.16*x+.31*y);
   base*=.96+grain+.095*sin(curl)+.055*sin(curl*1.84);
  }
 }else base*=.92+grain*.65;
 }
 float diff=.723+.198*max(dot(n,l),-.5)+.094*n.y+.105*max(n.z,.0);
 vec3 col=base*(diff+vec3(-.009,.001,.023)*(1.-dot(n,l)));
 float fre=pow(1.-clamp(dot(n,view),0.,1.),3.);
 float key=pwr(dot(r,normalize(vec3(-.7,.62,.45))),13.);
 float rim=pwr(dot(r,normalize(vec3(.75,.35,-.45))),8.);
 float strip=pwr(dot(r,normalize(vec3(.65,.45,.41))),50.);
 float skylight=smoothstep(.23,.34,r.y)*(1.-smoothstep(.7,.85,r.y));
 float spec=.046*skylight+.105*key+.24*rim+.18*strip+.15*fre;
 col+=vec3(.96,.982,1.)*(spec*(1.+varnish*.38)+.07*metal*rim);
 col+=vec3(.125,.091,.048)*pwr(dot(r,normalize(vec3(-.72,-.3,-.69))),12.);
 if(M.z>4.5){
 float noise=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
 col=base*diff+noise*.077+fre*.09+key*.018;
 } else if(M.z>3.5){gl_FragColor=vec4(C,1.);return;}
 else if(M.z>2.5)col+=vec3(.15,.38,.81)*pwr(dot(r,normalize(vec3(.35,-.6,.64))),16.);
 if(varnish>.5){
  // The curved top catches broad studio softboxes as the violin turns.
  float boxLight=pwr(dot(r,normalize(vec3(-.55,.56,.72))),18.);
  float lineLight=pwr(dot(r,normalize(vec3(-.15,.74,.68))),70.);
  float edgeLight=pwr(dot(r,normalize(vec3(.61,-.13,.8))),26.);
  float wash=pwr(dot(n,normalize(vec3(-.18,.36,.91))),26.);
  float glint=pwr(dot(n,normalize(vec3(-.30,.32,.9))),145.);
  float finish=.18*boxLight+.33*lineLight+.14*edgeLight+.16*wash+.23*glint;
  col+=vec3(.99,.92,.81)*(finish+.093*fre);
 }
 #ifdef LAB_STAGE
 col+=vec3(.07,.16,.18)*fre*(1.-base.r);
 #endif
 col*=1.-.18*ao;
 gl_FragColor=vec4(col,1.);
}`;
function setupStudio(canvas, lab = false) {
  const T = THREE,
    m = sculpt(
      typeof edit !== "undefined" && edit.melody,
      typeof edit !== "undefined" && edit.physical,
      typeof edit !== "undefined" && edit.violin,
      typeof edit !== "undefined" && edit.dexterous,
      typeof edit !== "undefined" && edit.hand_geometry,
    ),
    scene = m.scene;
  compileStudio(scene);
  let floor = new T.PlaneGeometry(18000, 18000);
  floor.rotateX(-Math.PI / 2);
  for (const [k, n] of [
    ["wood", 6],
    ["tint", 0],
  ])
    floor.setAttribute(
      k,
      new T.BufferAttribute(new Float32Array(12).fill(n), 3),
    );
  const floorMesh = new T.Mesh(floor);
  scene.add(floorMesh);
  const sun = new T.OrthographicCamera(-620, 620, 570, -570, 60, 2200);
  sun.position.set(-557, 1000, 340);
  sun.lookAt(0, 130, 0);
  sun.updateMatrixWorld();
  const target = new T.WebGLRenderTarget(1536, 1536);
  target.depthTexture = new T.DepthTexture(1536, 1536);
  const mat = new T.ShaderMaterial({
    vertexShader: vshader,
    fragmentShader: lab ? "#define LAB_STAGE\n" + fshader : fshader,
    side: T.DoubleSide,
    uniforms: {
      sun: {
        value: sun.projectionMatrix.clone().multiply(sun.matrixWorldInverse),
      },
      shadow: { value: target.depthTexture },
    },
  });
  const depth = new T.MeshBasicMaterial({
    colorWrite: false,
    side: T.DoubleSide,
  });
  const camera = new T.PerspectiveCamera(16.77, 16 / 9, 2, 18000);
  const R = new T.WebGLRenderer({
    canvas,
    antialias: true,
    preserveDrawingBuffer: true,
    alpha: false,
  });
  R.setClearColor(lab ? 0x172333 : 0xfbfbfb);
  const count = 88,
    sides = 8,
    warp = new T.BufferGeometry(),
    size = (count + 1) * sides;
  for (let k of ["position", "normal", "wood", "tint"])
    warp.setAttribute(k, new T.BufferAttribute(new Float32Array(size * 3), 3));
  let ix = [];
  for (let i = 0; i < count; i++)
    for (let j = 0; j < sides; j++) {
      let a = i * sides + j,
        b = i * sides + ((j + 1) % sides);
      ix.push(a, b, a + sides, b, b + sides, a + sides);
    }
  warp.setIndex(ix);
  let line = new T.Mesh(warp, mat);
  line.name = "lash";
  line.frustumCulled = false;
  scene.add(line);
  function lash(points, target, contact) {
    // Project the sampled centreline, not just the sparse guide. Preserve
    // its length while pinning the handle and blending to the shoulder.
    const rest = 216;
    const guide = new T.CatmullRomCurve3(points).getSpacedPoints(count);
    const knots = [guide[0]];
    for (let i = 1; i <= count; i++)
      knots.push(
        guide[i]
          .clone()
          .sub(guide[i - 1])
          .setLength(rest / count)
          .add(knots[i - 1]),
      );
    if (contact > 0) {
      const start = knots[0],
        end = knots[count];
      const goal = end.clone().lerp(target, contact);
      // The terminal bead approaches the moving cap from outside. Use
      // the cap normal in world space, including during the recoil.
      const outward = new T.Vector3(-1, 0, 0).transformDirection(
        m.impactPoint.matrixWorld,
      );
      const delta = goal.clone().sub(target);
      const axial = delta.dot(outward);
      const radial = delta.addScaledVector(outward, -axial).length();
      const weight = 1 - smooth((radial - 31) / 18);
      goal.addScaledVector(
        outward,
        weight * Math.max(0, 8 * (1 - contact) - axial),
      );
      if (goal.distanceTo(start) > rest)
        throw Error("Unreachable lash target " + goal.distanceTo(start));
      const chord = knots.map((v, i) => start.clone().lerp(goal, i / count));
      const shape = knots.map((v, i) =>
        v.clone().sub(start.clone().lerp(end, i / count)),
      );
      // The length is convex and minimal at zero lateral displacement.
      function project(scale) {
        let n = 0;
        for (let i = 1; i <= count; i++) {
          knots[i].copy(chord[i]).addScaledVector(shape[i], scale);
          n += knots[i].distanceTo(knots[i - 1]);
        }
        return n;
      }
      let lo = 0,
        hi = 1;
      while (project(hi) < rest && hi < 256) hi *= 2;
      for (let i = 0; i < 28; i++) {
        let mid = (lo + hi) / 2;
        if (project(mid) > rest) hi = mid;
        else lo = mid;
      }
      if (Math.abs(project(hi) - rest) > 1e-4)
        throw Error("Lash projection failed");
    }
    let path = new T.CatmullRomCurve3(knots),
      frames = path.computeFrenetFrames(count, false);
    for (let i = 0; i <= count; i++) {
      let p = knots[i],
        r = 3.13 - (2.67 * i) / count;
      for (let j = 0; j < sides; j++) {
        let angle = (j * 2 * Math.PI) / sides,
          k = i * sides + j,
          n = frames.normals[i]
            .clone()
            .multiplyScalar(Math.cos(angle))
            .addScaledVector(frames.binormals[i], Math.sin(angle));
        warp.attributes.normal.setXYZ(k, ...n);
        warp.attributes.tint.setXYZ(
          k,
          lab ? 0.48 : 0.255,
          lab ? 0.242 : 0.114,
          lab ? 0.108 : 0.063,
        );
        warp.attributes.position.setXYZ(k, ...n.multiplyScalar(r).add(p));
      }
    }
    for (let k of ["position", "normal", "tint"])
      warp.attributes[k].needsUpdate = true;
    m.tuft.position.copy(knots.at(-1));
    m.tuft.quaternion.setFromUnitVectors(
      new T.Vector3(0, -1, 0),
      path.getTangent(1),
    );
  }
  return {
    R,
    scene,
    camera,
    tip: m.tuft,
    shoulder: m.impactPoint,
    pose: (t, cam, pan) => direct(m, lash, camera, t, cam, pan),
    draw() {
      floorMesh.visible = false;
      scene.overrideMaterial = depth;
      R.setRenderTarget(target);
      R.render(scene, sun);
      scene.overrideMaterial = mat;
      floorMesh.visible = true;
      R.setRenderTarget(null);
      R.render(scene, camera);
    },
  };
}
const clamp = (x) => Math.max(0, Math.min(1, x)),
  smooth = (x) => ((x = clamp(x)), x * x * (3 - 2 * x)),
  lerp = (a, b, u) => a + (b - a) * u;
// A 60 ms listening window becomes available 30 ms after its centre.
function completedWindow(ear, time) {
  let lo = 0,
    hi = ear.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (ear[mid][0] + 0.03 <= time + 1e-6) lo = mid + 1;
    else hi = mid;
  }
  return lo - 1;
}
function leftSample(row, time) {
  const prep = time < 0 && typeof DATA !== "undefined" && DATA.pickup;
  const frames = prep ? prep.poses : row.left;
  if (prep) time += prep.steps / prep.hz;
  const k = Math.min(frames.length - 1, Math.max(0, time * 100)),
    i = Math.floor(k);
  return frames[i].map((v, j) =>
    lerp(v, frames[Math.min(i + 1, frames.length - 1)][j], k - i),
  );
}
function cue(t) {
  let i = 0;
  for (let j = 1; j < edit.takes.length; j++)
    if (t >= edit.takes[j].start) i = j;
  const r = edit.takes[i],
    d = t - r.stop,
    f = (t - r.start) / (r.stop - r.start),
    stroke = Math.min(r.strokes - 1, Math.floor(clamp(f) * r.strokes)),
    phase = clamp(f) * r.strokes - stroke,
    dt = (r.stop - r.start) / r.strokes,
    time = phase * dt;
  const frame = completedWindow(r.ear, time);
  const hz = r.ear[frame]?.[1];
  const cents =
    hz > 0
      ? Math.round(1200 * Math.log2(hz / (r.target ?? edit.target)))
      : null;
  // A seek to an exact note boundary must survive the absolute time offset.
  const m = Math.min(r.marks - 1, Math.floor(clamp(f) * r.marks + 1e-7));
  return { r, i, d, m, f, stroke, phase, dt, time, cents };
}
// Pure evaluation keeps playback, exports and random seeks identical. All
// timings use the same clock as the pre-mixed audio, not render callbacks.
function acting(e, frame) {
  const f = frame + 1e-9,
    ramp = (a, b) => smooth((f - a) / (b - a));
  const state = {
    side: 0,
    blink: 0,
    nod: 0,
    recoil: 0,
    hit: 0,
    contact: 0,
    reset: 0,
    hold: 0,
    phase: "playing",
  };
  if (f < e.verdict) return state;
  state.hold = 1 - ramp(e.ready - 21, e.ready);
  if (e.confirm != null) {
    state.side =
      ramp(e.look, e.look + 12) * (1 - ramp(e.confirm + 5, e.confirm + 33));
    state.nod = Math.sin(Math.PI * clamp((f - e.confirm - 28) / 45));
    state.reset = ramp(e.confirm + 7, e.ready);
    state.phase = f < e.confirm ? "waiting" : "passed";
    return state;
  }
  const k = e.impact;
  state.blink = 1 - ramp(e.ready - 9, e.ready);
  state.side =
    ramp(e.look, e.look + Math.min(11, e.wind - e.look)) * (1 - ramp(k, k + 6));
  // Anticipation belongs to the head. The body responds only *after* contact.
  state.recoil =
    ramp(k, k + 3) *
    (1 - 0.62 * ramp(k + 3, k + 10) + 0.31 * ramp(k + 10, k + 18)) *
    (1 - ramp(k + 24, k + 49));
  state.contact = ramp(k - 4, k) * (1 - ramp(k, k + 5));
  state.reset = ramp(k + 15, k + 50);
  const swing = clamp((f - e.wind) / (k - e.wind));
  state.hit = f < k ? 0.965 * swing : lerp(0.965, 2.03, clamp((f - k) / 60));
  state.phase =
    f < e.look
      ? "freeze"
      : f < e.wind
        ? "look"
        : f < k
          ? "wind"
          : f < k + 1
            ? "impact"
            : f < k + 24
              ? "recoil"
              : f < e.ready
                ? "reset"
                : "ready";
  return state;
}
// Impulse response of the waist mount during the silent feedback interval.
// The time comes from the audio clock so replaying or seeking produces the
// same deflection. No changes to the recorded arm or finger joint angles.
function waistResponse(event, frame) {
  if (event.impact == null || frame <= event.impact || frame >= event.ready)
    return 0;
  const t = (frame - event.impact) / edit.fps;
  const settle = smooth((event.ready - frame) / (0.4 * edit.fps));
  return 1.78 * Math.exp(-4.4 * t) * Math.sin(10.5 * t) * settle;
}
function waistAngle(row, frame, axis) {
  // Converting ready / fps back to frames can land one ULP before
  // the reset boundary. Use the same sub-frame tolerance as the cues.
  if (!row.waist || frame < row.event.impact || frame + 1e-6 >= row.event.ready) return 0;
  const u = frame - row.event.impact, i = Math.floor(u);
  const angles = row.waist.angles;
  return lerp(angles[i][axis], angles[i+1][axis], u-i);
}
function direct(m, lash, camera, t, cam, pan) {
  const { r, stroke, phase, dt } = cue(t),
    V = (...a) => new THREE.Vector3(...a);
  const { side, blink, nod, recoil, hit, contact, reset, hold } = acting(
    r.event,
    t * edit.fps,
  );
  const ease = (a, b, u) => smooth((u - a) / (b - a));
  // Keep the bow and torso still while the head turns to face the other arm.
  const sway = (speed, offset = 0) =>
    lerp(Math.sin(speed * t + offset), Math.sin(speed * r.stop + offset), hold);
  m.led.visible = blink < 0.37;
  m.red.visible = !m.led.visible;
  const rig = edit.hand_geometry?.arms,
    rise = rig?.lift || 0;
  // Rotate the shared parent of torso, instrument, arms and bow. The stand
  // and striking arm stay in world space. Playing always uses a neutral base.
  const flinch = rig && !r.waist ? waistResponse(r.event, t * edit.fps) : 0;
  m.pivot.rotation.z = rig ? -0.185 * flinch : -0.217 * recoil + 0.018 * sway(3.7);
  m.pivot.rotation.y = rig ? -0.078 * flinch : -0.139 * recoil + 0.03 * sway(2.4);
  if (r.waist) {
    m.pivot.rotation.y = waistAngle(r, t * edit.fps, 0);
    m.pivot.rotation.z = waistAngle(r, t * edit.fps, 1);
  }
  m.head.rotation.order = "YXZ";
  m.head.rotation.set(
    0.036 + 0.1 * sway(3.8) + 0.175 * recoil + 0.174 * nod,
    0.19 +
      0.093 * sway(2.7) -
      1.22 * side -
      0.23 * recoil -
      0.18 * (r.audio.passed ? reset : 0),
    -0.045 * sway(4.3) - 0.115 * recoil + 0.115 * side,
  );
  let a = Math.min(r.pos.length - 1.000001, phase * dt * 100),
    walk =
      (lerp(r.pos[Math.floor(a)], r.pos[Math.floor(a) + 1], a % 1) - r.pos[0]) /
      (r.pos[Math.min(r.pos.length - 1, Math.round(100 * dt))] - r.pos[0]);
  // Map the measured carriage range to the stage robot's reachable bow.
  const q = edit.melody
    ? lerp(
        clamp(
          (lerp(r.pos[Math.floor(a)], r.pos[Math.floor(a) + 1], a % 1) + 0.59) /
            0.52,
        ),
        r.returnTo,
        reset,
      )
    : lerp(stroke % 2 === 0 ? walk : 1 - walk, 0, reset);
  m.violin.rotation.order = "ZYX";
  m.violin.rotation.set(
    -0.407 + 0.043 * sway(3),
    -0.056 + 0.028 * sway(2.9),
    -0.017 + 0.031 * sway(3) - 0.04 * recoil,
  );
  if (rig) {
    // Flatten the tilted fingerboard about the nut in the simulation frame.
    m.violin.rotation.set(-0.407, -0.056, -0.017);
    const nut = V(148, 0, 22.45);
    m.violin.position
      .set(79, 215, 114)
      .add(nut.clone().applyQuaternion(m.violin.quaternion));
    m.violin.rotateY(-Math.atan2(3.13, 154));
    m.violin.position.sub(nut.applyQuaternion(m.violin.quaternion));
  }
  const hand = r.left && leftSample(r, t < 0 ? t : phase * dt);
  // On the G side the tilted frog travels away from the right shoulder.
  // Move the whole 78 mm working span towards the frog as the bow rolls
  // past D. At the rig limit (-0.48 rad, 85 mm from the bridge) the wrist
  // needs ~30 mm of return along the hair to stay clear of full extension.
  // Keep the span fixed during a steady stroke, including before verdict.
  const inset = edit.violin ? 32 * ease(0.12, 0.48, -hand[24]) : 0;
  m.bow.position.y = -96 + inset - 78 * q + 9 * recoil;
  // Lift off on the verdict and keep the bow free during the return stroke.
  const frame = t * edit.fps;
  const raise = ease(r.event.verdict, r.event.verdict + 6, frame);
  const sample = (field) =>
    lerp(field[Math.floor(a)], field[Math.floor(a) + 1], a % 1);
  const gap = sample(r.gap);
  m.placeBow(
    Math.max(gap, 6 * raise * (1 - reset) + 3 * recoil),
    sample(r.bridge),
  );
  if (hand) {
    m.poseHand(hand, sample(r.bridge));
    if (edit.hand_geometry?.free_bow) {
      // Reflect the measured six-DOF body from instrument to violin coordinates.
      // A quaternion's vector part is axial, hence the extra sign on reflection.
      const i = edit.hand_geometry.free_bow.start;
      const [x, y, z, qw, qx, qy, qz] = hand.slice(i, i + 7);
      const neckTilt = new THREE.Quaternion().setFromAxisAngle(
        V(0, 1, 0), Math.atan2(3.13, 154),
      );
      m.contact.position.set(-y, -x, z).multiplyScalar(rig.scale)
        .applyQuaternion(neckTilt).add(V(148, 0, 22.45));
      m.contact.quaternion.set(qy, qx, -qz, qw).normalize().premultiply(neckTilt);
      m.bow.position.set(0, -rig.scale * rig.frog[0], 0);
    } else if (rig) {
      m.bow.position.y = -rig.scale * (sample(r.pos) + 2 * rig.frog[0]);
      const d = 0.33 - sample(r.bridge);
      m.contact.position.z =
        22.45 + (d * 3.13) / 0.33 + rig.scale * sample(r.height);
    }
  } else if (edit.melody) {
    const press =
      ease(0, 0.106, t - r.start) * (1 - ease(r.stop - 0.106, r.stop, t));
    m.fingerStop(r.finger, r.bow.stop, press);
  }
  m.digits.forEach((finger, j) => {
    const lift = 0.5 + 0.5 * sway(12.1, j * 2.09);
    finger.rotation.x = 0.11 + 0.31 * lift;
    finger.rotation.z = (j - 1.5) * 0.025 * (1 + lift);
  });
  m.follow(q, hand);
  // Joint cue, absolute forearm angle, grip angle, then the lagging lash guide points.
  let still = [
    -0.417, -0.307, -0.542, -167, 228, -142, 225, -135, 201, -149, 136, -148,
    99, -146, 71,
  ];
  if (t < 0 && edit.hand_geometry?.rack) {
    // Stow the lash outside the reaching elbow until the arm has moved clear.
    const retract = 78 * (1 - ease(-0.60, -0.10, t));
    if (typeof DATA !== "undefined" && DATA.pickup?.search)
      still[0] += 0.60 * retract / 78;
    for (let j = 3; j < still.length; j += 2) still[j] -= retract;
  }
  let keys = [
    [0, still],
    [
      0.21,
      [
        -0.35, -0.27, -0.35, -157, 247, -130, 234, -122, 188, -132, 136, -135,
        85, -134, 62,
      ],
    ],
    [
      0.56,
      [
        -0.083, -0.21, 0.53, -281, 282, -245, 300, -197, 278, -150, 235, -121,
        195, -106, 151,
      ],
    ],
    [
      0.745,
      [
        0.139, -0.06, 0.037, -267, 310, -310, 331, -345, 310, -328, 260, -281,
        243, -242, 252,
      ],
    ],
    [
      0.85,
      [
        0.264, 0.184, -1.22, -215, 265, -209, 310, -235, 331, -271, 339, -300,
        313, -271, 282,
      ],
    ],
    [
      0.965,
      [
        0.267, 0.16, -1.906, -199, 188, -166, 184, -131, 192, -101, 193, -72,
        179, -40, 171,
      ],
    ],
    [
      1.085,
      [
        0.245, 0.04, -2.01, -199, 162, -161, 151, -131, 165, -99, 174, -74, 169,
        -53, 158,
      ],
    ],
    [
      1.27,
      [
        0.126, -0.18, -1.65, -181, 158, -153, 131, -121, 118, -96, 136, -76,
        146, -50, 141,
      ],
    ],
    [
      1.48,
      [
        -0.128, -0.34, -0.864, -144, 186, -118, 149, -141, 108, -105, 75, -68,
        88, -57, 117,
      ],
    ],
    [
      1.77,
      [
        -0.324, -0.416, -0.508, -136, 215, -116, 206, -118, 162, -138, 120,
        -108, 83, -83, 68,
      ],
    ],
    [2.03, still],
  ];
  // The longer playing arm occupies the old follow-through corridor.
  // Rebound along the clear approach arc, first through the contact ramp
  // and then back to rest. The sound and the verdict clock are unchanged.
  let guideTime = hit;
  if (rig && hit > 0.965) {
    const release = ((hit - 0.965) * 60) / (2.03 - 0.965);
    const shoulder = 0.965 * (1 - 4 / (r.event.impact - r.event.wind));
    guideTime =
      release <= 5
        ? lerp(0.965, shoulder, release / 5)
        : shoulder * (1 - ease(5, 60, release));
  }
  let b = keys.findIndex((k) => k[0] > guideTime);
  if (b === 0) b = 1;
  if (b === -1) b = keys.length - 1;
  let [start, prev] = keys[b - 1],
    [end, next] = keys[b];
  let vals = prev.map((v, k) => lerp(v, next[k], ease(start, end, guideTime)));
  m.lever.rotation.z = vals[0];
  m.elbow.rotation.z = vals[1] - vals[0];
  m.handle.rotation.z = vals[2] - vals[1];
  let origin = m.ferrule.getWorldPosition(V()),
    pts = [origin];
  for (let j = 3; j < vals.length; j += 2)
    pts.push(
      V(
        vals[j],
        vals[j + 1] + rise,
        112 + 1.51 * (j - 3) - contact * (j - 2) * 8.9,
      ),
    );
  lash(pts, m.impactPoint.getWorldPosition(V()), contact);
  // Observe each bow up close, then show both arms before the verdict.
  const viewsByRig = [1, 3, 2, 5, 4];
  const shot =
    cam ||
    (t < r.stop - 0.18
      ? viewsByRig[(r.trial - 1 + r.rig) % viewsByRig.length]
      : 1);
  // aim X,Y,Z, optical distance, azimuth, elevation
  let views = [
    null,
    [0, 250, 0, 2100 - 23 * Math.sin(t * 0.72), 0.006, 0.175],
    [44, 224, 15, 1277, 0.815, 0.287],
    [158, 201, 114, 575, -0.444, 0.552],
    edit.melody
      ? [196, 213, 133, 317, -0.48, 0.98]
      : [200, 213, 119, 459, 0.039, 0.51],
    [146, 237, 76, 1070, 0.155, 0.18],
  ];
  if (shot === 7 && edit.hand_geometry?.grip) {
    // Follow the frog rather than aiming at a fixed point on the body.
    const focus = m.bow.localToWorld(V(-10, 0, 5));
    const a = 0.66 + pan.az, b = 0.39 + pan.el;
    const ray = V(Math.sin(a) * Math.cos(b), Math.sin(b), Math.cos(a) * Math.cos(b));
    ray.applyQuaternion(m.bow.getWorldQuaternion(new THREE.Quaternion()));
    camera.up.set(0, 1, 0);
    camera.position.copy(focus).addScaledVector(ray, 328 * pan.zoom);
    camera.lookAt(focus);
    camera.updateMatrixWorld();
    return;
  }
  let [x, y, z, dist, az, elev] = views[shot === 6 ? 4 : shot];
  if (shot === 3 && edit.hand_geometry) {
    // View across the E edge, so the arch reads against the strings.
    az = -0.4;
    elev = -0.04;
    if (edit.hand_geometry.roots) {
      // Frame both hands, including the bow grip at the end of a stroke.
      y = 168;
      dist = 835;
    } else dist = 625;
  }
  if (rig && shot === 3) {
    [x, y, z, dist, az, elev] = [87, 148, 107, 1120, -0.32, 0.04];
  }
  if (rig && shot === 2) {
    [x, y, z, dist, az, elev] = [59, 138, 82, 1540, 0.72, 0.135];
  }
  if (rig && shot === 5) {
    [x, y, z, dist, az, elev] = [57, 147, 75, 1340, 0.033, 0.01];
  }
  if (shot === 1) {
    x = 35;
    if (pan.lab) y -= 65;
    if (rig) {
      // Clear the lower telemetry strip with both mounting plates in view.
      y -= 13;
      elev = 0.135;
    }
  }
  y += shot === 1 ? 0.55 * rise : rise;
  az += pan.az + (shot === 1 ? 0.009 : 0.037) * Math.sin(t * 1.33);
  elev += pan.el;
  dist *= pan.zoom;
  camera.up.set(0, 1, 0);
  if ((shot === 4 || shot === 6) && edit.violin) {
    // Look obliquely along the knuckles so the palm and the pad stay visible.
    const underneath = shot === 6;
    // Fit the whole MCP row as it moves. Keep the older replay formats
    // framed around their own palm centres and resting poses.
    const palmX = m.violin.getObjectByName("palm").position.x;
    let target, azimuth, elevation, distance;
    if (underneath) {
      target = V(palmX + 13, -11, 12);
      [azimuth, elevation, distance] = [0.45, 2.34, 132];
    } else if (edit.hand_geometry?.roots) {
      const knuckles = edit.hand_geometry.knuckles;
      const midpoint = (knuckles[0][1] + knuckles[3][1]) * 0.5;
      target = V(
        palmX - ((midpoint - edit.hand_geometry.palm[1]) * 154) / 0.33,
        -14,
        29,
      );
      [azimuth, elevation, distance] = [-0.88, -0.82, 275];
    } else if (edit.hand_geometry) {
      target = V(palmX, -14, 29);
      [azimuth, elevation, distance] = [-0.44, -1.04, 242];
    } else if (edit.dexterous) {
      target = V(98, -11, 29);
      [azimuth, elevation, distance] = [-0.17, 0.36, 279];
    } else {
      target = V(102, -11, 23);
      [azimuth, elevation, distance] = [-0.51, 1.29, 194];
    }
    const focus = m.violin.localToWorld(target),
      a = azimuth + pan.az,
      b = elevation + pan.el;
    const rotation = m.violin.getWorldQuaternion(new THREE.Quaternion());
    const ray = V(
      Math.sin(a),
      Math.sin(b) * Math.cos(a),
      Math.cos(b) * Math.cos(a),
    ).applyQuaternion(rotation);
    camera.up
      .copy(V(0, Math.cos(b), -Math.sin(b)))
      .applyQuaternion(rotation)
      .applyAxisAngle(ray, edit.dexterous && !underneath ? 0.09 : -0.18);
    camera.position.copy(focus).addScaledVector(ray, distance * pan.zoom);
    camera.lookAt(focus);
    camera.updateMatrixWorld();
    return;
  }
  camera.position.set(
    x + dist * Math.sin(az) * Math.cos(elev),
    y + dist * Math.sin(elev),
    z + dist * Math.cos(az) * Math.cos(elev),
  );
  camera.lookAt(x, y, z);
  camera.updateMatrixWorld();
}
