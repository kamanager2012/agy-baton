#!/usr/bin/env python3
"""生成 GitHub social preview 图 / Generate the GitHub social preview image.

输出 1280x640 的 `docs/launch/social-preview.png`：左侧定位文案，右侧合成的仪表盘截图
（截图来自 docs/screenshots/zh/dashboard.png，本身是假数据）。

    python3 tools/social_preview.py
"""
from __future__ import annotations

import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:  # pragma: no cover
    print("需要 Pillow：python3 -m pip install pillow", file=sys.stderr)
    raise SystemExit(2)

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "docs" / "screenshots" / "zh" / "dashboard.png"
OUT = REPO / "docs" / "launch" / "social-preview.png"

W, H = 1280, 640
CJK = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
CJK_REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"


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


def main() -> int:
    shot = Image.open(SRC).convert("RGB")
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
    x = 64
    d.text((x, 84), "ANTIGRAVITY CLI · ACCOUNT SWITCHER", font=font(17, False), fill=(96, 165, 250))
    d.text((x, 118), "agy-switch", font=font(64), fill=(245, 248, 255))
    d.text((x, 222), "不反代的安全 agy 换号器", font=font(33), fill=(245, 248, 255))
    d.text((x, 270), "只换本机登录态 · 切号 + 续接对话一个动作", font=font(21, False), fill=(203, 213, 225))

    chips = ["不反代 · 不共享", "额度 / 用量只读", "多文件包 · 无依赖 · 无遥测"]
    cy = 330
    for text in chips:
        tw = d.textlength(text, font=font(16))
        d.rounded_rectangle([x, cy, x + tw + 30, cy + 34], radius=17,
                            fill=(13, 21, 36), outline=(96, 165, 250), width=1)
        d.text((x + 15, cy + 8), text, font=font(16, False), fill=(191, 219, 254))
        cy += 46

    d.text((x, 556), "github.com/kamanager2012/agy-switch", font=font(20, False), fill=(148, 163, 184))
    d.text((x, 586), "CC BY-NC-SA 4.0 · non-commercial · not affiliated with Google",
           font=font(14, False), fill=(100, 116, 139))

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
    d.text((px + 18, py + card_h + 16), "仪表盘 / Dashboard — 合成数据 / synthetic data",
           font=font(15, False), fill=(100, 116, 139))

    out = bg.convert("RGB")
    out.save(OUT, "PNG", optimize=True)
    print(f"已生成 / generated: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
