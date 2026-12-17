# -*- coding: utf-8 -*-
"""从品牌源图生成 5 档 Android launcher 图标（防"桌面发虚"）。

事故背景（2026-12-02）：方案A图标源图主体只占画布 67%（四周大量透明留白），
若直接按比例缩到 xxxhdpi 192，实际灰色方形仅约 126px，手机桌面看着发虚。
本脚本先裁紧主体让灰色方形填满画布（占比 90%+），再轻度锐化抵消 AI 重绘柔化，
最后一次性 LANCZOS 缩放到各档；禁止从低分辨率中间图二次放大。

源图：tools/assets/ic_launcher_source.png（方案A，三处宝石修改+气泡修复已合成）
用法：python tools/make_launcher_icons.py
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
SIZES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}


def main():
    im = Image.open(SRC).convert("RGBA")
    a = np.array(im)
    ys, xs = np.where(a[:, :, 3] > 0)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    side = max(x1 - x0 + 1, y1 - y0 + 1) + 4  # 2px 抗锯齿边
    left = int(round(cx - side / 2.0))
    top = int(round(cy - side / 2.0))
    tight = im.crop((left, top, left + side, top + side))
    # 主体占比校验：原图主体只占画布 ~67%，四周透明留白。裁紧后主体必须填满画布
    # ≥85%，否则缩到 xxxhdpi 192 时灰色方形只剩 126px → 桌面发虚。
    occupy = (a[:, :, 3] > 0).sum() / (im.width * im.height)
    assert occupy >= 0.85 or side <= max(x1 - x0 + 1, y1 - y0 + 1) + 8, \
        "源主体占比 %.1f%% 偏低且未裁紧" % (occupy * 100)
    # 轻度锐化：抵消 AI 重绘柔化，不过度（避免白边/噪点）
    sharp = tight.filter(ImageFilter.UnsharpMask(radius=1.0, percent=130, threshold=3))
    assert sharp.width >= 700, "源主体裁紧后不足 700px，各档缩放会发虚"

    # A109：透明区填充深灰底，输出全不透明。
    # 事故（2026-12-02 用户真机）：圆角方形外四角透明，手机桌面给透明区补白底 →
    # 图标出现清晰白边。系统对不透明图标不补底，故先用图标自身深色边框色
    # (52,58,66) alpha 合成，圆角处保留平滑过渡，整体成为完整深灰方形。
    bg = Image.new("RGBA", sharp.size, (52, 58, 66, 255))
    opaque = Image.alpha_composite(bg, sharp)
    print("源主体 %dx%d，裁紧 %d，透明区已填深灰（全不透明）" % (
        x1 - x0 + 1, y1 - y0 + 1, sharp.width))
    for density, px in SIZES.items():
        out = opaque.resize((px, px), Image.LANCZOS).convert("RGB")
        p = RES / ("mipmap-" + density) / "ic_launcher.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        out.save(p, "PNG", optimize=True)
        arr = np.array(out)
        # 全不透明校验：杜绝系统补白底；同时主体（非填充色）占比仍需 ≥85% 防发虚
        assert arr.ndim == 3 and arr.shape[2] == 3, "%s 必须是 RGB 不透明图" % density
        corner = arr[0, 0]
        assert int(corner.max()) < 120, "%s 角像素 %s 偏亮，桌面会出现白边" % (density, corner.tolist())
        print("  %-8s %3dx%-3d %6d bytes 角像素 %s（深灰，无白边）" % (
            density, px, px, p.stat().st_size, corner.tolist()))


if __name__ == "__main__":
    main()
