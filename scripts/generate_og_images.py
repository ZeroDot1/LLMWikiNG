"""Generate version-free OpenGraph social preview images for LLMWikiNG."""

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


def _draw_neural_bg(w: int, h: int, seed: int) -> Image.Image:
    rng = random.Random(seed)
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    nodes = [(rng.randint(40, w - 40), rng.randint(40, h - 40), rng.choice(FLUOR), rng.randint(6, 16)) for _ in range(42)]

    for i, (x1, y1, c1, _) in enumerate(nodes):
        for x2, y2, _, _ in nodes[i + 1 :]:
            if math.hypot(x1 - x2, y1 - y2) < 230:
                gdraw.line((x1, y1, x2, y2), fill=(*c1, 55), width=2)

    for x, y, c, r in nodes:
        gdraw.ellipse((x - r * 2, y - r * 2, x + r * 2, y + r * 2), fill=(*c, 60))
        gdraw.ellipse((x - r, y - r, x + r, y + r), fill=(*c, 210))

    glow = glow.filter(ImageFilter.GaussianBlur(radius=2.2))
    base = Image.new("RGBA", (w, h), (*BG, 255))
    return Image.alpha_composite(base, glow)


def _render_card(filename: str, w: int, h: int, seed: int) -> None:
    img = _draw_neural_bg(w, h, seed)
    draw = ImageDraw.Draw(img)

    # Subtle dark glass panel for crisp text contrast
    pad = 64
    draw.rounded_rectangle((pad, pad, w - pad, h - pad), radius=24, fill=(6, 10, 20, 205), outline=(70, 225, 205, 110), width=2)

    f_title = _load_font(68 if w == h else 64)
    f_sub = _load_font(30 if w == h else 28)
    f_badge = _load_font(20, mono=True)
    f_url = _load_font(22, mono=True)

    cx = w // 2
    y = h // 2 - (130 if w == h else 95)
    draw.text((cx, y), "LLMWikiNG", font=f_title, fill=(255, 255, 255, 255), anchor="mm")
    draw.text((cx, y + 66), "Your Knowledge. Your AI. Fully Self-Hosted.", font=f_sub, fill=(70, 225, 205, 255), anchor="mm")

    bx = cx - 280
    by = y + 135
    for idx, label in enumerate(BADGES):
        col = FLUOR[idx % len(FLUOR)]
        x0 = bx + (idx % 2) * 290 if w == h else (cx - 460 + idx * 235)
        y0 = by + (idx // 2) * 56 if w == h else by
        bw = 260 if w == h else 215
        draw.rounded_rectangle((x0, y0, x0 + bw, y0 + 42), radius=10, fill=(12, 18, 32, 230), outline=(*col, 200), width=2)
        draw.text((x0 + bw // 2, y0 + 21), label, font=f_badge, fill=(255, 255, 255, 255), anchor="mm")

    draw.text((cx, h - pad - 38), "zerodot1.github.io/LLMWikiNG", font=f_url, fill=(255, 176, 64, 240), anchor="mm")
    img.convert("RGB").save(SITE_DIR / filename, format="PNG", optimize=True)


if __name__ == "__main__":
    _render_card("og-en-wide.png", 1200, 630, seed=42)
    _render_card("og-en-square.png", 1200, 1200, seed=84)
