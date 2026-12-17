# -*- coding: utf-8 -*-
"""A221 · 操作指引文案全局清理 + ETF 纵轴缩放/右缘留白守卫。

1) 用户拍板「整个 APP 操作指引文字全删除，空间腾给有效信息」——
   报告 HTML 生成器/产物不得渲染操作指引（功能保留，文案移除，对齐黄金 A211）。
2) ETF 放大图移植黄金 K 线两功能：纵轴独立拖拽缩放+双击还原、最新点不黏右缘可留白。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAKE = ROOT / "backend" / "scripts" / "rebuild" / "make_html.py"
SEND = ROOT / "backend" / "scripts" / "rebuild" / "send_report.py"
REPORTS = [ROOT / "backend" / "data" / "reports" / "etf.html",
           ROOT / "app" / "app" / "src" / "main" / "assets" / "reports" / "etf.html"]


def _src(p):
    return p.read_text(encoding="utf-8")


# --- 操作指引文案清理（渲染层）-------------------------------------------
def test_no_rendered_operation_guide_in_make_html():
    src = _src(MAKE)
    # 页头/页脚/modal-foot 的可见文案不得含操作指引
    assert "<span>滚轮缩放" not in src, "modal-foot 操作指引未删"
    assert "双击复位 · Esc 关闭" not in src, "Esc 操作指引未删"
    assert "全部 9 张图：单击图表可弹出大图" not in src, "页脚操作指引未删"
    assert "content:'点击放大 · 滚轮缩放 · 拖拽平移'" not in src, "卡片角标操作指引未删"
    # 按钮是有效功能入口，必须保留
    for btn in ("mLatest", "mReset", "mYReset"):
        assert 'id="%s"' % btn in src, "%s 功能按钮不该被删" % btn


def test_no_operation_guide_in_mail_body():
    assert "点击放大、滚轮缩放" not in _src(SEND), "邮件正文含不可用的交互指引"


def test_rendered_report_no_guide_text():
    for p in REPORTS:
        if not p.exists() or "mYReset" not in _src(p):
            continue  # 产物尚未按 A221 重算（本地旧版），重算拉回后本断言生效
        html = _src(p)
        # 去掉 JS/CSS 注释后不得出现操作指引文案
        import re
        visible = re.sub(r"/\*.*?\*/", "", html, flags=re.S)
        visible = re.sub(r"//[^\n]*", "", visible)
        for kw in ("滚轮缩放", "拖拽平移", "双击复位", "Esc 关闭", "全部 9 张图"):
            assert kw not in visible, "%s 渲染层残留操作指引 %s" % (p.name, kw)


# --- 纵轴缩放 + 右缘留白 --------------------------------------------------
def test_yaxis_zone_and_algorithm():
    src = _src(MAKE)
    assert 'class="etf-yaxis-zone"' in src, "缺右侧纵轴拖拽带（物理分区）"
    assert "function etfAxisScaleCoeff(" in src, "缺 TradingView 纵轴缩放算法"
    assert "function etfBoundedRange(" in src, "缺有界范围（防压成一条线）"
    assert "ETF_MAX_PADDING_RATIO=0.20" in src, "缩放缓冲须对齐黄金 20%"
    assert "ETF_RIGHT_BLANK_MAX=12" in src, "右缘留白上限须对齐黄金 12 根"
    # 算法移植黄金：锚点快照 + 20% 缓冲 + 自底部向上坐标
    assert "startFromBottom" in src and "currentFromBottom" in src and "buffer" in src


def test_yaxis_rebuild_survives_self_heal():
    src = _src(MAKE)
    # buildModalChart 重建必须连 zone 一起重建并重新绑定，否则自愈后手势失效
    build = src[src.index("function buildModalChart("):src.index("function openModal(")]
    assert "etf-yaxis-zone" in build and "bindYZAxis()" in build, \
        "canvas 重建必须连同纵轴 zone 重建+绑定"
    assert "function bindYZAxis()" in src, "纵轴事件绑定须可重复调用"


def test_yaxis_zoom_does_not_move_x():
    src = _src(MAKE)
    i = src.index("function etfApplyYZoom(")
    body = src[i:src.index("\n}", i)]
    # 只写 y/y1 的 min/max，不得碰 x.min/x.max 或 pan
    assert "scales.y.min" in body and "scales.y1.min" in body, "须同时缩放双轴"
    assert "scales.x" not in body, "纵轴缩放不得改动横窗"
    assert "mChart.update('none')" in body, "纵轴缩放走零动画更新，保持跟手"


def test_right_blank_limit_only_on_modal():
    src = _src(MAKE)
    i = src.index("function buildModalChart(")
    build = src[i:src.index("function openModal(")]
    assert "zoom.limits.x.max=Math.max(0,n-1)+ETF_RIGHT_BLANK_MAX" in build, \
        "放大图须放开横轴右界允许留白"
    # 缩略图仍锁 original（withZoom 内），防止页面纵滑被吞
    wz = src[src.index("const withZoom="):src.index("function lineSpec(")]
    assert "limits:{x:{min:'original',max:'original'}}" in wz, "缩略图仍须锁死横轴边界"


def test_yaxis_reset_restores_auto_range():
    src = _src(MAKE)
    i = src.index("function etfResetY(")
    body = src[i:src.index("\n}", i)]
    assert "mYZoom=1" in body, "还原须重置缩放倍数"
    assert "delete mChart.options.scales.y.min" in body, "还原须撤掉手动 y 范围回到自动"


def test_operation_guide_guard_for_all_reports():
    """举一反三：天气/机票报告产物也不得渲染操作指引（注释不算）。"""
    import re
    for p in (ROOT / "backend" / "data" / "reports").glob("*.html"):
        if "mYReset" not in _src(p):
            continue  # 未重算的旧产物跳过
        visible = re.sub(r"/\*.*?\*/", "", _src(p), flags=re.S)
        visible = re.sub(r"//[^\n]*", "", visible)
        for kw in ("滚轮缩放", "拖拽平移", "双击复位", "Esc 关闭"):
            assert kw not in visible, "%s 残留 %s" % (p.name, kw)
