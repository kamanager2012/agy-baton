#!/usr/bin/env python3
"""生成 GitHub / X social preview 图 / Generate social preview images.

输出 1280x640 的 `docs/launch/social-preview.png`（中文）与
`docs/launch/social-preview.en.png`（English）：左侧定位文案，右侧合成的 v1.3.9 仪表盘截图
（截图来自 docs/screenshots/{zh,en}/dashboard.png，本身是假数据）。

    python3 tools/social_preview.py [--lang {zh,en,all}]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:  # pragma: no cover
    print("需要 Pillow：python3 -m pip install pillow", file=sys.stderr)
    raise SystemExit(2)

REPO = Path(__file__).resolve().parent.parent

W, H = 1280, 640
LEFT_X = 64
MAX_LEFT_WIDTH = 560
CJK = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
CJK_REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

SPECS = {
    "zh": {
        "src": REPO / "docs" / "screenshots" / "zh" / "dashboard.png",
        "out": REPO / "docs" / "launch" / "social-preview.png",
        "eyebrow": "ANTIGRAVITY CLI · ACCOUNT SWITCHER",
        "title": "agy-switch",
        "headline": "不反代的安全 agy 换号器",
        "headline_size": 33,
        "subhead": "只换本机登录态 · 切号 + 续接对话一个动作",
        "subhead_size": 21,
        "chips": ["不反代 · 不共享", "额度 / 用量只读", "纯标准库 · 无依赖 · 无遥测"],
        "caption": "仪表盘预览 / Dashboard — v1.3.9 合成演示数据",
    },
    "en": {
        "src": REPO / "docs" / "screenshots" / "en" / "dashboard.png",
        "out": REPO / "docs" / "launch" / "social-preview.en.png",
        "eyebrow": "ANTIGRAVITY CLI · ACCOUNT SWITCHER",
        "title": "agy-switch",
        "headline": "No-Proxy Account Switcher",
        "headline_size": 30,
        "subhead": "Swaps local login only · Switch + resume in 1 cmd",
        "subhead_size": 19,
        "chips": ["No proxy · No sharing", "Read-only quota & ledger", "Zero deps · No telemetry"],
        "caption": "Dashboard preview — v1.3.9 synthetic demo data",
    },
}


def font(size: int, bold: bool = True, index: int = 2) -> ImageFont.FreeTypeFont:
    path = CJK if bold else CJK_REG
    try:
        return ImageFont.truetype(path, size, index=index)
    except OSError:
        return ImageFont.truetype(path, size)


def rounded(img: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, img.size[0] - 1, img.size[1] - 1],
                                           radius=radius, fill=255)
    out = img.convert("RGBA")
    out.putalpha(mask)
    return out


def _draw_left_text(d: ImageDraw.ImageDraw, y: int, text: str, fnt: ImageFont.FreeTypeFont,
                    fill: tuple[int, int, int]) -> float:
    width = d.textlength(text, font=fnt)
    if width > MAX_LEFT_WIDTH:
        raise ValueError(f"Left column text overflow ({width:.1f}px > {MAX_LEFT_WIDTH}px): {text!r}")
    d.text((LEFT_X, y), text, font=fnt, fill=fill)
    return width


def render_preview(spec: dict[str, object]) -> Path:
    src = Path(spec["src"])
    out_path = Path(spec["out"])
    shot = Image.open(src).convert("RGB")
    # 取仪表盘上半部分，按卡片宽度缩放
    card_w, card_h = 600, 470
    ratio = card_w / shot.width
    shot = shot.resize((card_w, int(shot.height * ratio)), Image.LANCZOS)
    shot = shot.crop((0, 0, card_w, min(card_h, shot.height)))
    card = rounded(shot, 18)

    # 深色背景（垂直渐变）
    bg = Image.new("RGB", (W, H), "#070b14")
    d = ImageDraw.Draw(bg)
    top, bottom = (10, 16, 30), (18, 26, 44)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))

    # 右侧柔光
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([640, -220, 1500, 720], fill=(22, 60, 90))
    bg = Image.blend(bg, glow.filter(ImageFilter.GaussianBlur(120)), 0.30)
    d = ImageDraw.Draw(bg)

    # 左侧文案
    _draw_left_text(d, 84, str(spec["eyebrow"]), font(17, False), (96, 165, 250))
    _draw_left_text(d, 118, str(spec["title"]), font(64), (245, 248, 255))
    _draw_left_text(d, 222, str(spec["headline"]), font(int(spec["headline_size"])), (245, 248, 255))
    _draw_left_text(d, 270, str(spec["subhead"]), font(int(spec["subhead_size"]), False), (203, 213, 225))

    cy = 330
    chip_font_measure = font(16)
    chip_font_draw = font(16, False)
    for text in spec["chips"]:
        tw = d.textlength(text, font=chip_font_measure)
        if tw + 30 > MAX_LEFT_WIDTH:
            raise ValueError(f"Chip overflow ({tw + 30:.1f}px > {MAX_LEFT_WIDTH}px): {text!r}")
        d.rounded_rectangle([LEFT_X, cy, LEFT_X + tw + 30, cy + 34], radius=17,
                            fill=(13, 21, 36), outline=(96, 165, 250), width=1)
        d.text((LEFT_X + 15, cy + 8), text, font=chip_font_draw, fill=(191, 219, 254))
        cy += 46

    _draw_left_text(d, 556, "github.com/kamanager2012/agy-switch", font(20, False), (148, 163, 184))
    _draw_left_text(d, 586, "CC BY-NC-SA 4.0 · non-commercial · not affiliated with Google",
                    font(14, False), (100, 116, 139))

    # 右侧截图卡片 + 边框
    px, py = 660, 84
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([px + 8, py + 10, px + card_w + 8, py + card_h + 10],
                                             radius=20, fill=(0, 0, 0, 170))
    bg = Image.alpha_composite(bg.convert("RGBA"), shadow.filter(ImageFilter.GaussianBlur(16)))
    bg.alpha_composite(card, (px, py))
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle([px, py, px + card_w, py + card_h], radius=18,
                        outline=(56, 72, 100), width=2)
    d.text((px + 18, py + card_h + 16), str(spec["caption"]),
           font=font(15, False), fill=(100, 116, 139))

    out = bg.convert("RGB")
    out.save(out_path, "PNG", optimize=True)
    print(f"已生成 / generated: {out_path}")
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate agy-switch social preview images")
    parser.add_argument("--lang", choices=("zh", "en", "all"), default="all",
                        help="Which preview image(s) to generate (default: all)")
    args = parser.parse_args(argv)
    langs = ("zh", "en") if args.lang == "all" else (args.lang,)
    for lang in langs:
        render_preview(SPECS[lang])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
