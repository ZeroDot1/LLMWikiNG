"""Generate detailed, version-free confocal Brainbow neuron images for LLMWikiNG."""

import math
import random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SITE_DIR = Path(__file__).resolve().parent.parent / "site"
BG = (2, 4, 10)
FLUOR = [
    (255, 176, 64),   # amber
    (255, 90, 170),   # magenta
    (70, 225, 205),   # turquoise
    (120, 255, 90),   # neongreen
    (175, 115, 255),  # violet
    (255, 120, 75),   # coral
]
BADGES = ["OKF v0.3", "Matrix FTS5", "MAGMA Graph", "64 MCP Tools"]


def _load_font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["/usr/share/fonts/TTF/JetBrainsMono-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"]
        if mono
        else ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"]
    )
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _draw_branch(draw: ImageDraw.ImageDraw, rng: random.Random, x: float, y: float, angle: float, length: float, width: float, depth: int, color: tuple[int, int, int], alpha_scale: float = 1.0) -> None:
    if depth <= 0 or length < 4:
        return
    ex = x + math.cos(angle) * length
    ey = y + math.sin(angle) * length
    mx = x + math.cos(angle + rng.uniform(-0.3, 0.3)) * length * 0.52
    my = y + math.sin(angle + rng.uniform(-0.3, 0.3)) * length * 0.52
    alpha = int((90 + depth * 28) * alpha_scale)
    w = max(1, int(round(width)))
    draw.line([(x, y), (mx, my), (ex, ey)], fill=(*color, alpha), width=w)

    if depth <= 2:
        for _ in range(max(1, int(length // 10))):
            t = rng.random()
            sx = x + (ex - x) * t + rng.uniform(-3, 3)
            sy = y + (ey - y) * t + rng.uniform(-3, 3)
            draw.ellipse((sx - 1.2, sy - 1.2, sx + 1.2, sy + 1.2), fill=(*color, int(150 * alpha_scale)))
        if depth == 1:
            draw.ellipse((ex - 1.8, ey - 1.8, ex + 1.8, ey + 1.8), fill=(255, 255, 255, int(190 * alpha_scale)))

    kids = 2 if depth > 2 or rng.random() < 0.72 else 1
    for _ in range(kids):
        _draw_branch(draw, rng, ex, ey, angle + rng.uniform(-0.65, 0.65), length * rng.uniform(0.64, 0.8), max(0.8, width * 0.68), depth - 1, color, alpha_scale)


def _draw_neuron(draw: ImageDraw.ImageDraw, rng: random.Random, cx: float, cy: float, color: tuple[int, int, int], scale: float, alpha_scale: float = 1.0) -> None:
    branches = rng.randint(5, 8)
    for i in range(branches):
        ang = (i / branches) * math.pi * 2 + rng.uniform(-0.25, 0.25)
        _draw_branch(draw, rng, cx, cy, ang, rng.uniform(28, 46) * scale, 2.6 * scale, 4, color, alpha_scale)

    r = 10 * scale
    halo_r = 28 * scale
    draw.ellipse((cx - halo_r, cy - halo_r, cx + halo_r, cy + halo_r), fill=(*color, int(55 * alpha_scale)))
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*color, int(235 * alpha_scale)))
    nr = 4.2 * scale
    draw.ellipse((cx - nr, cy - nr, cx + nr, cy + nr), fill=(color[0] // 3, color[1] // 3, color[2] // 3, int(220 * alpha_scale)))
    draw.ellipse((cx, cy - 1.5 * scale, cx + 2.2 * scale, cy + 0.7 * scale), fill=(255, 255, 255, int(210 * alpha_scale)))


def _draw_neural_bg(w: int, h: int, seed: int, count: int = 26) -> Image.Image:
    rng = random.Random(seed)
    base = Image.new("RGBA", (w, h), (*BG, 255))

    # Background out-of-focus bokeh neurons + extracellular dust
    bg_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bg_draw = ImageDraw.Draw(bg_layer)
    for _ in range(count * 3):
        dx, dy = rng.randint(0, w), rng.randint(0, h)
        bg_draw.ellipse((dx - 1.5, dy - 1.5, dx + 1.5, dy + 1.5), fill=(180, 200, 255, 65))
    for _ in range(count // 2):
        _draw_neuron(bg_draw, rng, rng.randint(40, w - 40), rng.randint(40, h - 40), rng.choice(FLUOR), rng.uniform(0.7, 1.1), 0.55)
    bg_layer = bg_layer.filter(ImageFilter.GaussianBlur(radius=4.5))
    base = Image.alpha_composite(base, bg_layer)

    # Foreground sharp neurons + connecting axons
    fg_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fg_draw = ImageDraw.Draw(fg_layer)
    pts = [(rng.randint(50, w - 50), rng.randint(50, h - 50), rng.choice(FLUOR)) for _ in range(count)]
    for i, (x1, y1, c1) in enumerate(pts):
        for x2, y2, _ in pts[i + 1 :]:
            if math.hypot(x1 - x2, y1 - y2) < min(w, h) * 0.42:
                mx = (x1 + x2) / 2 + (y1 - y2) * 0.14
                my = (y1 + y2) / 2 + (x2 - x1) * 0.14
                fg_draw.line([(x1, y1), (mx, my), (x2, y2)], fill=(*c1, 80), width=2)
    for x, y, c in pts:
        _draw_neuron(fg_draw, rng, x, y, c, rng.uniform(0.75, 1.25), 0.95)
    fg_layer = fg_layer.filter(ImageFilter.GaussianBlur(radius=0.7))
    return Image.alpha_composite(base, fg_layer)


def _render_card(filename: str, w: int, h: int, seed: int) -> None:
    img = _draw_neural_bg(w, h, seed, count=28)
    draw = ImageDraw.Draw(img)
    pad = 64
    draw.rounded_rectangle((pad, pad, w - pad, h - pad), radius=24, fill=(4, 8, 18, 188), outline=(70, 225, 205, 130), width=2)

    f_title = _load_font(68 if w == h else 64)
    f_sub = _load_font(30 if w == h else 28)
    f_badge = _load_font(20, mono=True)
    f_url = _load_font(22, mono=True)

    cx = w // 2
    y = h // 2 - (130 if w == h else 95)
    draw.text((cx, y), "LLMWikiNG", font=f_title, fill=(255, 255, 255, 255), anchor="mm")
    draw.text((cx, y + 66), "Your Knowledge. Your AI. Fully Self-Hosted.", font=f_sub, fill=(70, 225, 205, 255), anchor="mm")

    bx, by = cx - 280, y + 135
    for idx, label in enumerate(BADGES):
        col = FLUOR[idx % len(FLUOR)]
        x0 = bx + (idx % 2) * 290 if w == h else (cx - 460 + idx * 235)
        y0 = by + (idx // 2) * 56 if w == h else by
        bw = 260 if w == h else 215
        draw.rounded_rectangle((x0, y0, x0 + bw, y0 + 42), radius=10, fill=(10, 16, 30, 230), outline=(*col, 210), width=2)
        draw.text((x0 + bw // 2, y0 + 21), label, font=f_badge, fill=(255, 255, 255, 255), anchor="mm")

    draw.text((cx, h - pad - 38), "zerodot1.github.io/LLMWikiNG", font=f_url, fill=(255, 176, 64, 240), anchor="mm")
    img.convert("RGB").save(SITE_DIR / filename, format="PNG", optimize=True)


def _render_icon(filename: str, size: int, seed: int) -> None:
    img = _draw_neural_bg(size, size, seed, count=12)
    draw = ImageDraw.Draw(img)
    _draw_neuron(draw, random.Random(seed + 1), size / 2, size / 2, (70, 225, 205), size / 210.0, 1.0)
    img.convert("RGB").save(SITE_DIR / filename, format="PNG", optimize=True)


if __name__ == "__main__":
    _render_card("og-en-wide.png", 1200, 630, seed=42)
    _render_card("og-en-square.png", 1200, 1200, seed=84)
    _render_icon("icon-512.png", 512, seed=108)
    _render_icon("apple-touch-icon.png", 180, seed=108)
