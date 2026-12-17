import pytest  # A46 守卫分层
pytestmark = pytest.mark.p2

# -*- coding: utf-8 -*-
"""ETF 图表 v18 五修守卫（2026-11-28 用户真机反馈）。

1) 图标丢失：上证50净申赎图偶发全空白 —— 原 makeInlineChart 用
   try{new Chart}catch(e){} 静默吞异常，WebView 首帧 canvas 尺寸为 0 时建图失败
   且永不重试。治本：已建实例只 resize 不重复 new + ResizeObserver 代理 + 退避重试。
2) 放大图偶发无法缩放：重复 new Chart 令 canvas 尺寸累积、zoom 手势失效；
   modal canvas 未显式 touch-action:none。治本：openModal 先销毁旧实例 + 双帧 resize
   + ResizeObserver + modal canvas touch-action:none。
3) 两个展开加号加大加粗。
4) 6 张长序列图展示起点从 2020 改 2024-01-01（缓存/Excel 仍全量）。
5) 融资余额图缺 11-27：fetch_margin.py 的 DATES[:-1] 无条件裁掉最后交易日；
   上交所 11-27 两融其实已公布（2000 行），是脚本主动裁掉没抓。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAKE = ROOT / "backend" / "scripts" / "rebuild" / "make_html.py"
MARGIN = ROOT / "backend" / "scripts" / "rebuild" / "fetch_margin.py"
ETF = ROOT / "backend" / "data" / "reports" / "etf.html"


def _src(p):
    return p.read_text(encoding="utf-8")


# --- 问题1：内嵌图偶发空白 ----------------------------------------------
def test_inline_chart_no_silent_blank_and_retries():
    src = _src(MAKE)
    i = src.index("function makeInlineChart(")
    body = src[i:src.index("\n[['flow'", i)]
    assert "Chart.getChart?Chart.getChart(cv):null" in body, \
        "已建实例必须先查已存在，只 resize 不重复 new（重复 new 令 canvas 尺寸累积）"
    assert "window.ResizeObserver" in body, "内嵌图须用 ResizeObserver 代理容器尺寸"
    assert "cv.__hdRO" in body, "observer 须挂在 canvas 上以便重建前 disconnect"
    assert "retry<3" in body, "建图失败必须退避重试，不许静默空白"
    assert "data-chart-error" in body, "重试耗尽须打可见标记，不许无声失败"
    assert "pendingCharts.some(p=>p[0]===cv)" in body, "重试期间折叠 details 须重新入队，否则永久空白"
    assert "try{ new Chart" not in body, "禁止旧的静默吞异常写法"
    assert '.chartbox[data-chart-error="1"]::before' in src, "须有可见的失败提示样式"


# --- 问题2：放大图偶发无法缩放 ------------------------------------------
def test_modal_open_idempotent_and_zoom_touch():
    src = _src(MAKE)
    i = src.index("function openModal(")
    body = src[i:src.index("\n}\n", i) + 3]
    assert "mChart.destroy();mChart=null" in body, "openModal 必须先销毁旧实例，防重入重复建图"
    assert "mResizeObserver" in body, "modal 须管理 ResizeObserver"
    b = src[src.index("function buildModalChart("):]
    b = b[:b.index("\n}\n") + 3]
    assert "requestAnimationFrame(()=>requestAnimationFrame" in b, "modal 建图须双帧 resize"
    css = src[src.index(".modal-chart{flex"):src.index(".modal-foot{")]
    assert ".modal-chart canvas{touch-action:none!important}" in css, \
        "modal canvas 须显式 touch-action:none，否则 zoom/pinch 偶发失效"


# --- 问题3：加号加大加粗 ------------------------------------------------
def test_fold_plus_bigger_and_bolder():
    src = _src(MAKE)
    i = src.index("details.fold>summary::after")
    line = src[i:src.index("\n", i)]
    assert "font-size:22px" in line, "展开加号须加大"
    assert "font-weight:700" in line, "展开加号须加粗"


# --- 问题4：起点 2024-01-01 ---------------------------------------------
def test_long_series_start_2024():
    src = _src(MAKE)
    assert "SERIES_START = '2024-01-01'" in src
    assert "trim_start([{f: r.get(f) for f in FUSION_FIELDS}" in src
    assert "trim_start([{f: r.get(f) for f in FIN_FIELDS}" in src
    assert "2024-01-01 至今" in src, "口径说明须同步改起点"


# --- 问题5：融资余额不再裁掉最后交易日 ----------------------------------
def test_margin_never_truncates_last_day():
    src = _src(MARGIN)
    assert "DATES = DATES[:-1]" not in src, \
        "禁止无条件裁掉最后交易日——这正是 11-27 融资数据缺失的根因"
    assert "fetch_one 返回 {} 不入 store" in src, "须注明靠空记录自动重试机制"


# [GUARD-REMOVED 2026-11-29 A46]
# 删了什么：v18 版本守卫内的 ETF 落地产物检查（原三份版本守卫各读一次 HTML）
# 为什么：三份重复读同一文件、断言冗余；关键修复标记需保留但读取只需一份
# 谁覆盖：test_etf_landed_guard.py::test_landed_report_reflects_all_version_fixes（含 v18 标记）
# 自验：python tools/audit_selfcheck.py --pattern 'test_etf_landed_guard' --glob '*.py' → 全命中逐条判读，三份版本标记均在新守卫中
