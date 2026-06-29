#!/usr/bin/env python3
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
APP_RESOURCES = ROOT / "单词本.app" / "Contents" / "Resources"
ICONSET = APP_RESOURCES / "AppIcon.iconset"
BASE_PNG = ASSETS / "logo.png"
PREVIEW_PNG = ASSETS / "logo-preview.png"
ICNS = APP_RESOURCES / "AppIcon.icns"


def lerp(a: int, b: int, t: float) -> int:
    return round(a + (b - a) * t)


def gradient(size: int) -> Image.Image:
    top_left = (78, 222, 192)
    bottom_right = (5, 105, 143)
    img = Image.new("RGBA", (size, size))
    pix = img.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * (size - 1))
            vignette = 1 - 0.16 * math.hypot(x - size * 0.45, y - size * 0.42) / (size * 0.72)
            color = tuple(max(0, min(255, round(lerp(top_left[i], bottom_right[i], t) * vignette))) for i in range(3))
            pix[x, y] = (*color, 255)
    return img


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def add_shadow(base: Image.Image, shape: Image.Image, xy: tuple[int, int], blur: int, alpha: int) -> None:
    shadow = Image.new("RGBA", base.size, (0, 0, 0, 0))
    shadow.alpha_composite(shape, xy)
    shadow_alpha = shadow.getchannel("A").filter(ImageFilter.GaussianBlur(blur))
    colored = Image.new("RGBA", base.size, (0, 40, 55, alpha))
    colored.putalpha(shadow_alpha.point(lambda p: min(alpha, p)))
    base.alpha_composite(colored)


def draw_logo(size: int = 1024) -> Image.Image:
    scale = size / 1024
    base = gradient(size)
    mask = rounded_mask(size, round(210 * scale))
    base.putalpha(mask)
    draw = ImageDraw.Draw(base)

    # Subtle top shine and border.
    draw.rounded_rectangle(
        (18 * scale, 18 * scale, size - 18 * scale, size - 18 * scale),
        radius=190 * scale,
        outline=(190, 255, 239, 110),
        width=max(2, round(5 * scale)),
    )

    card_w, card_h = round(570 * scale), round(650 * scale)
    card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    card_draw = ImageDraw.Draw(card)
    card_draw.rounded_rectangle(
        (0, 0, card_w - 1, card_h - 1),
        radius=70 * scale,
        fill=(255, 255, 255, 248),
        outline=(218, 242, 236, 255),
        width=max(2, round(5 * scale)),
    )
    card_draw.polygon(
        [
            (card_w - 116 * scale, 0),
            (card_w - 1, 0),
            (card_w - 1, 116 * scale),
        ],
        fill=(226, 247, 242, 255),
    )
    card_draw.line(
        (card_w - 116 * scale, 0, card_w - 1, 116 * scale),
        fill=(204, 232, 226, 255),
        width=max(2, round(4 * scale)),
    )

    card_x, card_y = round(228 * scale), round(170 * scale)
    add_shadow(base, card, (card_x + round(22 * scale), card_y + round(28 * scale)), round(26 * scale), 120)
    base.alpha_composite(card, (card_x, card_y))

    # Small bookmark accent.
    draw.polygon(
        [
            (300 * scale, 810 * scale),
            (390 * scale, 810 * scale),
            (390 * scale, 945 * scale),
            (345 * scale, 910 * scale),
            (300 * scale, 945 * scale),
        ],
        fill=(38, 196, 164, 255),
    )
    return base


def save_iconset(base: Image.Image) -> None:
    ICONSET.mkdir(parents=True, exist_ok=True)
    sizes = [
        (16, "icon_16x16.png"),
        (32, "icon_16x16@2x.png"),
        (32, "icon_32x32.png"),
        (64, "icon_32x32@2x.png"),
        (128, "icon_128x128.png"),
        (256, "icon_128x128@2x.png"),
        (256, "icon_256x256.png"),
        (512, "icon_256x256@2x.png"),
        (512, "icon_512x512.png"),
        (1024, "icon_512x512@2x.png"),
    ]
    for px, name in sizes:
        resized = base.resize((px, px), Image.Resampling.LANCZOS)
        resized.save(ICONSET / name)


def save_icns() -> None:
    chunks = [
        ("icp4", ICONSET / "icon_16x16.png"),
        ("ic11", ICONSET / "icon_16x16@2x.png"),
        ("icp5", ICONSET / "icon_32x32.png"),
        ("ic12", ICONSET / "icon_32x32@2x.png"),
        ("ic07", ICONSET / "icon_128x128.png"),
        ("ic13", ICONSET / "icon_128x128@2x.png"),
        ("ic08", ICONSET / "icon_256x256.png"),
        ("ic14", ICONSET / "icon_256x256@2x.png"),
        ("ic09", ICONSET / "icon_512x512.png"),
        ("ic10", ICONSET / "icon_512x512@2x.png"),
    ]
    payload = bytearray()
    for chunk_type, path in chunks:
        data = path.read_bytes()
        payload.extend(chunk_type.encode("ascii"))
        payload.extend((len(data) + 8).to_bytes(4, "big"))
        payload.extend(data)
    ICNS.write_bytes(b"icns" + (len(payload) + 8).to_bytes(4, "big") + payload)


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    APP_RESOURCES.mkdir(parents=True, exist_ok=True)
    logo = draw_logo()
    logo.save(BASE_PNG)
    logo.resize((512, 512), Image.Resampling.LANCZOS).save(PREVIEW_PNG)
    save_iconset(logo)
    save_icns()
    print(f"saved {BASE_PNG}")
    print(f"saved {ICNS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
