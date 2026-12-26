/* Async Interactive MAGMA Knowledge Graph Canvas */
const ACCENT_COLORS = ["#f59e0b", "#ec4899", "#2dd4bf", "#39ff14"];

export async function initGraphCanvas() {
  let canvas = document.getElementById("graph-canvas");
  if (!canvas) {
    canvas = document.createElement("canvas");
    canvas.id = "neural-bg-canvas";
    canvas.setAttribute("aria-hidden", "true");
    canvas.style.cssText = "position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:0;opacity:0.78;";
    document.body.prepend(canvas);
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let width = 0;
  let height = 0;
  let nodes = [];
  const pointer = { x: -9999, y: -9999 };

  function resize() {
    const rect = canvas.parentElement.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = rect.width;
    height = rect.height;
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function createNodes() {
    const count = width < 640 ? 32 : 56;
    nodes = Array.from({ length: count }, (_, i) => ({
      x: Math.random() * width,
      y: Math.random() * height,
      vx: (Math.random() - 0.5) * 0.65,
      vy: (Math.random() - 0.5) * 0.65,
      r: 3 + Math.random() * 3,
      phase: Math.random() * Math.PI * 2,
      color: ACCENT_COLORS[i % ACCENT_COLORS.length]
    }));
  }

  function drawFrame(ts = 0) {
    ctx.clearRect(0, 0, width, height);
    const maxDist = width < 640 ? 130 : 175;
    const t = ts * 0.002;

    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      if (!prefersReducedMotion) {
        a.x += a.vx;
        a.y += a.vy;
        if (a.x < 0 || a.x > width) a.vx *= -1;
        if (a.y < 0 || a.y > height) a.vy *= -1;
      }

      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        const dx = a.x - b.x;
        const dy = a.y - b.y;
        const dist = Math.hypot(dx, dy);
        if (dist < maxDist) {
          const alpha = (1 - dist / maxDist) * 0.55;
          ctx.strokeStyle = `rgba(255, 255, 255, ${alpha.toFixed(3)})`;
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(a.x, a.y);
          ctx.lineTo(b.x, b.y);
          ctx.stroke();
        }
      }

      const pdx = a.x - pointer.x;
      const pdy = a.y - pointer.y;
      const pDist = Math.hypot(pdx, pdy);
      if (pDist < 160) {
        ctx.strokeStyle = a.color;
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(pointer.x, pointer.y);
        ctx.stroke();
      }

      const pulseR = a.r + Math.sin(t + a.phase) * 1.1;
      ctx.save();
      ctx.shadowColor = a.color;
      ctx.shadowBlur = 16;
      ctx.fillStyle = a.color;
      ctx.beginPath();
      ctx.arc(a.x, a.y, Math.max(1.5, pulseR), 0, Math.PI * 2);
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

  canvas.addEventListener("mousemove", (e) => {
    const rect = canvas.getBoundingClientRect();
    pointer.x = e.clientX - rect.left;
    pointer.y = e.clientY - rect.top;
  });

  canvas.addEventListener("mouseleave", () => {
    pointer.x = -9999;
    pointer.y = -9999;
  });
}
