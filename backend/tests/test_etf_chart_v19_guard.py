import pytest  # A46 守卫分层
pytestmark = pytest.mark.p2

# -*- coding: utf-8 -*-
"""ETF 图表 v19 交互守卫（2026-11-28 用户真机反馈）。

1) 缩略图 tooltip 白框残留：Android WebView 的 touch 结束不派发 mouseout，
   手指划过弹出的 index tooltip 白框永久残留（用户截图 2026-04-13）。
   修法：内嵌图(interactive=false)禁 tooltip，放大 modal 保留以便看具体日期份额。
2) 放大图横滑迟滞不跟手：700 点×2 序列每帧全量重绘 + 默认缩放动画 + 高 DPR
   (手机 3x~4x，canvas 像素翻 9~16 倍)。修法：animation:false + 放大图 DPR 限 1.5。
   注：chartjs-plugin-zoom v2.2.0 无 inertia 选项，v2 用 pointer events 本就松手即停，
   不加 placebo 项。
3) 想划到最新日期粘滞：加「跳到最新」按钮，zoomScale 直达末尾 60 交易日窗口。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAKE = ROOT / "backend" / "scripts" / "rebuild" / "make_html.py"
ETF = ROOT / "backend" / "data" / "reports" / "etf.html"


def _src(p):
    return p.read_text(encoding="utf-8")


# --- 问题1：缩略图禁 tooltip，放大图保留 --------------------------------
def test_inline_tooltip_disabled_modal_kept():
    src = _src(MAKE)
    i = src.index("const withZoom=")
    body = src[i:src.index("\n};", i)]
    assert "if(!big && opt.plugins.tooltip) opt.plugins.tooltip.enabled=false" in body, \
        "内嵌缩略图必须禁 tooltip，否则手指划过白框残留在缩略图上"
    assert "if(big && opt.plugins.tooltip) opt.plugins.tooltip.enabled=false" not in body, \
        "放大 modal 必须保留 tooltip 以便查看具体日期份额"


# --- 问题2：DPR 限幅（animation 断言已由 v20 test_zoom_has_damping 严格覆盖）---
def test_pan_smooth_animation_dpr():
    src = _src(MAKE)
    assert "opt.devicePixelRatio=Math.min(window.devicePixelRatio||1,1.5)" in src, \
        "放大图 DPR 须限 1.5，避免高 DPR 手机 canvas 像素翻倍拖慢 pan"
    i = src.index("const withZoom=")
    body = src[i:src.index("\n};", i)]
    assert "pan:{enabled:big,mode:'x'}" in body, \
        "pan 须保持 x 轴模式（v2.2.0 用 pointer events 松手即停，无 inertia 选项）"
    assert "inertia" not in body, "inertia 在 chartjs-plugin-zoom v2.2.0 是无效项，不许加 placebo"


# --- 问题3：跳到最新按钮 -------------------------------------------------
def test_jump_to_latest_button():
    src = _src(MAKE)
    assert 'id="mLatest"' in src and "跳到最新" in src, "modal 须有「跳到最新」按钮"
    i = src.index("function jumpToLatest(")
    body = src[i:src.index("\n}", i)]
    # A223 后末真实点是 total-1-ETF_RIGHT_BLANK_MAX（补了空 label 留白），
    # 跳到最新须 zoomScale 到「末尾真实窗口」而非 raw n-1；两种实现都算达标：
    #   旧：max:n-1
    #   新：Math.min(total-1,lastReal+ETF_DEFAULT_RIGHT_BLANK)
    assert "zoomScale('x'" in body, "跳到最新须用 zoomScale 直达，不必一路横滑"
    assert ("max:n-1" in body
            or ("Math.min(total-1" in body and "lastReal" in body)), \
        "跳到最新须 zoomScale 到末尾窗口（A223 后为 lastReal 留白窗口）"
    # v20 改为 bindFootButton（点后 blur 去粘滞高亮），两种绑定都视为保留按钮
    assert ("document.getElementById('mLatest').onclick=jumpToLatest" in src
            or "bindFootButton('mLatest',jumpToLatest)" in src), \
        "「跳到最新」按钮须仍绑定 jumpToLatest"


# [GUARD-REMOVED 2026-11-29 A46]
# 删了什么：v19 落地检查 + "内置版与云端 etf.html 逐字节一致"断言
# 为什么：逐字节一致与 test_bundled_report_guard 的结构等价口径打架，云端每日数据更新而 APK 未重出时会红灯逼回滚数据上云（A43 类潜伏事故）
# 谁覆盖：test_etf_landed_guard.py（落地）+ test_bundled_report_guard.py（结构等价，允许云端数据更新）
# 自验：python tools/audit_selfcheck.py --pattern '逐字节一致' --glob '*.py' → 审计只点名 v19，自验补出 v20 同款，两处均已删
