// Builds the shield out of code, so there is no model file to download.
// Units: the shield is 2 tall, centred on 0,0, and its front looks along +z.
import * as THREE from "three";
import { toCreasedNormals } from "three/addons/utils/BufferGeometryUtils.js";

const SAMPLES = 40;
const TOP = new THREE.CubicBezierCurve(v2(0, 1), v2(0.22, 0.86), v2(0.5, 0.76), v2(0.84, 0.74));
const SIDE = new THREE.CurvePath();
SIDE.add(new THREE.LineCurve(v2(0.84, 0.74), v2(0.84, 0.1)));
SIDE.add(new THREE.CubicBezierCurve(v2(0.84, 0.1), v2(0.84, -0.42), v2(0.45, -0.76), v2(0, -1)));

function v2(x, y) { return new THREE.Vector2(x, y); }

// Moves a curve inwards. Its ends are trimmed later, where it meets the next edge.
function offsetCurve(curve, inset) {
  return Array.from({ length: 121 }, (_, i) => {
    const p = curve.getPointAt(i / 120);
    const t = curve.getTangentAt(i / 120);
    return v2(p.x + t.y * inset, p.y - t.x * inset);
  });
}

function crossing(a, b, c, d) {
  const r = b.clone().sub(a), s = d.clone().sub(c), q = c.clone().sub(a);
  const den = r.cross(s);
  if (Math.abs(den) < 1e-12) return null;
  const t = q.cross(s) / den, u = q.cross(r) / den;
  return t >= 0 && t <= 1 && u >= 0 && u <= 1 ? a.clone().addScaledVector(r, t) : null;
}

// The first place where two lines of points cross: [index in a, index in b, point]
function meet(a, b) {
  for (let i = 0; i < a.length - 1; i++)
    for (let j = 0; j < b.length - 1; j++) {
      const p = crossing(a[i], a[i + 1], b[j], b[j + 1]);
      if (p) return [i, j, p];
    }
  return null;
}

function resample(points, count) {
  const lengths = [0];
  for (let i = 1; i < points.length; i++) lengths.push(lengths[i - 1] + points[i].distanceTo(points[i - 1]));
  const out = [];
  for (let k = 0, i = 1; k <= count; k++) {
    const want = (lengths.at(-1) * k) / count;
    while (i < points.length - 1 && lengths[i] < want) i++;
    out.push(points[i - 1].clone().lerp(points[i], (want - lengths[i - 1]) / (lengths[i] - lengths[i - 1] || 1)));
  }
  return out;
}

/** The right half of the shield's outline, from the top point to the bottom point, moved inwards by `inset`. */
function halfOutline(inset) {
  let top = offsetCurve(TOP, inset), side = offsetCurve(SIDE, inset);
  if (inset > 0) {
    const axis = [v2(0, 2), v2(0, -2)];
    const [i, j, corner] = meet(top, side);
    top = [...top.slice(0, i + 1), corner];
    side = [corner, ...side.slice(j + 1)];
    const [a, , apex] = meet(top, axis);
    top = [apex, ...top.slice(a + 1)];
    const [b, , tip] = meet(side, axis);
    side = [...side.slice(0, b + 1), tip];
  }
  return [...resample(top, SAMPLES), ...resample(side, SAMPLES * 2).slice(1)];
}

/** The whole outline as a loop: clockwise from the top point. */
export function outline(inset = 0) {
  const right = halfOutline(inset);
  const left = right.slice(1, -1).reverse().map((p) => v2(-p.x, p.y));
  return [...right, ...left];
}

function geometry(positions, colors) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
  return toCreasedNormals(g, 0.45);
}

// Joins two loops of [x, y, z] points with a band of triangles.
function band(from, to, color, positions, colors) {
  const c = new THREE.Color(color);
  for (let i = 0; i < from.length; i++) {
    const k = (i + 1) % from.length;
    positions.push(...from[i], ...to[i], ...from[k], ...from[k], ...to[i], ...to[k]);
    for (let n = 0; n < 6; n++) colors.push(c.r, c.g, c.b);
  }
}

// The cross-section of the frame, from the back to the inside of the front: [inset, z, colour of the band that ends here]
const FRAME = [
  [0.06, -0.2],
  [0, -0.15, "#9c0f4c"],
  [0, 0.09, "#d41f6c"],
  [0.022, 0.13, "#a80f49"],
  [0.07, 0.185, "#ff8ab8"],
  [0.135, 0.185, "#ffc4da"],
  [0.172, 0.12, "#f47fae"],
  [0.186, 0.02, "#8f0c42"],
];

function frameGeometry() {
  const rings = FRAME.map(([inset, z]) => outline(inset).map((p) => [p.x, p.y, z]));
  const positions = [], colors = [];
  for (let i = 1; i < rings.length; i++) band(rings[i - 1], rings[i], FRAME[i][2], positions, colors);
  const back = rings[0], c = new THREE.Color("#9c0f4c");
  for (let i = 0; i < back.length; i++) {
    positions.push(0, 0, -0.2, ...back[i], ...back[(i + 1) % back.length]);
    for (let n = 0; n < 3; n++) colors.push(c.r, c.g, c.b);
  }
  return geometry(positions, colors);
}

const faceZ = (x) => 0.15 - 0.13 * Math.abs(x);

// Two flat halves that meet in a raised line down the middle; the left one is lighter.
// Each half gets darker close to the frame, as if the frame cast a soft shadow on it.
const SHADE = [[0.18, 0.42], [0.2, 0.66], [0.25, 0.9], [0.31, 1]]; // [inset, brightness]

function faceGeometry() {
  const rings = SHADE.map(([inset]) => halfOutline(inset));
  const inner = rings.at(-1);
  const triangles = [];
  for (let r = 1; r < rings.length; r++)
    for (let i = 1; i < inner.length; i++) {
      const a = [r - 1, i - 1], b = [r - 1, i], c = [r, i - 1], d = [r, i];
      triangles.push([a, b, c], [c, b, d]);
    }
  for (const t of THREE.ShapeUtils.triangulateShape(inner, [])) triangles.push(t.map((i) => [rings.length - 1, i]));

  const positions = [], colors = [];
  const tone = { 1: ["#8a0838", "#cf2064"], [-1]: ["#b01450", "#f04a88"] }; // [bottom, top]
  for (const side of [1, -1]) {
    const [low, high] = tone[side].map((c) => new THREE.Color(c));
    for (const t of triangles) {
      let [a, b, c] = t.map(([r, i]) => ({ p: rings[r][i], shade: SHADE[r][1] }));
      const up = b.p.clone().sub(a.p).cross(c.p.clone().sub(a.p)) > 0;
      if (up !== side > 0) [b, c] = [c, b];
      for (const { p, shade } of [a, b, c]) {
        positions.push(p.x * side, p.y, faceZ(p.x));
        const col = low.clone().lerp(high, (p.y + 1) / 2).multiplyScalar(shade);
        colors.push(col.r, col.g, col.b);
      }
    }
  }
  const edge = outline(0.18);
  band(edge.map((p) => [p.x, p.y, 0]), edge.map((p) => [p.x, p.y, faceZ(p.x)]), "#8f0c42", positions, colors);
  return geometry(positions, colors);
}

const TICK = [v2(-0.35, 0.02), v2(-0.07, -0.24), v2(0.4, 0.31)]; // the middle of its strokes
/** The point on the tick where the lightning starts. */
export const SPARK = v2(-0.04, -0.14);

function tickShape() {
  const [a, b, c] = TICK, w = 0.094, r = 0.035;
  const u = b.clone().sub(a).normalize(), v = c.clone().sub(b).normalize();
  const n = v2(-u.y, u.x).multiplyScalar(w), m = v2(-v.y, v.x).multiplyScalar(w);
  const far = (p, d, k) => p.clone().addScaledVector(d, k);
  const corner = (s) => {
    const p = a.clone().addScaledVector(n, s), q = b.clone().addScaledVector(m, s);
    return far(p, u, q.clone().sub(p).cross(v) / u.cross(v));
  };
  const points = [a.clone().sub(n), corner(-1), c.clone().sub(m), c.clone().add(m), corner(1), a.clone().add(n)];
  const shape = new THREE.Shape();
  points.forEach((p, i) => {
    const before = p.clone().sub(points.at(i - 1)).setLength(r), after = points[(i + 1) % points.length].clone().sub(p).setLength(r);
    const start = p.clone().sub(before), end = p.clone().add(after);
    if (i) shape.lineTo(start.x, start.y); else shape.moveTo(start.x, start.y);
    shape.quadraticCurveTo(p.x, p.y, end.x, end.y);
  });
  shape.closePath();
  return shape;
}

/** The shield as a group of meshes. */
export function createShield() {
  const group = new THREE.Group();
  const gloss = { roughness: 0.32, clearcoat: 0.35, clearcoatRoughness: 0.25, metalness: 0 };
  const painted = new THREE.MeshPhysicalMaterial({ ...gloss, vertexColors: true });
  const satin = new THREE.MeshPhysicalMaterial({ vertexColors: true, roughness: 0.5, specularIntensity: 0.35 }); // no mirror image of the flash
  const pale = new THREE.MeshPhysicalMaterial({ color: "#ffe6ef", roughness: 0.5, specularIntensity: 0.35 });
  const dark = new THREE.MeshPhysicalMaterial({ ...gloss, color: "#a3124f" });

  const shape = tickShape();
  const solid = { bevelSegments: 3, curveSegments: 6 };
  const tick = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, { ...solid, depth: 0.1, bevelSize: 0.022, bevelThickness: 0.03, bevelOffset: -0.012 }), pale);
  tick.position.z = 0.12;
  const edge = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, { ...solid, depth: 0.1, bevelSize: 0.01, bevelThickness: 0.01, bevelOffset: 0.026 }), dark);
  edge.position.z = 0.065;

  group.add(new THREE.Mesh(frameGeometry(), painted), new THREE.Mesh(faceGeometry(), satin), edge, tick);
  return group;
}
