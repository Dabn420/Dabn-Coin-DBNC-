#!/usr/bin/env python3
"""Draws DBNC Wallet's iPhone pictures (the same gold coin as the website and the Android apps).

    python3 ios/make-icons.py

Writes into ios/DBNCWallet/DBNCWallet/Assets.xcassets:
  AppIcon   1024x1024, opaque (iPhone icons can't be see-through): the coin with a wallet badge
  Coin      512x512 with a transparent background: the coin alone, for the app's header
Needs cairocffi (pip install cairocffi) and the DejaVu Serif Bold font.
"""
import json
import math
import os

import cairocffi as cairo

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "DBNCWallet", "DBNCWallet", "Assets.xcassets")
BG = (0x1E / 255, 0x1A / 255, 0x14 / 255)


def rgb(h):
    return ((h >> 16) & 255) / 255, ((h >> 8) & 255) / 255, (h & 255) / 255


def coin(ctx, cx, cy, r):
    # Dark rim.
    ctx.arc(cx, cy, r, 0, 2 * math.pi)
    ctx.set_source_rgb(*rgb(0x3B2A12))
    ctx.fill()
    # Gold face, lit from the top left.
    g = cairo.RadialGradient(cx - r * 0.35, cy - r * 0.4, r * 0.05, cx, cy, r * 0.97)
    g.add_color_stop_rgb(0, *rgb(0xFFE88A))
    g.add_color_stop_rgb(0.55, *rgb(0xF2C232))
    g.add_color_stop_rgb(1, *rgb(0xC9921A))
    ctx.arc(cx, cy, r * 0.955, 0, 2 * math.pi)
    ctx.set_source(g)
    ctx.fill()
    # Raised inner ring.
    ctx.set_line_width(r * 0.035)
    ctx.arc(cx, cy, r * 0.80, 0, 2 * math.pi)
    ctx.set_source_rgba(*rgb(0x9C6E12), 0.9)
    ctx.stroke()
    # Dotted ring.
    ctx.set_line_width(r * 0.03)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    circ = 2 * math.pi * r * 0.71
    n = 38
    ctx.set_dash([circ / n * 0.45, circ / n * 0.55])
    ctx.arc(cx, cy, r * 0.71, 0, 2 * math.pi)
    ctx.set_source_rgba(*rgb(0xA87A1C), 0.85)
    ctx.stroke()
    ctx.set_dash([])
    # The D.
    ctx.select_font_face("DejaVu Serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    ctx.set_font_size(r * 1.12)
    x_bearing, y_bearing, width, height, _, _ = ctx.text_extents("D")
    x = cx - width / 2 - x_bearing
    y = cy - height / 2 - y_bearing
    ctx.move_to(x + r * 0.02, y + r * 0.025)
    ctx.set_source_rgba(*rgb(0xFFF1B8), 0.55)  # soft highlight under the letter
    ctx.show_text("D")
    ctx.move_to(x, y)
    ctx.set_source_rgb(*rgb(0x5A3B0C))
    ctx.show_text("D")


def rounded(ctx, x, y, w, h, rad):
    ctx.new_sub_path()
    ctx.arc(x + w - rad, y + rad, rad, -math.pi / 2, 0)
    ctx.arc(x + w - rad, y + h - rad, rad, 0, math.pi / 2)
    ctx.arc(x + rad, y + h - rad, rad, math.pi / 2, math.pi)
    ctx.arc(x + rad, y + rad, rad, math.pi, 3 * math.pi / 2)
    ctx.close_path()


def wallet(ctx, x, y, w, h):
    lw = w * 0.05
    rounded(ctx, x, y, w, h, h * 0.16)
    ctx.set_source_rgb(*rgb(0x3A2A16))
    ctx.fill_preserve()
    ctx.set_line_width(lw)
    ctx.set_source_rgb(*rgb(0xFFCF3F))
    ctx.stroke()
    # Flap with its clasp.
    fx, fy, fw, fh = x + w * 0.52, y + h * 0.30, w * 0.52, h * 0.42
    rounded(ctx, fx, fy, fw, fh, fh * 0.28)
    ctx.set_source_rgb(*rgb(0x3A2A16))
    ctx.fill_preserve()
    ctx.set_line_width(lw)
    ctx.set_source_rgb(*rgb(0xFFCF3F))
    ctx.stroke()
    ctx.arc(fx + fw * 0.33, fy + fh / 2, fh * 0.2, 0, 2 * math.pi)
    ctx.set_source_rgb(*rgb(0xFFCF3F))
    ctx.fill()


def write_set(name, files, contents):
    d = os.path.join(ASSETS, name)
    os.makedirs(d, exist_ok=True)
    for fname, surface in files:
        surface.write_to_png(os.path.join(d, fname))
    with open(os.path.join(d, "Contents.json"), "w") as f:
        json.dump(contents, f, indent=2)


def main():
    os.makedirs(ASSETS, exist_ok=True)
    with open(os.path.join(ASSETS, "Contents.json"), "w") as f:
        json.dump({"info": {"author": "xcode", "version": 1}}, f, indent=2)

    # App icon: opaque, coin slightly up and left so the wallet badge fits.
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, 1024, 1024)
    ctx = cairo.Context(s)
    ctx.set_source_rgb(*BG)
    ctx.paint()
    coin(ctx, 470, 470, 360)
    wallet(ctx, 560, 640, 330, 220)
    write_set("AppIcon.appiconset", [("AppIcon.png", s)], {
        "images": [{"filename": "AppIcon.png", "idiom": "universal", "platform": "ios", "size": "1024x1024"}],
        "info": {"author": "xcode", "version": 1},
    })

    # The coin alone, see-through around it.
    c = cairo.ImageSurface(cairo.FORMAT_ARGB32, 512, 512)
    coin(cairo.Context(c), 256, 256, 250)
    write_set("Coin.imageset", [("Coin.png", c)], {
        "images": [{"filename": "Coin.png", "idiom": "universal"}],
        "info": {"author": "xcode", "version": 1},
    })

    # Colors: the launch screen background and the gold accent.
    for name, hexcolor in (("LaunchBackground.colorset", 0x1E1A14), ("AccentColor.colorset", 0xFFCF3F)):
        r, g, b = rgb(hexcolor)
        d = os.path.join(ASSETS, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "Contents.json"), "w") as f:
            json.dump({
                "colors": [{"color": {"color-space": "srgb", "components": {
                    "alpha": "1.000", "red": f"{r:.3f}", "green": f"{g:.3f}", "blue": f"{b:.3f}"}}, "idiom": "universal"}],
                "info": {"author": "xcode", "version": 1},
            }, f, indent=2)
    print("Wrote", ASSETS)


if __name__ == "__main__":
    main()
