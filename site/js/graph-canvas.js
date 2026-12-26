/* Scientific-style 3D neural fly-through (confocal fluorescence look, Canvas 2D, no external deps) */
import { buildNeuronSpritesAsync } from "./neuron-sprites.js?v=3.3.2.0-4";

export async function initGraphCanvas() {
  let canvas = document.getElementById("neural-bg-canvas");
  if (!canvas) {
    canvas = document.createElement("canvas");
    canvas.id = "neural-bg-canvas";
    canvas.setAttribute("aria-hidden", "true");
    document.body.prepend(canvas);
  }
  canvas.style.cssText = "position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:0;";
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const sprites = await buildNeuronSpritesAsync(64);
  const DEPTH = 1600;
  const FOV = 560;
  const FOCUS = 520;
  let w = 0;
  let h = 0;
  let neurons = [];
  let dust = [];
  let signals = [];
  const cam = { x: 0, y: 0, tx: 0, ty: 0 };
  let lastTs = 0;

  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2.5);
    w = window.innerWidth;
    h = window.innerHeight;
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function spawn(z) {
    const spread = Math.max(w, h) * 1.7;
    return {
      x: (Math.random() - 0.5) * spread,
      y: (Math.random() - 0.5) * spread,
      z,
      scale: 0.35 + Math.random() * 1.25,
      speedFactor: 0.45 + Math.random() * 1.45,
      rot: Math.random() * Math.PI * 2,
      spin: (Math.random() - 0.5) * 0.0008,
      sprite: sprites[Math.floor(Math.random() * sprites.length)],
      fire: 0
    };
  }

  function build() {
    const count = w < 640 ? 120 : 240;
    neurons = Array.from({ length: count }, () => spawn(Math.random() * DEPTH));
    dust = Array.from({ length: w < 640 ? 90 : 180 }, () => ({
      x: (Math.random() - 0.5) * w * 2,
      y: (Math.random() - 0.5) * h * 2,
      z: Math.random() * DEPTH
    }));
    signals = [];
  }

  const project = (n) => {
    if (n.z < 1) return null;
    const s = FOV / n.z;
    return { x: w / 2 + (n.x - cam.x) * s, y: h / 2 + (n.y - cam.y) * s, s };
  };

  // Depth attenuation like light scattering in tissue
  const fog = (z) => {
    const t = 1 - z / DEPTH;
    return Math.max(0, Math.min(1, t * t * 1.5));
  };

  // Depth of field: pick blur level by distance from the focal plane
  const blurLevel = (z) => {
    const d = Math.abs(z - FOCUS);
    return d < 140 ? 0 : d < 280 ? 1 : d < 460 ? 2 : d < 700 ? 3 : 4;
  };

  function drawAxon(A, B, a) {
    const mx = (A.p.x + B.p.x) / 2 + (A.p.y - B.p.y) * 0.18;
    const my = (A.p.y + B.p.y) / 2 + (B.p.x - A.p.x) * 0.18;
    const lw = Math.max(0.35, 1.4 * Math.min(A.p.s, B.p.s));
    const [r, g, b] = A.n.sprite.color;

    // Faint axon membrane
    ctx.strokeStyle = `rgba(${r},${g},${b},${(a * 0.22).toFixed(3)})`;
    ctx.lineWidth = lw;
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.moveTo(A.p.x, A.p.y);
    ctx.quadraticCurveTo(mx, my, B.p.x, B.p.y);
    ctx.stroke();

    // Myelin sheath segments with gaps (nodes of Ranvier)
    if (lw > 0.7) {
      ctx.strokeStyle = `rgba(235,240,255,${(a * 0.18).toFixed(3)})`;
      ctx.lineWidth = lw * 2.2;
      ctx.setLineDash([lw * 9, lw * 2.5]);
      ctx.beginPath();
      ctx.moveTo(A.p.x, A.p.y);
      ctx.quadraticCurveTo(mx, my, B.p.x, B.p.y);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    return { mx, my };
  }

  function frame(ts = 0) {
    const dt = lastTs ? Math.min(2.5, Math.max(0.25, (ts - lastTs) / 16.6667)) : 1;
    lastTs = ts;
    const t = ts * 0.001;
    ctx.globalCompositeOperation = "source-over";
    ctx.fillStyle = "rgba(1,2,6,0.9)";
    ctx.fillRect(0, 0, w, h);

    cam.x += (cam.tx + Math.sin(t * 0.11) * 70 - cam.x) * 0.02 * dt;
    cam.y += (cam.ty + Math.cos(t * 0.09) * 45 - cam.y) * 0.02 * dt;
    const speed = reduced ? 0 : 1.8 * dt;

    // Extracellular particles (out-of-focus specks)
    ctx.fillStyle = "rgba(180,200,255,0.25)";
    for (const d of dust) {
      d.z -= speed * 1.3;
      if (d.z < 2) d.z = DEPTH;
      const s = FOV / d.z;
      const x = w / 2 + (d.x - cam.x) * s;
      const y = h / 2 + (d.y - cam.y) * s;
      const a = fog(d.z) * 0.6;
      if (a < 0.02) continue;
      ctx.globalAlpha = a;
      ctx.beginPath();
      ctx.arc(x, y, Math.max(0.4, 1.6 * s), 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;

    const vis = [];
    for (const n of neurons) {
      n.z -= speed * n.speedFactor;
      n.rot += n.spin;
      n.fire *= 0.95;
      if (n.z < 2) Object.assign(n, spawn(DEPTH));
      const p = project(n);
      if (p && p.x > -300 && p.x < w + 300 && p.y > -300 && p.y < h + 300) vis.push({ n, p });
    }
    vis.sort((a, b) => b.n.z - a.n.z);

    // Fluorescence is additive light
    ctx.globalCompositeOperation = "lighter";

    const maxD = 280;
    for (let i = 0; i < vis.length; i++) {
      const A = vis[i];
      for (let j = i + 1; j < vis.length; j++) {
        const B = vis[j];
        const dz = A.n.z - B.n.z;
        if (dz > maxD || dz < -maxD) continue;
        const d = Math.hypot(A.n.x - B.n.x, A.n.y - B.n.y, dz);
        if (d > maxD) continue;
        const a = (1 - d / maxD) * Math.min(fog(A.n.z), fog(B.n.z));
        if (a < 0.04) continue;
        drawAxon(A, B, a);
        if (!reduced && signals.length < 120 && Math.random() < 0.0012) {
          signals.push({ A: A.n, B: B.n, k: 0 });
        }
      }
    }

    for (const { n, p } of vis) {
      const a = fog(n.z);
      if (a < 0.02) continue;
      const img = n.sprite.levels[blurLevel(n.z)];
      const size = n.sprite.size * p.s * n.scale * 0.9 * (1 + n.fire * 0.15);
      ctx.globalAlpha = Math.min(1, a * (0.85 + n.fire * 0.6));
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(n.rot);
      ctx.drawImage(img, -size / 2, -size / 2, size, size);
      ctx.restore();
    }
    ctx.globalAlpha = 1;

    // Action potentials: calcium-imaging-like flashes travelling along axons
    signals = signals.filter((s) => {
      s.k += 0.016;
      if (s.k >= 1) {
        s.B.fire = 1;
        return false;
      }
      const pa = project(s.A);
      const pb = project(s.B);
      if (!pa || !pb) return false;
      const x = pa.x + (pb.x - pa.x) * s.k;
      const y = pa.y + (pb.y - pa.y) * s.k;
      const a = fog(s.A.z + (s.B.z - s.A.z) * s.k);
      const [r, g, b] = s.A.sprite.color;
      const rad = Math.max(3, 9 * Math.min(pa.s, pb.s) * 2);
      const gr = ctx.createRadialGradient(x, y, 0, x, y, rad);
      gr.addColorStop(0, `rgba(255,255,255,${a.toFixed(3)})`);
      gr.addColorStop(0.35, `rgba(${r},${g},${b},${(a * 0.75).toFixed(3)})`);
      gr.addColorStop(1, `rgba(${r},${g},${b},0)`);
      ctx.fillStyle = gr;
      ctx.beginPath();
      ctx.arc(x, y, rad, 0, Math.PI * 2);
      ctx.fill();
      return true;
    });

    // Lens vignette
    ctx.globalCompositeOperation = "source-over";
    const vg = ctx.createRadialGradient(w / 2, h / 2, Math.min(w, h) * 0.25, w / 2, h / 2, Math.max(w, h) * 0.78);
    vg.addColorStop(0, "rgba(0,0,0,0)");
    vg.addColorStop(1, "rgba(0,0,0,0.6)");
    ctx.fillStyle = vg;
    ctx.fillRect(0, 0, w, h);

    if (!reduced && !document.hidden) requestAnimationFrame(frame);
  }

  resize();
  build();
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, w, h);
  requestAnimationFrame(frame);

  window.addEventListener("resize", () => {
    resize();
    build();
  });
  window.addEventListener("pointermove", (e) => {
    cam.tx = (e.clientX / w - 0.5) * 220;
    cam.ty = (e.clientY / h - 0.5) * 160;
  }, { passive: true });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !reduced) requestAnimationFrame(frame);
  });
}
