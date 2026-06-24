#!/usr/bin/env python3
"""Generate a Gumroad cover image (1600×900).

Run from repo root:
  python3 tools/make_cover.py
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ASSETS = Path(__file__).parent.parent / "assets"
W, H = 1600, 900

# Palette
BG_TOP    = (12, 12, 30)
BG_BOT    = (22, 18, 46)
ACCENT    = (100, 176, 255)
ACCENT2   = (140, 100, 255)
TEXT_HI   = (240, 240, 255)
TEXT_MID  = (160, 165, 200)
STRING_C  = (70, 110, 200, 180)
FRET_C    = (50, 60, 100, 120)


def gradient_bg(img: Image.Image) -> None:
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        r = int(BG_TOP[0] * (1 - t) + BG_BOT[0] * t)
        g = int(BG_TOP[1] * (1 - t) + BG_BOT[1] * t)
        b = int(BG_TOP[2] * (1 - t) + BG_BOT[2] * t)
        d.line([(0, y), (W, y)], fill=(r, g, b))


def draw_fretboard(img: Image.Image, x0: int, y0: int, w: int, h: int, alpha: int = 255) -> None:
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)

    n_strings = 6
    n_frets   = 5
    row_gap = h / (n_strings - 1)
    col_gap = w / n_frets

    # Fret lines
    for i in range(n_frets + 1):
        x = x0 + i * col_gap
        fc = (*FRET_C[:3], int(FRET_C[3] * alpha / 255))
        d.line([(x, y0 - row_gap * 0.4), (x, y0 + h + row_gap * 0.4)],
               fill=fc, width=3)

    # Strings
    for i in range(n_strings):
        y = y0 + i * row_gap
        thickness = max(1, int(4 * (1 + (n_strings - 1 - i) * 0.3)))
        sc = (*STRING_C[:3], int(STRING_C[3] * alpha / 255))
        d.line([(x0 - 10, y), (x0 + w + 10, y)], fill=sc, width=thickness)

    # Nut
    nc = (*ACCENT, int(alpha * 0.9))
    d.rectangle([x0 - 14, y0 - row_gap * 0.4 - 2,
                 x0 - 4,  y0 + h + row_gap * 0.4 + 2], fill=nc)

    # Fingering dots (a simple chord shape: G major-ish)
    dots = [(1, 4), (2, 0), (3, 1)]  # (fret_gap, string_idx)
    for fret_i, string_i in dots:
        cx = x0 + (fret_i - 0.5) * col_gap
        cy = y0 + string_i * row_gap
        r = row_gap * 0.28
        # halo
        d.ellipse([cx - r * 1.5, cy - r * 1.5, cx + r * 1.5, cy + r * 1.5],
                  fill=(12, 12, 30, int(alpha * 0.8)))
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  fill=(*ACCENT, alpha))

    img.alpha_composite(overlay)


def glow_circle(img: Image.Image, cx: int, cy: int, r: int, color: tuple) -> None:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i in range(6, 0, -1):
        ri = r + i * 18
        a  = int(18 * (6 - i + 1))
        d.ellipse([cx - ri, cy - ri, cx + ri, cy + ri], fill=(*color[:3], a))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*color[:3], 60))
    blurred = layer.filter(ImageFilter.GaussianBlur(radius=22))
    img.alpha_composite(blurred)


def pill(d: ImageDraw.Draw, xy: tuple, text: str, fill: tuple, text_color: tuple,
         font=None, pad: int = 14) -> None:
    try:
        bbox = font.getbbox(text) if font else (0, 0, len(text) * 8, 14)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    except Exception:
        tw, th = len(text) * 8, 14
    x, y = xy
    d.rounded_rectangle([x, y, x + tw + pad * 2, y + th + pad], radius=100,
                         fill=fill)
    d.text((x + pad, y + pad // 2), text, fill=text_color, font=font)


def main() -> None:
    img = Image.new("RGBA", (W, H), BG_TOP)
    gradient_bg(img)

    # ── Background glow blobs ────────────────────────────────────────────
    glow_circle(img, 340, 450, 180, ACCENT2)
    glow_circle(img, 260, 380, 120, ACCENT)

    # ── Large fretboard diagram (left panel) ─────────────────────────────
    fb_x, fb_y = 90, 200
    fb_w, fb_h = 550, 480
    draw_fretboard(img, fb_x, fb_y, fb_w, fb_h)

    # ── Vertical divider ─────────────────────────────────────────────────
    div = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd  = ImageDraw.Draw(div)
    for y in range(H):
        a = int(80 * math.sin(math.pi * y / H))
        dd.point([(740, y)], fill=(*ACCENT[:3], a))
    img.alpha_composite(div)

    # ── Right panel: text ─────────────────────────────────────────────────
    d = ImageDraw.Draw(img)

    # Try to use a system font; fall back to default
    def try_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
        attempts = [
            "/System/Library/Fonts/SFPro-Bold.ttf" if bold else "/System/Library/Fonts/SFPro-Regular.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/System/Library/Fonts/Arial.ttf",
        ]
        for path in attempts:
            try:
                return ImageFont.truetype(path, size)
            except (IOError, OSError):
                continue
        return ImageFont.load_default()

    font_big   = try_font(92, bold=True)
    font_med   = try_font(36)
    font_small = try_font(26)
    font_tag   = try_font(22, bold=True)

    tx = 800   # right panel left edge

    # App name
    d.text((tx, 160), "TabAlong", fill=TEXT_HI, font=font_big)

    # Tagline
    d.text((tx, 285), "The right tab. Hands-free.", fill=ACCENT, font=font_med)

    # Subtitle
    d.text((tx, 345),
           "Watches whatever's playing and opens the\n"
           "best matching Ultimate Guitar tab for you,\n"
           "automatically — as you skip through songs.",
           fill=TEXT_MID, font=font_small, spacing=10)

    # Feature pills
    py = 520
    features = ["Auto tab selection", "Messy title cleanup",
                "Follow mode", "Mac + Windows"]
    px = tx
    for feat in features:
        try:
            bbox = font_tag.getbbox(feat)
            tw = bbox[2] - bbox[0]
        except Exception:
            tw = len(feat) * 9
        pill_w = tw + 28
        pill_h = 38
        d.rounded_rectangle([px, py, px + pill_w, py + pill_h],
                             radius=100, fill=(30, 35, 70, 255))
        d.text((px + 14, py + 8), feat, fill=ACCENT, font=font_tag)
        px += pill_w + 12
        if px > W - 160:
            px = tx
            py += 52

    # Free / Pro callout
    d.text((tx, 680), "Free -", fill=TEXT_MID, font=font_small)
    d.text((tx + 84, 680), "UG search page for every song",
           fill=TEXT_MID, font=font_small)
    d.text((tx, 718), "Pro  -", fill=ACCENT, font=font_small)
    d.text((tx + 84, 718), "Best tab, auto-navigated, $9 one-time",
           fill=TEXT_HI, font=font_small)

    # Disclaimer
    d.text((tx, 810),
           "Not affiliated with or endorsed by Ultimate Guitar or Spotify.",
           fill=(80, 85, 110, 255), font=try_font(18))

    # ── Small icon in bottom-left ─────────────────────────────────────────
    try:
        icon = Image.open(ASSETS / "icon.png").convert("RGBA")
        icon = icon.resize((72, 72), Image.LANCZOS)
        img.alpha_composite(icon, dest=(54, 800))
    except Exception:
        pass

    # ── Save ─────────────────────────────────────────────────────────────
    out = ASSETS / "cover.png"
    img.convert("RGB").save(out, quality=95)
    print(f"Saved {out}  ({W}×{H})")


if __name__ == "__main__":
    main()
