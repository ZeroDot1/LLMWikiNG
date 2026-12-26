/* Pre-rendered neuron sprites in a confocal / Brainbow fluorescence-microscopy style.
   Drawing detailed neurons once to offscreen canvases keeps the per-frame cost low. */

const FLUOR = [
  [255, 176, 64],   // amber (YFP-like)
  [255, 90, 170],   // magenta (tdTomato-like)
  [70, 225, 205],   // cyan/teal (CFP-like)
  [120, 255, 90],   // green (GFP-like)
  [175, 115, 255],  // violet (BFP-like)
  [255, 120, 75]    // coral (mOrange-like)
];

const SIZE = 320;
const BLUR_LEVELS = [0, 1.0, 2.5, 4.5, 7.0];

function rnd(a, b) {
  return a + Math.random() * (b - a);
}

function branch(ctx, x, y, angle, len, width, depth, color) {
  if (depth <= 0 || len < 3) return;
  const [r, g, b] = color;
  const bend = rnd(-0.35, 0.35);
  const ex = x + Math.cos(angle) * len;
  const ey = y + Math.sin(angle) * len;
  const cx = x + Math.cos(angle + bend) * len * 0.55;
  const cy = y + Math.sin(angle + bend) * len * 0.55;

  ctx.strokeStyle = `rgba(${r},${g},${b},${0.35 + depth * 0.1})`;
  ctx.lineWidth = width;
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.quadraticCurveTo(cx, cy, ex, ey);
  ctx.stroke();

  // Dendritic spines & glowing synaptic boutons along distal branches
  if (depth <= 2) {
    ctx.fillStyle = `rgba(${r},${g},${b},0.55)`;
    const spines = Math.floor(len / 6);
    for (let i = 0; i < spines; i++) {
      const t = Math.random();
      const sx = x + (ex - x) * t + rnd(-2.2, 2.2);
      const sy = y + (ey - y) * t + rnd(-2.2, 2.2);
      ctx.beginPath();
      ctx.arc(sx, sy, rnd(0.5, 1.1), 0, Math.PI * 2);
      ctx.fill();
    }
    if (depth === 1) {
      ctx.fillStyle = "rgba(255,255,255,0.7)";
      ctx.beginPath();
      ctx.arc(ex, ey, rnd(1.0, 1.6), 0, Math.PI * 2);
      ctx.fill();
    }
  }

  const kids = depth > 2 ? 2 : Math.random() < 0.7 ? 2 : 1;
  for (let k = 0; k < kids; k++) {
    branch(ctx, ex, ey, angle + rnd(-0.6, 0.6), len * rnd(0.62, 0.8), Math.max(0.4, width * 0.68), depth - 1, color);
  }
}

function drawNeuron(ctx, color, type) {
  const cx = SIZE / 2;
  const cy = SIZE / 2;
  const [r, g, b] = color;
  ctx.lineCap = "round";

  if (type === "pyramidal") {
    // Apical dendrite (long, one direction) + basal dendrites
    const up = -Math.PI / 2 + rnd(-0.25, 0.25);
    branch(ctx, cx, cy, up, rnd(40, 55), 3.2, 5, color);
    for (let i = 0; i < 4; i++) {
      branch(ctx, cx, cy, Math.PI / 2 + rnd(-1.3, 1.3), rnd(18, 28), 2.2, 4, color);
    }
  } else if (type === "purkinje") {
    // Dense fan-shaped dendritic arbor
    for (let i = 0; i < 3; i++) {
      branch(ctx, cx, cy, -Math.PI / 2 + rnd(-0.55, 0.55), rnd(34, 48), 2.8, 5, color);
    }
    branch(ctx, cx, cy, Math.PI / 2 + rnd(-0.2, 0.2), rnd(20, 30), 1.8, 3, color);
  } else if (type === "astrocyte") {
    // Star-shaped glia with fine radiating processes
    const n = 9 + Math.floor(Math.random() * 4);
    for (let i = 0; i < n; i++) {
      branch(ctx, cx, cy, (i / n) * Math.PI * 2 + rnd(-0.2, 0.2), rnd(20, 32), 1.8, 4, color);
    }
  } else if (type === "basket") {
    // Interneuron / basket cell with dense local axonal arbor
    const n = 7 + Math.floor(Math.random() * 3);
    for (let i = 0; i < n; i++) {
      branch(ctx, cx, cy, (i / n) * Math.PI * 2 + rnd(-0.25, 0.25), rnd(24, 36), 2.0, 5, color);
    }
  } else if (type === "oligodendrocyte") {
    // Radial processes with bright myelin-sheath internode segments
    const n = 6 + Math.floor(Math.random() * 3);
    for (let i = 0; i < n; i++) {
      const a = (i / n) * Math.PI * 2 + rnd(-0.2, 0.2);
      const dist = rnd(30, 48);
      branch(ctx, cx, cy, a, dist, 1.9, 3, color);
      const mx = cx + Math.cos(a) * dist * 0.65;
      const my = cy + Math.sin(a) * dist * 0.65;
      ctx.save();
      ctx.translate(mx, my);
      ctx.rotate(a);
      ctx.fillStyle = `rgba(${r},${g},${b},0.65)`;
      ctx.fillRect(-7, -2.5, 14, 5);
      ctx.restore();
    }
  } else if (type === "microglia") {
    // Ramified surveillance processes with fine filopodia
    const n = 5 + Math.floor(Math.random() * 3);
    for (let i = 0; i < n; i++) {
      branch(ctx, cx, cy, (i / n) * Math.PI * 2 + rnd(-0.35, 0.35), rnd(26, 40), 1.6, 5, color);
    }
  } else if (type === "chandelier") {
    // Vertical axonal cartridges descending from apical branches
    branch(ctx, cx, cy, -Math.PI / 2 + rnd(-0.2, 0.2), rnd(30, 42), 2.4, 4, color);
    for (let i = -2; i <= 2; i++) {
      const sx = cx + i * 11 + rnd(-2, 2);
      const sy = cy + rnd(-4, 6);
      branch(ctx, sx, sy, Math.PI / 2 + rnd(-0.12, 0.12), rnd(24, 34), 1.5, 3, color);
    }
  } else {
    // Stellate / multipolar: radial dendrites
    const n = 5 + Math.floor(Math.random() * 3);
    for (let i = 0; i < n; i++) {
      branch(ctx, cx, cy, (i / n) * Math.PI * 2 + rnd(-0.3, 0.3), rnd(22, 34), 2.4, 4, color);
    }
  }

  // Soma glow
  const halo = ctx.createRadialGradient(cx, cy, 0, cx, cy, 34);
  halo.addColorStop(0, `rgba(${r},${g},${b},0.55)`);
  halo.addColorStop(1, `rgba(${r},${g},${b},0)`);
  ctx.fillStyle = halo;
  ctx.beginPath();
  ctx.arc(cx, cy, 34, 0, Math.PI * 2);
  ctx.fill();

  // Soma body (pyramidal = teardrop, stellate = round)
  ctx.fillStyle = `rgba(${r},${g},${b},0.95)`;
  ctx.beginPath();
  if (type === "pyramidal") {
    ctx.moveTo(cx, cy - 13);
    ctx.quadraticCurveTo(cx + 11, cy + 2, cx + 7, cy + 8);
    ctx.quadraticCurveTo(cx, cy + 12, cx - 7, cy + 8);
    ctx.quadraticCurveTo(cx - 11, cy + 2, cx, cy - 13);
  } else {
    ctx.ellipse(cx, cy, 9, 8, rnd(0, Math.PI), 0, Math.PI * 2);
  }
  ctx.fill();

  // Subtle soma membrane rim highlight & Nissl-body micro-granules
  ctx.strokeStyle = "rgba(255,255,255,0.35)";
  ctx.lineWidth = 0.8;
  ctx.stroke();
  ctx.fillStyle = `rgba(${r},${g},${b},0.45)`;
  for (let i = 0; i < 4; i++) {
    ctx.beginPath();
    ctx.arc(cx + rnd(-5, 5), cy + rnd(-4, 5), rnd(0.6, 1.1), 0, Math.PI * 2);
    ctx.fill();
  }

  // Nucleus (darker, as seen under fluorescence) with bright nucleolus
  ctx.fillStyle = `rgba(${Math.floor(r * 0.35)},${Math.floor(g * 0.35)},${Math.floor(b * 0.35)},0.85)`;
  ctx.beginPath();
  ctx.ellipse(cx, cy + 1, 4.2, 3.6, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = "rgba(255,255,255,0.8)";
  ctx.beginPath();
  ctx.arc(cx + 1, cy, 1.1, 0, Math.PI * 2);
  ctx.fill();
}

function makeCanvas() {
  const c = typeof OffscreenCanvas !== "undefined" ? new OffscreenCanvas(SIZE, SIZE) : document.createElement("canvas");
  c.width = SIZE;
  c.height = SIZE;
  return c;
}

/** Returns sprite variants; each variant holds [sharp, softBlur, strongBlur] canvases for depth of field. */
export function buildNeuronSprites(count = 48) {
  const types = [
    "pyramidal",
    "stellate",
    "purkinje",
    "astrocyte",
    "basket",
    "oligodendrocyte",
    "microglia",
    "chandelier"
  ];
  const sprites = [];
  for (let i = 0; i < count; i++) {
    const color = FLUOR[i % FLUOR.length];
    const type = types[i % types.length];
    const base = makeCanvas();
    drawNeuron(base.getContext("2d"), color, type);

    const levels = BLUR_LEVELS.map((px) => {
      if (px === 0) return base;
      const c = makeCanvas();
      const cctx = c.getContext("2d");
      if ("filter" in cctx) {
        cctx.filter = `blur(${px}px)`;
        cctx.drawImage(base, 0, 0);
        return c;
      }
      return base;
    });
    sprites.push({ levels, color, size: SIZE });
  }
  return sprites;
}

/** Non-blocking async sprite builder yielding between chunks via scheduler.yield (ES2026). */
export async function buildNeuronSpritesAsync(
  count = 64,
  chunkSize = Math.min(12, Math.max(4, Math.floor((navigator.hardwareConcurrency || 4) / 2)))
) {
  const types = [
    "pyramidal", "stellate", "purkinje", "astrocyte",
    "basket", "oligodendrocyte", "microglia", "chandelier"
  ];
  const sprites = [];
  const yieldFrame = () =>
    globalThis.scheduler?.yield?.() ?? new Promise((resolve) => setTimeout(resolve, 0));

  for (let i = 0; i < count; i++) {
    const color = FLUOR[i % FLUOR.length];
    const type = types[i % types.length];
    const base = makeCanvas();
    drawNeuron(base.getContext("2d"), color, type);

    const levels = BLUR_LEVELS.map((px) => {
      if (px === 0) return base;
      const c = makeCanvas();
      const cctx = c.getContext("2d");
      if ("filter" in cctx) {
        cctx.filter = `blur(${px}px)`;
        cctx.drawImage(base, 0, 0);
        return c;
      }
      return base;
    });
    sprites.push({ levels, color, size: SIZE });
    if ((i + 1) % chunkSize === 0 && i + 1 < count) {
      await yieldFrame();
    }
  }
  return sprites;
}
