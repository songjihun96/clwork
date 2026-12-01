"""운영실 앱 아이콘 만들기: python make_icons.py → public/*.png"""
import os

from PIL import Image, ImageDraw

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public")
NAVY = (15, 23, 42)
GREEN = (34, 197, 94)


def pulse(d, size, color, width, pad):
    w = h = size
    y = h * 0.55
    pts = [(pad, y), (w * 0.33, y), (w * 0.42, h * 0.30), (w * 0.53, h * 0.75), (w * 0.61, y), (w - pad, y)]
    d.line(pts, fill=color, width=width, joint="curve")
    r = width * 0.9
    d.ellipse([w - pad - r, y - r, w - pad + r, y + r], fill=color)


def icon(size, maskable=False, rounded=True):
    scale = 4
    S = size * scale
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if maskable or not rounded:
        d.rectangle([0, 0, S, S], fill=NAVY)
    else:
        d.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.22), fill=NAVY)
    pad = S * (0.26 if maskable else 0.18)
    pulse(d, S, GREEN, int(S * 0.075), pad)
    return img.resize((size, size), Image.LANCZOS)


def badge(size=72):
    S = size * 4
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    pulse(ImageDraw.Draw(img), S, (255, 255, 255, 255), int(S * 0.1), S * 0.1)
    return img.resize((size, size), Image.LANCZOS)


icon(192).save(os.path.join(OUT, "icon-192.png"))
icon(512).save(os.path.join(OUT, "icon-512.png"))
icon(512, maskable=True).save(os.path.join(OUT, "icon-maskable-512.png"))
icon(180, rounded=False).save(os.path.join(OUT, "apple-touch-icon.png"))
badge().save(os.path.join(OUT, "badge-72.png"))
print("ok")
