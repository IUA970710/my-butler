# -*- coding: utf-8 -*-
"""ETF 报告信息密度守卫（L-06，2026-11-26）。

用户反馈：APP 端相同内容排成长长一串、越搞越长；净流入是白色字体。
定稿：3 卡+3 日卡+12 行表合成 3×3 速览矩阵；数值带 pos/neg 语义色；
6 张长序列图默认折叠，展开后再建图（避免 0×0 空白）。
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "backend" / "scripts" / "rebuild" / "make_html.py"
REPORT = ROOT / "backend" / "data" / "reports" / "etf.html"


def _src():
    return SRC.read_text(encoding="utf-8")


def _body(src, name):
    i = src.index("def " + name)
    return src[i:src.index("\ndef ", i + 10)]


def test_summary_is_three_by_three_matrix_with_sign_classes():
    body = _body(_src(), "prerender_summary")
    assert "quickmatrix" in body, "汇总区应改为 3×3 速览矩阵"
    assert "for i in reversed(range(3))" in body, "矩阵应覆盖 3 个交易日且最新排在上方"
    assert "cls = _sign(r['flow'])" in body, "净流入必须带 pos/neg 语义类（白字根因）"
    assert "turnover" not in body, "矩阵不应再展示成交额"
    assert "idx_turnover" not in body, "矩阵不应再展示指数成交额"


def test_flow_table_removed_but_chart_kept():
    body = _body(_src(), "prerender_flow_grid")
    assert "<thead>" not in body and "<tbody>" not in body, "12 行明细表必须删除"
    assert 'canvas id="flow_%s"' in body, "净申赎趋势图必须保留"


def test_long_charts_folded_by_default():
    src = _src()
    assert '<details class="fold" id="fusionFold">' in src, "融合图区须默认折叠"
    assert '<details class="fold" id="marginFold">' in src, "融资图区须默认折叠"
    assert "<details" in src and " open>" not in src, "details 不得默认展开"


def test_folded_charts_initialized_lazily():
    """折叠区内 canvas 在 display:none 时建图会 0×0，必须可见后再建。"""
    src = _src()
    assert "cv.offsetParent===null" in src, "隐藏 canvas 应推迟初始化"
    assert "pendingCharts" in src, "缺少待建图表队列"
    assert "details.fold" in src and "addEventListener('toggle'" in src, "展开时应触发补建"
    assert src.count("requestAnimationFrame(()=>requestAnimationFrame(flushPendingCharts))") >= 1, \
        "补建须等两帧布局稳定，避免 0×0 空白"


def test_landed_report_has_matrix_and_no_turnover_table():
    """落地产物验证：矩阵 3 个日期、红绿语义类在、旧 12 行表头不在。"""
    if not REPORT.exists():
        pytest.skip("报告产物为本地生成，CI 无此文件时跳过（源码断言仍覆盖）")
    html = REPORT.read_text(encoding="utf-8")
    assert "quickmatrix" in html, "产物缺少速览矩阵"
    assert "（最新）" in html, "矩阵缺少最新交易日标注"
    assert html.count('class="dt" colspan="3"') == 3, "日期应独占一行、三格等宽"
    # 红涨绿跌靠 make_html._sign 的 pos/neg 分支保证；当天可能全涨（如 2026-11-28
    # 近三日 ETF 净申赎全为正），故产物层只要求「每个数值都带了着色类」，不强制必有下跌。
    src = _src()
    assert "'pos' if v > 0 else ('neg' if v < 0 else '')" in src, "_sign 必须区分红涨绿跌"
    colored = html.count('class="v pos"') + html.count('class="v neg"')
    assert colored >= 9, f"三个日期共 9 个数值都应着色（实际 {colored}）"
    assert html.count('class="pct"') >= 9, "三个日期都须显示历史分位"
    assert "font-weight:500" in html and "font-size:20px;font-weight:500" in html, \
        "字体须降锐利度（字重 500、数值 20px）"
    assert "指数成交额" not in html, "产物仍有指数成交额列/表头"
    assert len(re.findall(r"<details class=\"fold\"", html)) == 2, "折叠区数量不对"
