/* Realistic 3D neural fly-through background (Canvas 2D, zero external dependencies) */
const PALETTE = [
  [245, 158, 11],  // amber
  [236, 72, 153],  // pink
  [45, 212, 191],  // turquoise
  [57, 255, 20]    // neon green
];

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
  const DEPTH = 1400;
  const FOV = 520;
  let w = 0;
  let h = 0;
  let neurons = [];
  let signals = [];
  const cam = { x: 0, y: 0, tx: 0, ty: 0 };

  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = window.innerWidth;
    h = window.innerHeight;
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function spawn(z) {
    const spread = Math.max(w, h) * 1.6;
    const c = PALETTE[Math.floor(Math.random() * PALETTE.length)];
    return {
      x: (Math.random() - 0.5) * spread,
      y: (Math.random() - 0.5) * spread,
      z,
      r: 5 + Math.random() * 7,
      c,
      phase: Math.random() * Math.PI * 2,
      fire: 0,
      dendrites: Array.from({ length: 3 + Math.floor(Math.random() * 4) }, () => ({
        a: Math.random() * Math.PI * 2,
        len: 18 + Math.random() * 34,
        bend: (Math.random() - 0.5) * 1.2
      }))
    };
  }

  function build() {
    const count = w < 640 ? 110 : 190;
    neurons = Array.from({ length: count }, () => spawn(Math.random() * DEPTH));
    signals = [];
  }

  function project(n) {
    const z = n.z;
    if (z < 1) return null;
    const s = FOV / z;
    return { x: w / 2 + (n.x - cam.x) * s, y: h / 2 + (n.y - cam.y) * s, s };
  }

  function fog(z) {
    const t = 1 - z / DEPTH;
    return Math.max(0, Math.min(1, t * t * 1.4));
  }

  function drawNeuron(n, p, t) {
    const a = fog(n.z);
    if (a < 0.02) return;
    const [r, g, b] = n.c;
    const pulse = 1 + Math.sin(t * 1.8 + n.phase) * 0.18 + n.fire * 0.8;
    const rad = Math.max(0.8, n.r * p.s * pulse);

    // Dendrites: organic curved branches
    ctx.lineCap = "round";
    ctx.strokeStyle = `rgba(${r},${g},${b},${(a * 0.45).toFixed(3)})`;
    ctx.lineWidth = Math.max(0.5, rad * 0.22);
    for (const d of n.dendrites) {
      const len = d.len * p.s * 2.2;
      const ex = p.x + Math.cos(d.a) * len;
      const ey = p.y + Math.sin(d.a) * len;
      const cx = p.x + Math.cos(d.a + d.bend) * len * 0.6;
      const cy = p.y + Math.sin(d.a + d.bend) * len * 0.6;
      ctx.beginPath();
      ctx.moveTo(p.x, p.y);
      ctx.quadraticCurveTo(cx, cy, ex, ey);
      ctx.stroke();
    }

    // Soft halo (bloom)
    const halo = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, rad * 5);
    halo.addColorStop(0, `rgba(${r},${g},${b},${(a * (0.35 + n.fire * 0.5)).toFixed(3)})`);
    halo.addColorStop(1, `rgba(${r},${g},${b},0)`);
    ctx.fillStyle = halo;
    ctx.beginPath();
    ctx.arc(p.x, p.y, rad * 5, 0, Math.PI * 2);
    ctx.fill();

    // Soma with bright nucleus
    const core = ctx.createRadialGradient(p.x - rad * 0.3, p.y - rad * 0.3, 0, p.x, p.y, rad);
    core.addColorStop(0, `rgba(255,255,255,${a.toFixed(3)})`);
    core.addColorStop(0.35, `rgba(${r},${g},${b},${a.toFixed(3)})`);
    core.addColorStop(1, `rgba(${r},${g},${b},${(a * 0.2).toFixed(3)})`);
    ctx.fillStyle = core;
    ctx.beginPath();
    ctx.arc(p.x, p.y, rad, 0, Math.PI * 2);
    ctx.fill();
  }

  function frame(ts = 0) {
    const t = ts * 0.001;
    ctx.fillStyle = "rgba(0,0,0,0.92)";
    ctx.fillRect(0, 0, w, h);

    // Camera drift: slow cinematic dolly + gentle sway
    cam.x += (cam.tx + Math.sin(t * 0.13) * 60 - cam.x) * 0.02;
    cam.y += (cam.ty + Math.cos(t * 0.11) * 40 - cam.y) * 0.02;
    const speed = reduced ? 0 : 2.2;

    const vis = [];
    for (const n of neurons) {
      n.z -= speed;
      if (n.z < 2) Object.assign(n, spawn(DEPTH), { z: DEPTH });
      n.fire *= 0.94;
      const p = project(n);
      if (p && p.x > -200 && p.x < w + 200 && p.y > -200 && p.y < h + 200) vis.push({ n, p });
    }
    vis.sort((a, b) => b.n.z - a.n.z);

    // Axons: curved synaptic links between nearby neurons in 3D
    const maxD = 260;
    for (let i = 0; i < vis.length; i++) {
      const A = vis[i];
      for (let j = i + 1; j < vis.length; j++) {
        const B = vis[j];
        const dz = A.n.z - B.n.z;
        if (dz > maxD || dz < -maxD) continue;
        const d = Math.hypot(A.n.x - B.n.x, A.n.y - B.n.y, dz);
        if (d > maxD) continue;
        const a = (1 - d / maxD) * Math.min(fog(A.n.z), fog(B.n.z));
        if (a < 0.03) continue;
        const mx = (A.p.x + B.p.x) / 2 + (A.p.y - B.p.y) * 0.15;
        const my = (A.p.y + B.p.y) / 2 + (B.p.x - A.p.x) * 0.15;
        ctx.strokeStyle = `rgba(200,230,255,${(a * 0.4).toFixed(3)})`;
        ctx.lineWidth = Math.max(0.4, 1.6 * Math.min(A.p.s, B.p.s));
        ctx.beginPath();
        ctx.moveTo(A.p.x, A.p.y);
        ctx.quadraticCurveTo(mx, my, B.p.x, B.p.y);
        ctx.stroke();
        if (!reduced && signals.length < 140 && Math.random() < 0.0015) {
          signals.push({ A: A.n, B: B.n, k: 0, c: A.n.c });
        }
      }
    }

    for (const { n, p } of vis) drawNeuron(n, p, t);

    // Action potentials travelling along axons
    signals = signals.filter((s) => {
      s.k += 0.018;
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
      const [r, g, b] = s.c;
      const gr = ctx.createRadialGradient(x, y, 0, x, y, 10);
      gr.addColorStop(0, `rgba(255,255,255,${a.toFixed(3)})`);
      gr.addColorStop(0.4, `rgba(${r},${g},${b},${(a * 0.8).toFixed(3)})`);
      gr.addColorStop(1, `rgba(${r},${g},${b},0)`);
      ctx.fillStyle = gr;
      ctx.beginPath();
      ctx.arc(x, y, 10, 0, Math.PI * 2);
      ctx.fill();
      return true;
    });

    // Vignette for cinematic depth
    const vg = ctx.createRadialGradient(w / 2, h / 2, Math.min(w, h) * 0.3, w / 2, h / 2, Math.max(w, h) * 0.75);
    vg.addColorStop(0, "rgba(0,0,0,0)");
    vg.addColorStop(1, "rgba(0,0,0,0.55)");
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
