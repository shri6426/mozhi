"""Generate mozhi/ui/mozhi.ico from MOZHI's BrandMark design.

Optional developer utility (requires Pillow). The generated .ico is committed,
so normal installs and Windows builds do not need Pillow.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ACCENT = (255, 92, 53, 255)  # ember accent used by the default theme
WHITE = (255, 255, 255, 255)
ICON_SIZES = (256, 128, 64, 48, 32, 16)


def render_master(size: int = 1024) -> Image.Image:
    """Draw a matte rounded square with three white soundwave bars (an M)."""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    pad = round(size * 0.04)
    radius = round(size * 0.23)
    draw.rounded_rectangle(
        (pad, pad, size - pad, size - pad), radius=radius, fill=ACCENT
    )

    bar_w = size * 0.118
    gap = size * 0.098
    total = 3 * bar_w + 2 * gap
    start_x = (size - total) / 2.0
    for index, fraction in enumerate((0.48, 0.30, 0.48)):
        bar_h = (size - 2 * pad) * fraction
        x0 = start_x + index * (bar_w + gap)
        y0 = (size - bar_h) / 2.0
        draw.rounded_rectangle(
            (x0, y0, x0 + bar_w, y0 + bar_h),
            radius=bar_w / 2.0,
            fill=WHITE,
        )
    return image


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    output = root / "mozhi" / "ui" / "mozhi.ico"
    master = render_master(1024)
    master.resize((256, 256), Image.Resampling.LANCZOS).save(
        output, format="ICO", sizes=[(s, s) for s in ICON_SIZES]
    )
    print(f"Wrote {output} ({', '.join(f'{s}x{s}' for s in ICON_SIZES)})")


if __name__ == "__main__":
    main()
