// Lightning drawn as thin ribbons that always face the camera: a white core with a violet and pink edge,
// so that it also shows up on a white page.
import * as THREE from "three";
import { outline, SPARK } from "./shield-model.js";

const MAIN = 33, BRANCHES = 5, TWIG = 17;
const POINTS = MAIN + BRANCHES * TWIG;

const rand = (a, b) => a + Math.random() * (b - a);

// A jagged line of `count` points (a power of two, plus one) that follows path(0…1).
function jagged(path, count, rough) {
  const offset = Array.from({ length: count }, () => new THREE.Vector3());
  for (let step = count - 1, size = rough; step > 1; step /= 2, size *= 0.56)
    for (let i = step / 2; i < count; i += step)
      offset[i].addVectors(offset[i - step / 2], offset[i + step / 2]).multiplyScalar(0.5)
        .add(new THREE.Vector3(rand(-size, size), rand(-size, size), rand(-size, size) * 0.35));
  return offset.map((o, i) => path(i / (count - 1)).add(o));
}

const vertexShader = /* glsl */ `
  attribute vec3 tangent3;
  attribute vec3 shape; // side (-1 or 1), half width, distance along the bolt (0 to 1)
  uniform float time;
  varying float across;
  varying float along;
  void main() {
    across = shape.x;
    along = shape.z;
    vec3 p = position + 0.007 * sin(time * vec3(61.0, 53.0, 47.0) + position.yzx * 38.0);
    vec4 view = modelViewMatrix * vec4(p, 1.0);
    vec2 dir = (modelViewMatrix * vec4(tangent3, 0.0)).xy;
    dir /= max(length(dir), 1e-4);
    view.xy += vec2(-dir.y, dir.x) * shape.x * shape.y;
    gl_Position = projectionMatrix * view;
  }`;

const fragmentShader = /* glsl */ `
  uniform float power;
  uniform float reach;
  varying float across;
  varying float along;
  void main() {
    float d = abs(across);
    float core = 1.0 - smoothstep(0.07, 0.17, d);
    float edge = 1.0 - smoothstep(0.12, 0.42, d);
    float glow = pow(1.0 - d, 2.2);
    vec3 color = mix(vec3(1.0, 0.30, 0.78), vec3(0.62, 0.24, 1.0), edge);
    color = mix(color, vec3(1.0), core);
    float alpha = max(core, max(edge * 0.75, glow * 0.38));
    alpha *= power * (1.0 - smoothstep(reach - 0.08, reach, along));
    gl_FragColor = vec4(color, alpha);
  }`;

class Bolt {
  constructor(makePath, { width, rough, branches, loose = false }) {
    Object.assign(this, { makePath, width, rough, branches, loose }); // loose: thin at both ends
    const g = new THREE.BufferGeometry();
    for (const name of ["position", "tangent3", "shape"])
      g.setAttribute(name, new THREE.BufferAttribute(new Float32Array(POINTS * 6), 3).setUsage(THREE.DynamicDrawUsage));
    const index = [];
    const strip = (first, count) => {
      for (let i = first; i < first + count - 1; i++) index.push(i * 2, i * 2 + 1, i * 2 + 2, i * 2 + 2, i * 2 + 1, i * 2 + 3);
    };
    strip(0, MAIN);
    for (let b = 0; b < BRANCHES; b++) strip(MAIN + b * TWIG, TWIG);
    g.setIndex(index);
    this.uniforms = { time: { value: 0 }, power: { value: 0 }, reach: { value: 0 } };
    this.mesh = new THREE.Mesh(g, new THREE.ShaderMaterial({
      uniforms: this.uniforms, vertexShader, fragmentShader, transparent: true, depthWrite: false, side: THREE.DoubleSide,
    }));
    this.mesh.frustumCulled = false; // the points move, so the stored bounds would be wrong
    this.mesh.renderOrder = 2;
    this.wait = rand(0, 0.4);
    this.age = 0;
    this.life = 0;
  }

  write(first, points, width, from, to, loose = false) {
    const { position, tangent3, shape } = this.mesh.geometry.attributes;
    const t = new THREE.Vector3();
    points.forEach((p, i) => {
      const k = i / (points.length - 1);
      t.subVectors(points[Math.min(i + 1, points.length - 1)], points[Math.max(i - 1, 0)]);
      for (const side of [0, 1]) {
        const at = (first + i) * 2 + side;
        position.setXYZ(at, p.x, p.y, p.z);
        tangent3.setXYZ(at, t.x, t.y, t.z);
        shape.setXYZ(at, side * 2 - 1, width * (loose ? 0.25 + 0.75 * Math.sin(Math.PI * k) : 1 - 0.7 * k), from + (to - from) * k);
      }
    });
    position.needsUpdate = tangent3.needsUpdate = shape.needsUpdate = true;
  }

  // Draws a new random shape along the current path.
  reshape() {
    const main = jagged(this.path, MAIN, this.rough);
    this.write(0, main, this.width, 0, 0.92, this.loose);
    const whole = main[0].distanceTo(main.at(-1));
    for (let b = 0; b < BRANCHES; b++) {
      const at = Math.floor(rand(4, MAIN - 6)), start = main[at];
      const turn = rand(0.45, 1.1) * (b % 2 ? 1 : -1);
      const dir = main[Math.min(at + 9, MAIN - 1)].clone().sub(start).setZ(0).setLength(whole * rand(0.18, 0.42)).applyAxisAngle(new THREE.Vector3(0, 0, 1), turn);
      const twig = jagged((t) => start.clone().addScaledVector(dir, t), TWIG, this.rough * 0.42);
      const from = (at / MAIN) * 0.92;
      this.write(MAIN + b * TWIG, twig, b < this.branches ? this.width * 0.5 : 0, from, Math.min(from + 0.3, 0.92));
    }
  }

  strike() {
    this.path = this.makePath();
    this.life = rand(0.6, 1.1);
    this.age = 0;
    this.redraw = this.life * rand(0.4, 0.6);
    this.reshape();
  }

  /** Moves the bolt on and returns how bright it is, 0 to 1. */
  update(dt, time) {
    if (this.wait > 0) {
      this.wait -= dt;
      if (this.wait > 0) return 0;
      this.strike();
    }
    this.age += dt;
    const k = this.age / this.life;
    if (k >= 1) {
      this.wait = rand(0.05, 0.5);
      this.mesh.visible = false;
      return 0;
    }
    if (this.age > this.redraw) {
      this.redraw = Infinity;
      this.reshape();
    }
    const power = Math.min(1, (1 - k) * 2.2) * (0.88 + 0.12 * Math.sin(time * 40 + this.life * 90));
    this.mesh.visible = true;
    this.uniforms.time.value = time;
    this.uniforms.power.value = power;
    this.uniforms.reach.value = Math.min(1, k / 0.16) * 1.1;
    return power;
  }

  /** Leaves one full bolt on screen, for people who asked for less motion. */
  freeze() {
    this.strike();
    this.uniforms.power.value = 0.95;
    this.uniforms.reach.value = 1.1;
  }
}

// From the corner of the tick, across the face and out past the frame.
function fromTick(angle) {
  return () => {
    const a = angle + rand(-0.28, 0.28), length = rand(1.02, 1.32);
    const start = new THREE.Vector3(SPARK.x, SPARK.y, 0.3);
    const end = new THREE.Vector3(Math.cos(a) * length * 0.92, Math.sin(a) * length, 0.12);
    return (t) => {
      const p = start.clone().lerp(end, t);
      p.z = 0.3 - 0.2 * THREE.MathUtils.smoothstep(t, 0.8, 1);
      return p;
    };
  };
}

// Along a stretch of the frame.
function alongFrame() {
  const loop = outline(0);
  return () => {
    const first = Math.floor(rand(0, loop.length)), span = rand(0.16, 0.3) * loop.length * (Math.random() < 0.5 ? -1 : 1);
    const out = rand(1.05, 1.13);
    return (t) => {
      const at = first + span * t, i = Math.floor(at), n = loop.length;
      const p = loop[((i % n) + n) % n].clone().lerp(loop[(((i + 1) % n) + n) % n], at - i).multiplyScalar(out);
      return new THREE.Vector3(p.x, p.y, 0.14 - 0.12 * Math.sin(t * Math.PI));
    };
  };
}

// Around the whole shield, passing behind it and in front of it.
function aroundShield(slant) {
  return () => {
    const first = rand(0, Math.PI * 2), span = rand(1.9, 2.8), y = rand(-0.35, 0.35), tilt = slant + rand(-0.15, 0.15);
    return (t) => {
      const a = first + span * t, x = Math.cos(a) * 1.08;
      return new THREE.Vector3(x, y + x * tilt, Math.sin(a) * 0.62);
    };
  };
}

export function createLightning() {
  const group = new THREE.Group();
  const bolts = [
    ...[2.2, 1.05, 0.15, -0.95, -2.35].map((angle) => new Bolt(fromTick(angle), { width: 0.09, rough: 0.15, branches: 5 })),
    ...[0, 1].map(() => new Bolt(alongFrame(), { width: 0.07, rough: 0.09, branches: 4, loose: true })),
    ...[0.45, -0.4].map((slant) => new Bolt(aroundShield(slant), { width: 0.075, rough: 0.19, branches: 4, loose: true })),
  ];
  group.add(...bolts.map((b) => b.mesh));
  const fromTickCount = 5;

  // While the pointer is on the shield, one more bolt keeps reaching for it.
  const target = new THREE.Vector3();
  let aimed = false;
  const reaching = new Bolt(() => {
    const start = new THREE.Vector3(SPARK.x, SPARK.y, 0.3), end = target.clone();
    return (t) => start.clone().lerp(end, t);
  }, { width: 0.1, rough: 0.09, branches: 3 });
  reaching.mesh.visible = false;
  group.add(reaching.mesh);

  return {
    group,
    /** Returns how bright the bolts at the tick are together, 0 to 1. */
    update(dt, time) {
      let sum = 0;
      bolts.forEach((b, i) => { const p = b.update(dt, time); if (i < fromTickCount) sum += p; });
      if (aimed) reaching.wait = Math.min(reaching.wait, 0.06);
      if (aimed || reaching.wait <= 0) sum += reaching.update(dt, time); // a bolt that has started may finish
      return Math.min(1, sum / 3);
    },
    /** Sends a bolt to this point on the shield (null: stop). */
    aim(point) {
      if (point) {
        if (!aimed) reaching.wait = Math.min(reaching.wait, 0.02);
        target.copy(point);
      }
      aimed = Boolean(point);
    },
    strikeAll() { bolts.forEach((b) => { b.wait = 0; b.strike(); }); },
    freeze() { bolts.forEach((b) => b.freeze()); },
  };
}
