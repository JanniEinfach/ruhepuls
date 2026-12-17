"""Draws web/icon.ico from the same shape as web/icon.svg. Needs Pillow; only run after a redesign.

python tools/make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

TARGET = Path(__file__).resolve().parent.parent / "ruhepuls" / "web" / "icon.ico"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
GROUND, ACCENT = "#14171c", "#35c3ff"
PULSE = ((3, 18), (9, 18), (12.2, 8.5), (17.2, 24.5), (20.8, 13.5), (22.8, 18), (29, 18))  # on a grid of 32
SCALE = 8  # drawn larger and scaled down, for smooth edges


def picture(size: int) -> Image.Image:
    unit = size * SCALE / 32
    wide = max(2.6, 46 / size) * unit  # small icons need a stronger line
    image = Image.new("RGBA", (size * SCALE, size * SCALE))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, image.width - 1, image.height - 1), radius=7 * unit, fill=GROUND)
    points = [(x * unit, y * unit) for x, y in PULSE]
    draw.line(points, fill=ACCENT, width=round(wide), joint="curve")
    for x, y in (points[0], points[-1]):
        draw.ellipse((x - wide / 2, y - wide / 2, x + wide / 2, y + wide / 2), fill=ACCENT)
    return image.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    pictures = [picture(size) for size in SIZES]
    pictures[-1].save(TARGET, sizes=[(size, size) for size in SIZES], append_images=pictures[:-1])
