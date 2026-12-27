"""Generate MOZHI's GitHub presentation graphics.

Outputs:
  docs/assets/brand-banner.png   (README hero, 1600x560)
  docs/assets/social-preview.png (GitHub social preview, 1280x640)
  docs/assets/mozhi-mark.svg     (vector brand mark)

Optional developer utility (requires Pillow). The generated PNG/SVG files are
committed, so users and Windows builds do not need Pillow.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

try:
    from make_icon import render_master
except ImportError:  # pragma: no cover - run from repo root
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from make_icon import render_master

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "assets"
FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"

ACCENT = (255, 92, 53)
ACCENT_SOFT = (255, 137, 102)
INK = (244, 243, 239)
INK_SOFT = (202, 201, 196)
MUTED = (133, 133, 142)
SURFACE = (23, 23, 26)
BORDER = (58, 58, 68)
BG_TOP = (10, 10, 12)
BG_BOTTOM = (22, 22, 26)


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / name), size)


def _tracked_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    tracking: int = 0,
) -> None:
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += int(draw.textlength(ch, font=font)) + tracking


def _tracked_width(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, tracking: int = 0
) -> int:
    if not text:
        return 0
    return int(sum(draw.textlength(ch, font=font) for ch in text) + tracking * (len(text) - 1))


def _tracked_center_text(
    draw: ImageDraw.ImageDraw,
    center_x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    tracking: int = 0,
) -> None:
    width = _tracked_width(draw, text, font, tracking)
    _tracked_text(draw, (center_x - width // 2, y), text, font, fill, tracking)


def _background(width: int, height: int, glow_xy: tuple[float, float], glow_radius: float) -> Image.Image:
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    t = (xx / max(width - 1, 1)) * 0.42 + (yy / max(height - 1, 1)) * 0.58
    top = np.array(BG_TOP, dtype=np.float32)
    bottom = np.array(BG_BOTTOM, dtype=np.float32)
    base = top[None, None, :] * (1.0 - t[..., None]) + bottom[None, None, :] * t[..., None]

    # Soft ember glow behind the brand mark / title area.
    gx, gy = glow_xy
    dist2 = (xx - gx) ** 2 + (yy - gy) ** 2
    glow = np.exp(-dist2 / (2.0 * glow_radius**2)) * 0.24
    accent = np.array(ACCENT, dtype=np.float32)
    base = base * (1.0 - glow[..., None]) + accent[None, None, :] * glow[..., None]

    # Very subtle matte noise so large flat areas do not band.
    rng = np.random.default_rng(20261227)
    grain = rng.normal(0.0, 1.15, size=(height, width, 1)).astype(np.float32)
    base = np.clip(base + grain, 0, 255).astype(np.uint8)
    return Image.fromarray(base, mode="RGB").convert("RGBA")


def _draw_dot_grid(image: Image.Image, step: int = 44, alpha: int = 18) -> None:
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = image.size
    for y in range(step, h, step):
        for x in range(step, w, step):
            draw.ellipse((x, y, x + 2, y + 2), fill=(255, 255, 255, alpha))
    image.alpha_composite(overlay)


def _draw_waveform(image: Image.Image, right: int, center_y: int, scale: float = 1.0) -> None:
    """Draw a subtle ember/white equalizer motif near the right edge."""
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    heights = [0.20, 0.34, 0.52, 0.78, 0.98, 0.66, 0.84, 0.48, 0.72, 0.94, 0.58, 0.38, 0.26]
    bar_w = int(9 * scale)
    gap = int(15 * scale)
    total = len(heights) * bar_w + (len(heights) - 1) * gap
    start_x = right - total
    max_h = int(250 * scale)
    for i, frac in enumerate(heights):
        bar_h = max(int(10 * scale), int(max_h * frac))
        x0 = start_x + i * (bar_w + gap)
        y0 = center_y - bar_h // 2
        color = ACCENT if i in (4, 5, 9, 10) else (244, 243, 239)
        alpha = 150 if i in (4, 5, 9, 10) else 46
        draw.rounded_rectangle(
            (x0, y0, x0 + bar_w, y0 + bar_h),
            radius=bar_w // 2,
            fill=(*color, alpha),
        )
    overlay = overlay.filter(ImageFilter.GaussianBlur(0.4 * scale))
    image.alpha_composite(overlay)


def _paste_mark(image: Image.Image, x: int, y: int, size: int, glow: bool = True) -> None:
    mark = render_master(1024).resize((size, size), Image.Resampling.LANCZOS)
    if glow:
        halo = Image.new("RGBA", image.size, (0, 0, 0, 0))
        halo_draw = ImageDraw.Draw(halo)
        pad = int(size * 0.04)
        halo_draw.rounded_rectangle(
            (x - pad, y - pad, x + size + pad, y + size + pad),
            radius=int(size * 0.25),
            fill=(*ACCENT, 120),
        )
        halo = halo.filter(ImageFilter.GaussianBlur(size * 0.14))
        image.alpha_composite(halo)
    image.alpha_composite(mark, (x, y))


def _chips(draw: ImageDraw.ImageDraw, x: int, y: int, labels: list[str], scale: float = 1.0) -> None:
    font = _font("segoeuib.ttf", int(17 * scale))
    pad_x = int(16 * scale)
    gap = int(12 * scale)
    height = int(38 * scale)
    cur_x = x
    for label in labels:
        text_w = _tracked_width(draw, label, font, max(1, int(1.2 * scale)))
        width = text_w + pad_x * 2 + int(14 * scale)
        draw.rounded_rectangle(
            (cur_x, y, cur_x + width, y + height),
            radius=height // 2,
            fill=(*SURFACE, 235),
            outline=(*BORDER, 255),
            width=max(1, int(scale)),
        )
        dot_r = max(2, int(3 * scale))
        cx = cur_x + pad_x + dot_r
        cy = y + height // 2
        draw.ellipse((cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r), fill=(*ACCENT, 255))
        _tracked_text(
            draw,
            (cur_x + pad_x + int(14 * scale), y + int(10 * scale)),
            label,
            font,
            INK_SOFT,
            max(1, int(1.2 * scale)),
        )
        cur_x += width + gap


def make_banner(out: Path) -> None:
    w, h = 1600, 560
    image = _background(w, h, glow_xy=(w * 0.24, h * 0.46), glow_radius=w * 0.23)
    _draw_dot_grid(image, step=46, alpha=15)
    _draw_waveform(image, right=w - 92, center_y=h // 2 + 6, scale=1.0)

    _paste_mark(image, x=112, y=h // 2 - 82, size=164)

    draw = ImageDraw.Draw(image)
    left = 344
    eyebrow_font = _font("consolab.ttf", 21)
    _tracked_text(draw, (left, 112), "LOCAL VOICE  ·  WINDOWS 10 / 11", eyebrow_font, ACCENT_SOFT, 3)

    title_font = _font("segoeuib.ttf", 138)
    _tracked_text(draw, (left - 6, 136), "MOZHI", title_font, INK, 7)

    tagline_font = _font("seguisb.ttf", 35)
    draw.text((left, 306), "Private voice dictation for Windows.", font=tagline_font, fill=INK_SOFT)

    sub_font = _font("segoeui.ttf", 23)
    draw.text(
        (left, 358),
        "Hold. Speak. Release. Clean text appears — fully on your PC.",
        font=sub_font,
        fill=MUTED,
    )

    _chips(draw, left, 426, ["OFFLINE-FIRST", "LOCAL WHISPER", "NO ACCOUNT", "MIT LICENSE"])

    # Hairline frame for a crisp card-like edge on both GitHub themes.
    draw.rounded_rectangle((0, 0, w - 1, h - 1), radius=0, outline=(48, 48, 58, 255), width=2)

    out.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(out, "PNG", optimize=True)
    print(f"Wrote {out.relative_to(ROOT)} ({w}x{h})")


def make_social_preview(out: Path) -> None:
    w, h = 1280, 640
    image = _background(w, h, glow_xy=(w * 0.5, h * 0.34), glow_radius=w * 0.28)
    _draw_dot_grid(image, step=44, alpha=14)
    _draw_waveform(image, right=w - 46, center_y=h // 2, scale=0.74)

    _paste_mark(image, x=w // 2 - 79, y=78, size=158)

    draw = ImageDraw.Draw(image)
    title_font = _font("segoeuib.ttf", 128)
    _tracked_center_text(draw, w // 2, 248, "MOZHI", title_font, INK, 8)

    tagline_font = _font("seguisb.ttf", 34)
    _tracked_center_text(
        draw,
        w // 2,
        400,
        "Private voice dictation for Windows.",
        tagline_font,
        INK_SOFT,
        0,
    )

    labels = ["OFFLINE-FIRST", "LOCAL WHISPER", "NO ACCOUNT", "MIT LICENSE"]
    chip_font = _font("segoeuib.ttf", 17)
    chip_widths = [
        _tracked_width(draw, label, chip_font, 1) + 32 + 14 for label in labels
    ]
    gap = 12
    total = sum(chip_widths) + gap * (len(labels) - 1)
    _chips(draw, (w - total) // 2, 474, labels)

    draw.rounded_rectangle((0, 0, w - 1, h - 1), radius=0, outline=(48, 48, 58, 255), width=2)

    out.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(out, "PNG", optimize=True)
    print(f"Wrote {out.relative_to(ROOT)} ({w}x{h})")


def make_mark_svg(out: Path) -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="MOZHI mark">
  <rect x="16" y="16" width="480" height="480" rx="118" fill="#ff5c35"/>
  <rect x="142" y="138" width="53" height="236" rx="26.5" fill="#ffffff"/>
  <rect x="229.5" y="210" width="53" height="144" rx="26.5" fill="#ffffff"/>
  <rect x="317" y="138" width="53" height="236" rx="26.5" fill="#ffffff"/>
</svg>
"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8", newline="\n")
    print(f"Wrote {out.relative_to(ROOT)}")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    make_banner(OUT_DIR / "brand-banner.png")
    make_social_preview(OUT_DIR / "social-preview.png")
    make_mark_svg(OUT_DIR / "mozhi-mark.svg")


if __name__ == "__main__":
    main()
