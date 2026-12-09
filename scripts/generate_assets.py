"""Generate AltChordify shades-of-green logo, Windows icon, SVG, and installer artwork."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

ROOT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT_DIR / "assets"


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _create_gradient(size: tuple[int, int], top_left: tuple[int, int, int], bottom_right: tuple[int, int, int]) -> Image.Image:
    w, h = size
    img = Image.new("RGBA", (w, h))
    px = img.load()
    denom = max(1, (w - 1) + (h - 1))
    for y in range(h):
        for x in range(w):
            t = (x + y) / denom
            r, g, b = _lerp_color(top_left, bottom_right, t)
            px[x, y] = (r, g, b, 255)
    return img


def _draw_rounded_mask(size: int, radius: int, margin: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=radius,
        fill=255,
    )
    return mask


def generate_logo_images() -> Image.Image:
    """Create a crisp 1024x1024 supersampled shades-of-green AltChordify logo."""
    S = 1024
    margin = 48
    radius = 220

    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # Rich dark forest to emerald background gradient
    bg_grad = _create_gradient((S, S), (6, 44, 34), (16, 135, 92))
    # Add subtle radial emerald glow at top-center
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.ellipse([180, 90, 844, 720], fill=(52, 211, 153, 55))
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    bg_grad = Image.alpha_composite(bg_grad, glow)

    mask = _draw_rounded_mask(S, radius, margin)
    bg_clipped = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bg_clipped.paste(bg_grad, (0, 0), mask)
    canvas = Image.alpha_composite(canvas, bg_clipped)

    # Subtle luminous emerald border
    border_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    b_draw = ImageDraw.Draw(border_layer)
    b_draw.rounded_rectangle(
        [margin + 4, margin + 4, S - margin - 4, S - margin - 4],
        radius=radius - 4,
        outline=(110, 231, 183, 130),
        width=10,
    )
    canvas = Image.alpha_composite(canvas, border_layer)

    # Stylized guitar-pick silhouette in deep forest with mint edge
    pick_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    pick_draw = ImageDraw.Draw(pick_layer)
    pick_pts = []
    cx, cy = S // 2, S // 2 + 24
    for i in range(180):
        ang = 2 * math.pi * i / 180.0
        # Rounded guitar pick parametric curve
        rx = 290 * math.sin(ang)
        ry = -260 * math.cos(ang) + 55 * math.cos(2 * ang)
        if math.cos(ang) < 0:
            # Taper softly toward the bottom tip
            taper = 1.0 - 0.16 * (-math.cos(ang)) ** 1.4
            rx *= taper
            ry *= 1.08
        pick_pts.append((cx + rx, cy + ry))
    pick_draw.polygon(pick_pts, fill=(8, 36, 28, 195), outline=(52, 211, 153, 190))

    # Glow behind pick
    pick_glow = pick_layer.filter(ImageFilter.GaussianBlur(24))
    canvas = Image.alpha_composite(canvas, pick_glow)
    canvas = Image.alpha_composite(canvas, pick_layer)

    # Glowing soundwave / chord equalizer bars inside the pick
    wave_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    w_draw = ImageDraw.Draw(wave_layer)
    bar_heights = [110, 210, 320, 410, 300, 230, 120]
    bar_colors = [
        (52, 211, 153, 240),
        (110, 231, 183, 250),
        (167, 243, 208, 255),
        (236, 253, 245, 255),
        (167, 243, 208, 255),
        (110, 231, 183, 250),
        (52, 211, 153, 240),
    ]
    bar_w = 34
    gap = 26
    total_w = len(bar_heights) * bar_w + (len(bar_heights) - 1) * gap
    start_x = (S - total_w) // 2
    wave_cy = cy - 10
    for idx, (bh, col) in enumerate(zip(bar_heights, bar_colors)):
        bx0 = start_x + idx * (bar_w + gap)
        by0 = wave_cy - bh // 2
        bx1 = bx0 + bar_w
        by1 = wave_cy + bh // 2
        w_draw.rounded_rectangle([bx0, by0, bx1, by1], radius=bar_w // 2, fill=col)

    # Crisp musical eighth-note / chord badge at upper right of pick
    note_x = cx + 125
    note_y = cy - 185
    w_draw.ellipse([note_x - 36, note_y + 72, note_x + 26, note_y + 120], fill=(236, 253, 245, 255))
    w_draw.rounded_rectangle([note_x + 8, note_y - 42, note_x + 28, note_y + 100], radius=9, fill=(236, 253, 245, 255))
    w_draw.polygon(
        [
            (note_x + 14, note_y - 42),
            (note_x + 86, note_y - 12),
            (note_x + 86, note_y + 20),
            (note_x + 14, note_y - 10),
        ],
        fill=(110, 231, 183, 255),
    )

    wave_glow = wave_layer.filter(ImageFilter.GaussianBlur(14))
    canvas = Image.alpha_composite(canvas, wave_glow)
    canvas = Image.alpha_composite(canvas, wave_layer)

    return canvas


def generate_svg() -> str:
    return """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#062C22"/>
      <stop offset="55%" stop-color="#0D4A36"/>
      <stop offset="100%" stop-color="#10875C"/>
    </linearGradient>
    <linearGradient id="mint" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#ECFDF5"/>
      <stop offset="100%" stop-color="#6EE7B7"/>
    </linearGradient>
  </defs>
  <rect x="24" y="24" width="464" height="464" rx="110" fill="url(#bg)" stroke="#6EE7B7" stroke-opacity="0.55" stroke-width="5"/>
  <path d="M256 106 C365 106 410 198 378 292 C352 368 298 424 256 424 C214 424 160 368 134 292 C102 198 147 106 256 106 Z"
        fill="#08241C" fill-opacity="0.82" stroke="#34D399" stroke-opacity="0.75" stroke-width="4"/>
  <rect x="148" y="232" width="16" height="56" rx="8" fill="#34D399"/>
  <rect x="178" y="206" width="16" height="108" rx="8" fill="#6EE7B7"/>
  <rect x="208" y="178" width="16" height="164" rx="8" fill="#A7F3D0"/>
  <rect x="238" y="156" width="16" height="208" rx="8" fill="url(#mint)"/>
  <rect x="268" y="182" width="16" height="156" rx="8" fill="#A7F3D0"/>
  <rect x="298" y="202" width="16" height="116" rx="8" fill="#6EE7B7"/>
  <rect x="328" y="230" width="16" height="60" rx="8" fill="#34D399"/>
  <ellipse cx="318" cy="214" rx="16" ry="12" fill="#ECFDF5"/>
  <rect x="326" y="156" width="10" height="58" rx="5" fill="#ECFDF5"/>
  <path d="M331 156 L364 170 L364 185 L331 171 Z" fill="#6EE7B7"/>
</svg>
"""


def generate_installer_bitmaps(logo_rgba: Image.Image) -> None:
    """Create Inno Setup WizardImageFile (164x314) and WizardSmallImageFile (55x58)."""
    # Large sidebar banner (164x314)
    w, h = 164, 314
    wizard = _create_gradient((w, h), (6, 36, 27), (14, 92, 65))
    draw = ImageDraw.Draw(wizard)
    # Decorative subtle wave stripes
    for offset in range(-40, 320, 26):
        draw.line([(0, offset), (w, offset + 48)], fill=(52, 211, 153, 28), width=3)
    logo_small = logo_rgba.resize((112, 112), Image.Resampling.LANCZOS)
    wizard.paste(logo_small, ((w - 112) // 2, 54), logo_small)
    wizard.convert("RGB").save(ASSETS_DIR / "installer_wizard.bmp", format="BMP")

    # Small header icon (55x58)
    small = Image.new("RGBA", (55, 58), (8, 28, 21, 255))
    icon_fit = logo_rgba.resize((46, 46), Image.Resampling.LANCZOS)
    small.paste(icon_fit, (4, 6), icon_fit)
    small.convert("RGB").save(ASSETS_DIR / "installer_small.bmp", format="BMP")


def main() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    hi_res = generate_logo_images()

    png_512 = hi_res.resize((512, 512), Image.Resampling.LANCZOS)
    png_512.save(ASSETS_DIR / "logo.png", format="PNG")

    hi_res.save(
        ASSETS_DIR / "icon.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    (ASSETS_DIR / "logo.svg").write_text(generate_svg(), encoding="utf-8")
    generate_installer_bitmaps(hi_res)
    print(f"Generated assets in {ASSETS_DIR}")


if __name__ == "__main__":
    main()
