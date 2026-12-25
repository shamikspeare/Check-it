import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { createLightning } from "./lightning.js";
import { createShield, outline, SPARK } from "./shield-model.js";

// The resting pose, in radians: turned to the left so the right edge shows its thickness, with the top leaning left.
const REST = { x: 0.06, y: -0.46, z: 0.12 };

function canvasTexture(size, draw) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  draw(canvas.getContext("2d"), size);
  return new THREE.CanvasTexture(canvas);
}

// A soft pink glow in the shape of the shield.
function createGlow() {
  const span = 3.2;
  const alphaMap = canvasTexture(256, (c, size) => {
    c.fillStyle = "#000";
    c.fillRect(0, 0, size, size);
    c.shadowColor = "#fff";
    c.shadowBlur = 34;
    c.shadowOffsetX = size * 2; // draw the shape off the canvas, so only its blurred shadow lands on it
    c.fillStyle = "#fff";
    c.beginPath();
    for (const p of outline(0)) c.lineTo((p.x / span + 0.5) * size - size * 2, (0.5 - p.y / span) * size);
    c.fill();
  });
  const mesh = new THREE.Mesh(
    new THREE.PlaneGeometry(span, span),
    new THREE.MeshBasicMaterial({ color: "#ff2e93", alphaMap, transparent: true, depthWrite: false, toneMapped: false }),
  );
  mesh.position.z = -0.22;
  return mesh;
}

// The bright burst at the corner of the tick, where the bolts start.
function createBurst() {
  const map = canvasTexture(128, (c, size) => {
    const g = c.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
    g.addColorStop(0, "rgba(255,255,255,1)");
    g.addColorStop(0.18, "rgba(255,240,255,.85)");
    g.addColorStop(0.45, "rgba(214,120,255,.3)");
    g.addColorStop(1, "rgba(214,120,255,0)");
    c.fillStyle = g;
    c.fillRect(0, 0, size, size);
  });
  map.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map, transparent: true, depthTest: false, depthWrite: false, toneMapped: false }));
  sprite.position.set(SPARK.x, SPARK.y, 0.32);
  sprite.renderOrder = 3;
  return sprite;
}

/** Draws the shield into `container` on a transparent canvas. Returns a function that removes it. Throws without WebGL. */
export function mountShield(container) {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.setClearColor(0x000000, 0);
  renderer.domElement.style.cssText = "display:block;width:100%;height:100%";
  container.append(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 20);
  camera.position.z = 5.9;

  const room = new RoomEnvironment();
  const pmrem = new THREE.PMREMGenerator(renderer);
  const environment = pmrem.fromScene(room, 0.04);
  room.dispose();
  pmrem.dispose();
  scene.environment = environment.texture;
  scene.environmentIntensity = 0.55;

  const key = new THREE.DirectionalLight("#ffffff", 2.1);
  key.position.set(-2.5, 3, 4);
  const side = new THREE.DirectionalLight("#ff9ccb", 1.2);
  side.position.set(4, -1, 1.5);
  const flash = new THREE.PointLight("#ffb4f4", 0, 2);
  flash.position.set(SPARK.x, SPARK.y, 0.75);

  const shield = new THREE.Group();
  const glow = createGlow(), burst = createBurst(), lightning = createLightning();
  shield.add(createShield(), glow, burst, lightning.group, flash);
  shield.rotation.set(REST.x, REST.y, REST.z);
  scene.add(key, side, shield);

  const setLight = (power) => {
    flash.intensity = 0.3 + 1.5 * power;
    glow.material.opacity = 0.5 + 0.25 * power;
    burst.material.opacity = (0.25 + 0.75 * power) * THREE.MathUtils.clamp(Math.cos(shield.rotation.y) * Math.cos(shield.rotation.x) * 3, 0, 1); // hidden from behind
    burst.scale.setScalar(0.4 + 0.3 * power);
  };

  const draw = () => renderer.render(scene, camera);

  let frame = 0, last = 0, time = 0, light = 0.5;
  // Springs that pull the shield to where the pointer wants it, and back to its resting pose.
  const yaw = { at: 0, speed: 0 }, pitch = { at: 0, speed: 0 }, grow = { at: 0, speed: 0 };
  const pull = (s, to, dt) => { s.speed += ((to - s.at) * 70 - s.speed * 11) * dt; s.at += s.speed * dt; };
  const hover = { on: false, x: 0, y: 0 }; // x and y: -1 to 1 across the canvas
  let drag = null; // while held: the pointer's last place and the turn so far

  function tick(now) {
    frame = requestAnimationFrame(tick);
    const dt = Math.min((now - last) / 1000, 0.05);
    last = now;
    time += dt;
    const active = hover.on || drag;
    pull(yaw, drag ? drag.yaw : hover.on ? hover.x * 0.75 : 0, dt);
    pull(pitch, drag ? drag.pitch : hover.on ? hover.y * 0.6 : 0, dt);
    pull(grow, active ? 1 : 0, dt);
    shield.rotation.set(
      REST.x + 0.03 * Math.sin(time * 0.9) + pitch.at,
      REST.y + 0.07 * Math.sin(time * 0.7) + yaw.at,
      REST.z + 0.015 * Math.sin(time * 0.6),
    );
    shield.scale.setScalar(1 + 0.05 * grow.at);
    shield.position.y = 0.035 * Math.sin(time * 1.3);
    lightning.aim(hover.on && !drag ? underPointer() : null);
    light += (lightning.update(dt, time) - light) * (1 - Math.exp(-dt * 9)); // smoothed, so the light never strobes
    setLight(light);
    draw();
  }

  const start = () => { if (!frame && !calm) { last = performance.now(); frame = requestAnimationFrame(tick); } };
  const stop = () => { cancelAnimationFrame(frame); frame = 0; };

  const sizes = new ResizeObserver(() => {
    const { clientWidth: w, clientHeight: h } = container;
    if (!w || !h) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    draw();
    shapeHandle();
  });

  // Nothing is drawn while the shield is scrolled out of view.
  const views = new IntersectionObserver((entries) => (entries.at(-1).isIntersecting ? start() : stop()));

  // Only the shield itself takes the pointer. The empty corners of the canvas let clicks through to the page.
  const handle = document.createElement("div");
  handle.style.cssText = "position:absolute;inset:0;pointer-events:auto;cursor:grab;touch-action:pan-y;user-select:none";
  function shapeHandle() {
    const pose = new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(REST.x, REST.y, REST.z));
    const corners = outline(0).map(({ x, y }) => {
      const p = new THREE.Vector3(x * 1.05, y * 1.05, 0).applyMatrix4(pose).project(camera);
      return `${(50 + p.x * 50).toFixed(1)}% ${(50 - p.y * 50).toFixed(1)}%`;
    });
    handle.style.clipPath = `polygon(${corners.join(",")})`;
  }

  // The point on the front of the shield that is under the pointer.
  const ray = new THREE.Raycaster(), front = new THREE.Plane(), spot = new THREE.Vector3();
  function underPointer() {
    shield.updateMatrixWorld();
    front.set(new THREE.Vector3(0, 0, 1), -0.3).applyMatrix4(shield.matrixWorld);
    ray.setFromCamera(new THREE.Vector2(hover.x, -hover.y), camera);
    return ray.ray.intersectPlane(front, spot) && shield.worldToLocal(spot);
  }

  function move(e) {
    const box = container.getBoundingClientRect();
    hover.x = ((e.clientX - box.left) / box.width) * 2 - 1;
    hover.y = ((e.clientY - box.top) / box.height) * 2 - 1;
    hover.on = e.pointerType !== "touch";
    if (!drag) return;
    drag.yaw += ((e.clientX - drag.x) / box.width) * 5;
    drag.pitch = THREE.MathUtils.clamp(drag.pitch + ((e.clientY - drag.y) / box.height) * 4, -1.1, 1.1);
    drag.x = e.clientX;
    drag.y = e.clientY;
  }
  function grab(e) {
    if (e.button) return;
    handle.setPointerCapture(e.pointerId);
    handle.style.cursor = "grabbing";
    drag = { x: e.clientX, y: e.clientY, yaw: yaw.at, pitch: pitch.at };
    lightning.strikeAll();
  }
  function release() {
    if (!drag) return;
    drag = null;
    handle.style.cursor = "grab";
    yaw.at -= Math.PI * 2 * Math.round(yaw.at / (Math.PI * 2)); // go back the short way after a full spin
  }
  if (!calm) {
    container.append(handle);
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerdown", grab);
    handle.addEventListener("pointerleave", () => { hover.on = false; });
    for (const end of ["pointerup", "pointercancel", "lostpointercapture"]) handle.addEventListener(end, release);
  }

  if (calm) lightning.freeze();
  setLight(calm ? 0.7 : light);
  sizes.observe(container);
  views.observe(container);

  return () => {
    stop();
    sizes.disconnect();
    views.disconnect();
    handle.remove();
    scene.traverse((o) => {
      o.geometry?.dispose();
      o.material?.map?.dispose();
      o.material?.alphaMap?.dispose();
      o.material?.dispose();
    });
    environment.dispose();
    renderer.dispose();
    renderer.forceContextLoss();
    renderer.domElement.remove();
  };
}
