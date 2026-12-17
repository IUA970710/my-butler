# -*- coding: utf-8 -*-
"""从品牌源图生成 Android 通知栏图标（衡序，替换旧昊动黄色笑脸）。

背景（2026-12-02 用户真机反馈）：
  通知栏常驻通知左侧仍显示旧版黄色笑脸图标 + "昊动 · 正在后台守护" 文案。
  根因：通知 Notifier 用的 smallIcon 是系统默认 ic_dialog_info，
  且资源包里遗留旧版 ic_launcher_foreground.png（黄色笑脸）会被部分
  ROM 当作通知大图标。本脚本生成：
    1. 单色小图标 ic_stat_hengxu.png（白色图案+透明底，Android 5.0+ 自动着色）
       各档 drawable-{dpi}：24/36/48/72/96 px
    2. 彩色大图标 ic_notify_large.png（方案A彩色版，通知展开时显示）
       各档 drawable-{dpi}：48/72/96/144/192 px

用法：python tools/make_notification_icons.py
"""
from pathlib import Path
import sys

try:
    from PIL import Image, ImageFilter
except ImportError:
    print("需要 Pillow：pip install pillow")
    sys.exit(1)
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "tools" / "assets" / "ic_launcher_source.png"
RES = ROOT / "app" / "app" / "src" / "main" / "res"
# Android 通知小图标标准尺寸（dp×density）
SMALL = {"mdpi": 24, "hdpi": 36, "xhdpi": 48, "xxhdpi": 72, "xxxhdpi": 96}
LARGE = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}


def load_tight():
    """裁紧主体（复用 launcher 图标同一源图），返回 RGBA 方图。"""
    im = Image.open(SRC).convert("RGBA")
    a = im.getchannel("A")
    box = a.getbbox()
    assert box, "源图全透明"
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    side = max(x1 - x0, y1 - y0) + 4
    tight = im.crop((int(cx - side / 2), int(cy - side / 2),
                     int(cx + side / 2), int(cy + side / 2)))
    return tight.filter(ImageFilter.UnsharpMask(radius=1.0, percent=130, threshold=3))


def main():
    tight = load_tight()
    assert tight.width >= 700, "源主体裁紧后不足 700px"

    # 1. 单色通知小图标：不能用 alpha（主体是整块不透明深灰方形，会得到白块）。
    #    按亮度提取齿轮/指针/宝石的高光轮廓：暗底(~50-90)→透明，亮部(>120)→白色。
    #    Android 5.0+ 自动把白色图案染成系统强调色，透明区透出通知底色。
    arr = np.array(tight).astype(float)
    lum = arr[:, :, :3].mean(axis=2)
    alpha = np.clip((lum - 120) * 4, 0, 255).astype(np.uint8)
    rgba = np.zeros((tight.height, tight.width, 4), dtype=np.uint8)
    rgba[:, :, :3] = 255
    rgba[:, :, 3] = alpha
    mono = Image.fromarray(rgba, "RGBA")
    # 校验：alpha 覆盖率须在 3%~35%（太低=空图标，太高=白块）
    fill = (alpha > 0).mean()
    assert 0.03 <= fill <= 0.35, "单色图标 alpha 覆盖 %.1f%% 异常（须 3%%~35%%）" % (fill * 100)
    for density, px in SMALL.items():
        p = RES / ("drawable-" + density) / "ic_stat_hengxu.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        mono.resize((px, px), Image.LANCZOS).save(p, "PNG", optimize=True)
        print("  small %-8s %3dx%-3d %6d bytes" % (density, px, px, p.stat().st_size))

    # 2. 彩色通知大图标：直接复用方案A（透明底，不做深灰填充）
    for density, px in LARGE.items():
        p = RES / ("drawable-" + density) / "ic_notify_large.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        tight.resize((px, px), Image.LANCZOS).save(p, "PNG", optimize=True)
        print("  large %-8s %3dx%-3d %6d bytes" % (density, px, px, p.stat().st_size))

    print("通知图标生成完成：small（单色）+ large（彩色方案A），旧黄色笑脸已不再引用")


if __name__ == "__main__":
    main()
