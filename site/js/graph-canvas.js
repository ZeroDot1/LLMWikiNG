/* 3D Perspective Neural Network Background Canvas (Zero External Dependencies) */
const ACCENT_COLORS = ["#f59e0b", "#ec4899", "#2dd4bf", "#39ff14"];

export async function initGraphCanvas() {
  let canvas = document.getElementById("neural-bg-canvas");
  if (!canvas) {
    canvas = document.createElement("canvas");
    canvas.id = "neural-bg-canvas";
    canvas.setAttribute("aria-hidden", "true");
    document.body.prepend(canvas);
  }
  canvas.style.cssText = "position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:0;opacity:0.85;";
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let width = 0;
  let height = 0;
  let nodes = [];
  const fov = 420;
  const pointer = { x: 0, y: 0, active: false };

  function resize() {
    const rect = canvas.parentElement.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = rect.width || window.innerWidth;
    height = rect.height || window.innerHeight;
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function createNodes() {
    const count = width < 640 ? 95 : 165;
    const spreadX = width * 1.45;
    const spreadY = height * 1.45;
    nodes = Array.from({ length: count }, (_, i) => ({
      x: (Math.random() - 0.5) * spreadX,
      y: (Math.random() - 0.5) * spreadY,
      z: (Math.random() - 0.5) * 520,
      r: 4.5 + Math.random() * 5.0,
      phase: Math.random() * Math.PI * 2,
      color: ACCENT_COLORS[i % ACCENT_COLORS.length]
    }));
  }

  function project(n, angleY, angleX) {
    const cosY = Math.cos(angleY);
    const sinY = Math.sin(angleY);
    const x1 = n.x * cosY - n.z * sinY;
    const z1 = n.z * cosY + n.x * sinY;

    const cosX = Math.cos(angleX);
    const sinX = Math.sin(angleX);
    const y2 = n.y * cosX - z1 * sinX;
    const z2 = z1 * cosX + n.y * sinX;

    const depth = fov + z2 + 260;
    if (depth <= 20) return null;
    const scale = fov / depth;
    return {
      sx: width * 0.5 + x1 * scale,
      sy: height * 0.5 + y2 * scale,
      scale,
      z: z2
    };
  }

  function drawFrame(ts = 0) {
    ctx.clearRect(0, 0, width, height);
    const t = ts * 0.001;
    const angleY = prefersReducedMotion ? 0.2 : t * 0.14 + (pointer.active ? pointer.x * 0.3 : 0);
    const angleX = prefersReducedMotion ? 0.1 : Math.sin(t * 0.2) * 0.18 + (pointer.active ? pointer.y * 0.2 : 0);

    const projected = nodes.map((n) => {
      if (!prefersReducedMotion) {
        n.z -= 1.35;
        if (n.z < -220) n.z = 480;
      }
      return { n, p: project(n, angleY, angleX) };
    }).filter((item) => item.p);
    projected.sort((a, b) => b.p.z - a.p.z);

    const maxDist = width < 640 ? 120 : 165;
    for (let i = 0; i < projected.length; i++) {
      const a = projected[i];
      for (let j = i + 1; j < projected.length; j++) {
        const b = projected[j];
        const dx = a.p.sx - b.p.sx;
        const dy = a.p.sy - b.p.sy;
        const dist = Math.hypot(dx, dy);
        if (dist < maxDist) {
          const depthAlpha = Math.min(a.p.scale, b.p.scale);
          const alpha = (1 - dist / maxDist) * 0.5 * depthAlpha;
          ctx.strokeStyle = `rgba(255, 255, 255, ${Math.min(0.65, alpha).toFixed(3)})`;
          ctx.lineWidth = Math.max(0.6, 1.3 * depthAlpha);
          ctx.beginPath();
          ctx.moveTo(a.p.sx, a.p.sy);
          ctx.lineTo(b.p.sx, b.p.sy);
          ctx.stroke();

          if ((i + j) % 7 === 0) {
            const pPos = (t * 0.7 + a.n.phase) % 1;
            const px = a.p.sx + (b.p.sx - a.p.sx) * pPos;
            const py = a.p.sy + (b.p.sy - a.p.sy) * pPos;
            ctx.fillStyle = a.n.color;
            ctx.beginPath();
            ctx.arc(px, py, Math.max(1, 2.2 * depthAlpha), 0, Math.PI * 2);
            ctx.fill();
          }
        }
      }

      const pulse = 1 + Math.sin(t * 2.2 + a.n.phase) * 0.25;
      const radius = Math.max(1.2, a.n.r * a.p.scale * pulse);
      ctx.save();
      ctx.shadowColor = a.n.color;
      ctx.shadowBlur = 18 * a.p.scale;
      ctx.fillStyle = a.n.color;
      ctx.beginPath();
      ctx.arc(a.p.sx, a.p.sy, radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    if (!prefersReducedMotion) {
      requestAnimationFrame(drawFrame);
    }
  }

  resize();
  createNodes();
  drawFrame();

  window.addEventListener("resize", () => {
    resize();
    createNodes();
  });

  window.addEventListener("mousemove", (e) => {
    pointer.x = (e.clientX / window.innerWidth - 0.5) * 2;
    pointer.y = (e.clientY / window.innerHeight - 0.5) * 2;
    pointer.active = true;
  });
}
