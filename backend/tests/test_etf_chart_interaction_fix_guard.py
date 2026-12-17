# -*- coding: utf-8 -*-
"""A222 守卫：锁死 ETF 放大图 zone 定位/badge 排版/天气 viewport 三项修复，防回归。

事故：A221 新增纵轴拖拽带时 .modal-chart 缺 position:relative，zone 绝对定位到
页面顶端竖贯全屏，盖住绘图区右缘与按钮 → 用户真机实测「新增功能全无效 + 原有
pan/pinch 也失效」。同时 A220 拆三 badge 后与后文挤在窄屏同一行重叠。

本守卫只做源码层断言（无网络/无浏览器），断言三项修复的源码痕迹都在。
浏览器级真实交互由人工真机验收 + 开发期 playwright 自检覆盖。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAKE_HTML = ROOT / "backend" / "scripts" / "rebuild" / "make_html.py"
WEATHER_HTML = ROOT / "backend" / "scripts" / "weather" / "weather_report_html.py"


def _src(p):
    return p.read_text(encoding="utf-8", errors="replace")


def test_modal_chart_is_position_relative_for_zone():
    """zone 为 absolute，父容器必须 relative——否则错位盖全屏。"""
    src = _src(MAKE_HTML)
    assert ".modal-chart{position:relative}" in src, \
        ".modal-chart 缺 position:relative，zone 会相对页面顶端错位（A222 事故根因）"


def test_zone_confined_to_y1_axis_area():
    """zone 只占右轴标签区，不压绘图区。"""
    src = _src(MAKE_HTML)
    assert "right:20px;bottom:14px;width:46px" in src, \
        "zone 须右移到 canvas y1 轴标签区（right:20px 对齐 modal-chart 内边距）"


def test_badges_on_own_wrapping_row():
    """三 badge 独立成行 + flex-wrap，不与后文挤在一起重叠。"""
    src = _src(MAKE_HTML)
    assert '<div class="sub badges">' in src, "badge 组未独立成行"
    assert "header.top .sub.badges{display:flex;flex-wrap:wrap" in src, \
        "badge 组缺 flex-wrap，窄屏仍会重叠"
    assert "white-space:nowrap" in src, "badge 文本须禁止内部换行"
    # 后文另起一个 sub，不在 badges 容器内
    assert '</span><span class="badge">__MARGINDATE__' not in src  # 防御性：不存在这种拼接
    assert '</span></div>\n    <div class="sub">沪深300合计' in src.replace(
        '<span class="badge">净申赎截至 __FLOWDATE__</span>',
        '</span><span class="badge">净申赎截至 __FLOWDATE__</span>'), \
        "后文须与 badge 组分行"


def test_three_badges_still_honest():
    """A220 分项标注不被 A222 排版修复破坏。"""
    src = _src(MAKE_HTML)
    for marker in ("行情/份额截至 __DATE__", "融资余额截至 __MARGINDATE__", "净申赎截至 __FLOWDATE__"):
        assert marker in src, "分项标注丢失: %s" % marker


def test_zone_rebuild_and_handlers_intact():
    """A221 的 zone 重建/事件绑定/横窗不动逻辑不被本次修复破坏。"""
    src = _src(MAKE_HTML)
    assert 'mChartBox.innerHTML=\'<canvas id="mChart"></canvas><div class="etf-yaxis-zone"' in src
    assert "function bindYZAxis()" in src and "mYAxis=document.getElementById('mYAxis'); bindYZAxis()" in src
    assert "zoom.limits.x.max=Math.max(0,n-1)+ETF_RIGHT_BLANK_MAX" in src


def test_weather_viewport_disables_page_pinching():
    """天气日报不需要双指缩放：viewport 须显式钉死 user-scalable=no。"""
    src = _src(WEATHER_HTML)
    assert "user-scalable=no" in src, "天气 viewport 缺 user-scalable=no"
    assert "maximum-scale=1" in src, "天气 viewport 缺 maximum-scale=1"
