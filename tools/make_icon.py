#!/usr/bin/env python3
"""Generate app icons from scratch using Pillow.

Produces:
  assets/icon.png      — 1024×1024 source
  assets/icon.ico      — Windows multi-size .ico
  assets/icon.icns     — macOS .icns (requires iconutil on macOS)

Run from the repo root:
  python3 tools/make_icon.py
"""
from __future__ import annotations

import math
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("pip install Pillow", file=sys.stderr)
    sys.exit(1)

ASSETS = Path(__file__).parent.parent / "assets"
ASSETS.mkdir(exist_ok=True)

SIZE = 1024
BG_COLOR = (22, 22, 46, 255)       # deep navy
ACCENT = (100, 176, 255, 255)       # sky blue
STRING_COLOR = (60, 60, 100, 180)   # dark blue-grey, semi-transparent


def draw_icon(size: int = SIZE) -> Image.Image:
    """Guitar tab staff: 6 horizontal strings with a fret dot — instantly
    recognisable to guitarists and reads cleanly at every icon size."""
    img = Image.new("RGBA", (size, size), BG_COLOR)
    d = ImageDraw.Draw(img)
    s = size

    # ── Rounded-rect background ──────────────────────────────────────────────
    pad = s * 0.08
    d.rounded_rectangle(
        [pad, pad, s - pad, s - pad],
        radius=s * 0.22,
        fill=(30, 30, 58, 255),   # slightly lighter than body bg
    )

    # ── Tab staff: 6 horizontal strings ─────────────────────────────────────
    n = 6
    staff_left  = s * 0.18
    staff_right = s * 0.82
    staff_top   = s * 0.28
    staff_bot   = s * 0.72
    row_gap     = (staff_bot - staff_top) / (n - 1)

    STRING_ALPHA = (100, 160, 255, 200)  # blue, slightly muted

    for i in range(n):
        y = staff_top + i * row_gap
        # Thicker low E, thinner high e — mirrors real string gauges
        thickness = max(1, int(s * 0.006 * (1 + (n - 1 - i) * 0.25)))
        d.line([(staff_left, y), (staff_right, y)], fill=STRING_ALPHA, width=thickness)

    # ── Fret dot: a bright circle on the 3rd string (G), near centre ────────
    dot_string = 2          # 0 = high e … 5 = low E  →  2 = G string
    dot_x      = s * 0.52
    dot_y      = staff_top + dot_string * row_gap
    dot_r      = s * 0.075

    # Halo so the dot lifts off the string visually
    d.ellipse(
        [dot_x - dot_r * 1.35, dot_y - dot_r * 1.35,
         dot_x + dot_r * 1.35, dot_y + dot_r * 1.35],
        fill=(18, 18, 42, 255),
    )
    d.ellipse(
        [dot_x - dot_r, dot_y - dot_r, dot_x + dot_r, dot_y + dot_r],
        fill=ACCENT,
    )

    # ── Thin fret lines (3 frets, dotted vertical bars) ─────────────────────
    fret_xs = [s * 0.35, s * 0.52, s * 0.69]
    FRET_COLOR = (60, 70, 110, 160)
    for fx in fret_xs:
        d.line(
            [(fx, staff_top - row_gap * 0.3), (fx, staff_bot + row_gap * 0.3)],
            fill=FRET_COLOR,
            width=max(1, int(s * 0.008)),
        )

    # Re-draw the dot on top of fret lines
    d.ellipse(
        [dot_x - dot_r, dot_y - dot_r, dot_x + dot_r, dot_y + dot_r],
        fill=ACCENT,
    )

    # ── Nut bar (left edge of fretboard) ────────────────────────────────────
    nut_x = staff_left
    d.rectangle(
        [nut_x - s * 0.018, staff_top - row_gap * 0.3,
         nut_x + s * 0.008, staff_bot + row_gap * 0.3],
        fill=ACCENT,
    )

    return img


def make_ico(src: Image.Image, dest: Path) -> None:
    sizes = [16, 32, 48, 64, 128, 256]
    imgs = [src.resize((s, s), Image.LANCZOS) for s in sizes]
    imgs[0].save(dest, format="ICO", sizes=[(s, s) for s in sizes], append_images=imgs[1:])


def make_icns(src: Image.Image, dest: Path) -> None:
    """Build .icns via macOS iconutil (macOS-only)."""
    iconset = Path(tempfile.mkdtemp()) / "TabAlong.iconset"
    iconset.mkdir()
    specs = {
        "icon_16x16.png": 16,
        "icon_16x16@2x.png": 32,
        "icon_32x32.png": 32,
        "icon_32x32@2x.png": 64,
        "icon_128x128.png": 128,
        "icon_128x128@2x.png": 256,
        "icon_256x256.png": 256,
        "icon_256x256@2x.png": 512,
        "icon_512x512.png": 512,
        "icon_512x512@2x.png": 1024,
    }
    for name, size in specs.items():
        src.resize((size, size), Image.LANCZOS).save(iconset / name)
    try:
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(dest)], check=True)
        print(f"  {dest}")
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("  iconutil not available (macOS only) — skipping .icns", file=sys.stderr)


def main() -> None:
    print("Generating icon…")
    src = draw_icon()

    png_path = ASSETS / "icon.png"
    src.save(png_path)
    print(f"  {png_path}")

    ico_path = ASSETS / "icon.ico"
    make_ico(src, ico_path)
    print(f"  {ico_path}")

    icns_path = ASSETS / "icon.icns"
    make_icns(src, icns_path)

    print("Done.")


if __name__ == "__main__":
    main()
