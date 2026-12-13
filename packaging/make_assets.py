"""Builds every Spectra logo / icon / splash asset into spectra/assets/.

Needs: pip install cairocffi pillow fonttools
Fonts: Space Grotesk + Inter (OFL) from fonts/.
"""
import io
import math
import os
import sys

import cairocffi as cairo
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "spectra", "assets")
FONTS = os.path.join(ROOT, "packaging", "fonts")
os.makedirs(OUT, exist_ok=True)

# Palette (TEMPO's blue system, shifted to Spectra purple)
TILE_TOP = (0.553, 0.424, 1.0)      # #8D6CFF
TILE_BOT = (0.329, 0.184, 0.894)    # #542FE4
TILE_EDGE = (0.682, 0.592, 1.0)     # #AE97FF
RAYS = [(1.0, 0.36, 0.49), (1.0, 0.84, 0.36), (0.36, 0.89, 1.0)]  # pink, gold, cyan


def rounded(ctx, x, y, w, h, r):
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    ctx.close_path()


def draw_glyph(ctx, s, rays=True, prism=True, bold=1.0):
    """Prism + light in + spectrum out, on a 48-unit grid scaled to s px."""
    k = s / 48.0
    ctx.save()
    ctx.scale(k, k)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    if rays:
        # white beam in
        ctx.set_source_rgb(1, 1, 1)
        ctx.set_line_width(3.0 * bold)
        ctx.move_to(5.5, 28.5)
        ctx.line_to(18.2, 23.2)
        ctx.stroke()
        # spectrum out
        ends = [(42.5, 16.5), (43.0, 24.0), (42.5, 31.5)]
        for (r, g, b), (ex, ey) in zip(RAYS, ends):
            ctx.set_source_rgb(r, g, b)
            ctx.set_line_width(3.0 * bold)
            ctx.move_to(29.0, 23.0 + (ey - 24.0) * 0.18)
            ctx.line_to(ex, ey)
            ctx.stroke()
    if prism:
        ctx.set_source_rgb(1, 1, 1)
        ctx.set_line_width(3.4 * bold)
        ctx.move_to(24.0, 10.5)
        ctx.line_to(35.0, 33.5)
        ctx.line_to(13.0, 33.5)
        ctx.close_path()
        ctx.stroke()
    ctx.restore()


def tile(ctx, x, y, s, edge=True):
    r = s * 0.268  # TEMPO: 30 / 112
    grad = cairo.LinearGradient(x, y, x + s, y + s)
    grad.add_color_stop_rgb(0, *TILE_TOP)
    grad.add_color_stop_rgb(1, *TILE_BOT)
    rounded(ctx, x, y, s, s, r)
    ctx.set_source(grad)
    ctx.fill_preserve()
    if edge:
        ctx.set_source_rgba(*TILE_EDGE, 0.9)
        ctx.set_line_width(max(1.0, s / 112))
        ctx.stroke()
    else:
        ctx.new_path()


def surface_to_pil(surf):
    buf = io.BytesIO()
    surf.write_to_png(buf)
    buf.seek(0)
    return Image.open(buf).convert("RGBA")


def render_icon(px, rays=True, prism=True, pad_frac=0.0, edge=True):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, px, px)
    ctx = cairo.Context(surf)
    pad = px * pad_frac
    s = px - 2 * pad
    tile(ctx, pad, pad, s, edge=edge)
    bold = 1.0 if px >= 48 else (1.25 if px >= 24 else 1.45)
    ctx.translate(pad, pad)
    draw_glyph(ctx, s, rays=rays, prism=prism, bold=bold)
    return surface_to_pil(surf)


def glyph_only(px, rays, prism):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, px, px)
    ctx = cairo.Context(surf)
    draw_glyph(ctx, px, rays=rays, prism=prism)
    return surface_to_pil(surf)


def font(name, size):
    return ImageFont.truetype(os.path.join(FONTS, name), size)


def spaced_text(text, fnt, color, spacing):
    """Text with letter-spacing, on a transparent image (tight)."""
    widths = [fnt.getlength(ch) for ch in text]
    w = int(sum(widths) + spacing * (len(text) - 1) + 4)
    asc, desc = fnt.getmetrics()
    img = Image.new("RGBA", (w, asc + desc + 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = 2
    for ch, cw in zip(text, widths):
        d.text((x, 2), ch, font=fnt, fill=color)
        x += cw + spacing
    return img.crop(img.getbbox())


def radial_bg(w, h):
    """TEMPO splash gradient, in purple: radial(120% 70% at 50% 42%)."""
    stops = [(0.0, (0x3A, 0x21, 0xB8)), (0.45, (0x1D, 0x11, 0x70)), (1.0, (0x0B, 0x07, 0x29))]
    cx, cy, rx, ry = w * 0.5, h * 0.42, w * 1.2 / 2 * 1.15, h * 0.7 / 2 * 1.6
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            t = min(1.0, math.hypot((x - cx) / rx, (y - cy) / ry))
            for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
                if t <= t1:
                    f = (t - t0) / (t1 - t0)
                    px[x, y] = tuple(int(c0[i] + (c1[i] - c0[i]) * f) for i in range(3))
                    break
    return img


def main():
    # ---------------- .ico (each size drawn natively so 16 px stays crisp)
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    imgs = {}
    for s in sizes:
        pad = 0.0 if s <= 24 else 0.04
        imgs[s] = render_icon(s, pad_frac=pad, edge=s >= 32)
    imgs[256].save(os.path.join(OUT, "icon.ico"), sizes=[(s, s) for s in sizes],
                   append_images=[imgs[s] for s in sizes[:-1]])
    imgs[256].save(os.path.join(OUT, "logo_256.png"))
    render_icon(512, pad_frac=0.04).save(os.path.join(ROOT, "docs", "logo.png"))
    render_icon(96).save(os.path.join(OUT, "logo_sidebar.png"))  # shown at 34-48 px

    # ---------------- splash pieces (2x; app scales them to the screen's DPI)
    S = 2
    W, H = 460 * S, 540 * S
    radial_bg(W, H).save(os.path.join(OUT, "splash_bg.png"))

    tile_px = 112 * S
    glow_pad = 60 * S
    big = tile_px + glow_pad * 2
    # glow: box-shadow 0 0 40px rgba(124,92,255,.55)
    glow = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.rounded_rectangle([glow_pad, glow_pad, glow_pad + tile_px, glow_pad + tile_px],
                         radius=int(tile_px * 0.268), fill=(124, 92, 255, 140))
    glow = glow.filter(ImageFilter.GaussianBlur(20 * S))
    t = render_icon(tile_px, rays=False, prism=False)
    glow.alpha_composite(t, (glow_pad, glow_pad))
    glow.save(os.path.join(OUT, "splash_tile.png"))
    glyph_only(tile_px, rays=False, prism=True).save(os.path.join(OUT, "splash_prism.png"))
    glyph_only(tile_px, rays=True, prism=False).save(os.path.join(OUT, "splash_rays.png"))

    # wordmark: Space Grotesk 700, 20px, letter-spacing 8px (same as TEMPO)
    spaced_text("SPECTRA", font("SpaceGrotesk-Bold.ttf", 20 * S), (255, 255, 255, 255), 8 * S).save(
        os.path.join(OUT, "splash_word.png"))
    # foot: "made by" Inter 13px + "TM" Space Grotesk 700 20px, letter-spacing 3px
    made = spaced_text("made by", font("Inter-Regular.ttf", 13 * S), (0xC2, 0xB4, 0xF5, 255), 0)
    tm = spaced_text("TM", font("SpaceGrotesk-Bold.ttf", 20 * S), (0xB3, 0x9D, 0xFF, 255), 3 * S)
    fw = max(made.width, tm.width)
    foot = Image.new("RGBA", (fw, made.height + 6 * S + tm.height), (0, 0, 0, 0))
    foot.alpha_composite(made, ((fw - made.width) // 2, 0))
    foot.alpha_composite(tm, ((fw - tm.width) // 2, made.height + 6 * S))
    foot.save(os.path.join(OUT, "splash_foot.png"))

    # sidebar wordmark + footer (1x and 2x source; CTkImage scales)
    spaced_text("SPECTRA", font("SpaceGrotesk-Bold.ttf", 18 * S), (255, 255, 255, 255), 5 * S).save(
        os.path.join(OUT, "side_word.png"))
    side_foot_made = spaced_text("made by", font("Inter-Regular.ttf", 11 * S), (0x8A, 0x93, 0xA6, 255), 0)
    side_tm = spaced_text("TM", font("SpaceGrotesk-Bold.ttf", 16 * S), (0xB3, 0x9D, 0xFF, 255), 3 * S)
    fw = max(side_foot_made.width, side_tm.width)
    sf = Image.new("RGBA", (fw, side_foot_made.height + 4 * S + side_tm.height), (0, 0, 0, 0))
    sf.alpha_composite(side_foot_made, ((fw - side_foot_made.width) // 2, 0))
    sf.alpha_composite(side_tm, ((fw - side_tm.width) // 2, side_foot_made.height + 4 * S))
    sf.save(os.path.join(OUT, "side_foot.png"))
    # installer artwork (Inno Setup wants 24-bit BMPs): 100 % and 200 % sizes
    pk = os.path.join(ROOT, "packaging")
    for scale in (1, 2):
        w, h = 164 * scale, 314 * scale
        side = radial_bg(w, h).convert("RGBA")
        logo = render_icon(round(72 * scale))
        side.alpha_composite(logo, ((w - logo.width) // 2, round(h * 0.36) - logo.height // 2))
        word = spaced_text("SPECTRA", font("SpaceGrotesk-Bold.ttf", 15 * scale), (255, 255, 255, 255), 5 * scale)
        side.alpha_composite(word, ((w - word.width) // 2, round(h * 0.36 + 36 * scale + 14 * scale)))
        made = spaced_text("made by", font("Inter-Regular.ttf", 10 * scale), (0xC2, 0xB4, 0xF5, 255), 0)
        tm = spaced_text("TM", font("SpaceGrotesk-Bold.ttf", 15 * scale), (0xB3, 0x9D, 0xFF, 255), 2 * scale)
        y = h - 30 * scale - made.height - tm.height
        side.alpha_composite(made, ((w - made.width) // 2, y))
        side.alpha_composite(tm, ((w - tm.width) // 2, y + made.height + 3 * scale))
        side.convert("RGB").save(os.path.join(pk, f"wizard_{scale * 100}.bmp"))
        sm = Image.new("RGBA", (55 * scale, 55 * scale), (255, 255, 255, 255))
        sm.alpha_composite(render_icon(55 * scale, pad_frac=0.04))
        sm.convert("RGB").save(os.path.join(pk, f"wizard_small_{scale * 100}.bmp"))
    print("assets written to", OUT)


if __name__ == "__main__":
    sys.exit(main())
