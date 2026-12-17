"""ETF 日报窗口守卫（2026-11-26）。

用户拍板：文字明细只留最近 3 个交易日（看重点），柱状图留最近 12 个
交易日（看趋势），两者互补、不再重复刷屏。底层数据源仍保持 15 个交易日，
Excel / APP / selftest 不受影响——只收紧邮件的展示窗口。
"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SEND = ROOT / "backend" / "scripts" / "rebuild" / "send_report.py"
CHARTS = ROOT / "backend" / "scripts" / "rebuild" / "mail_charts.py"
PREVIEW = ROOT / "backend" / "scripts" / "output" / "mail_preview" / "daily.html"
DATA = ROOT / "backend" / "scripts" / "output" / "dashboard_data.json"


def test_text_window_is_last_three_days():
    """正文文字明细必须只取最近 3 个交易日，标题同步为 3 日。"""
    src = SEND.read_text(encoding="utf-8")
    assert "dates = [x['date'] for x in base][-3:]" in src, \
        "文字明细窗口应为最近 3 个交易日"
    assert "净申赎速览 · 近 3 个交易日（亿元）" in src, "矩阵区标题未同步为 3 日（L-06）"
    assert "最近 15 个交易日净申赎（亿元）" not in src, "仍残留 15 日旧标题"
    assert "最近 12 个交易日净申赎" in src, "柱状图说明应标注 12 日"


def test_chart_window_is_last_twelve_days():
    """柱状图绘制窗口必须是最近 12 个交易日（cid 名沿用历史 flow_15d）。"""
    src = CHARTS.read_text(encoding="utf-8")
    assert "d['flow'][-12:]" in src, "柱状图窗口应为最近 12 个交易日"
    assert "最近 12 个交易日净申赎柱状图" in src, "函数文档未同步窗口说明"


def test_preview_has_only_three_text_dates():
    """真实预览：矩阵只列最近 3 个交易日（短日期），页头完整日期不算明细。
    预览为本地 dry-run 审核产物、不入库，CI 无此文件时跳过（源码断言仍覆盖）。"""
    if not PREVIEW.exists():
        pytest.skip("日报预览为本地审核产物，CI 环境不生成")
    html = PREVIEW.read_text(encoding="utf-8")
    dates = []
    for d in re.findall(r"20\d\d-\d\d-\d\d", html):
        if d not in dates:
            dates.append(d)
    # 2024-01-01 是页脚分位起点说明，不是矩阵日期
    detail_dates = [d for d in dates if d != "2024-01-01"]
    assert len(detail_dates) == 3, \
        "矩阵应只列最近 3 个交易日，实际 %s" % detail_dates
    assert "净申赎速览 · 近 3 个交易日" in html
    assert "（最新）" in html, "矩阵首行应标注最新交易日"


def test_flow_chart_really_draws_twelve_bars():
    """行为验证：用真实数据绘制，三组图必须各 12 根柱（不是只改字符串）。"""
    if not DATA.exists():
        return  # CI 无数据时跳过，静态守卫仍生效
    sys.path.insert(0, str(ROOT / "backend" / "scripts" / "rebuild"))
    import json
    import mail_charts

    data = json.loads(DATA.read_text(encoding="utf-8"))
    original = mail_charts._save
    mail_charts._save = lambda fig, name: fig  # 不写文件，只拿图对象
    try:
        fig = mail_charts.flow_chart(data, ("hs300", "sse50", "chinext"))
    finally:
        mail_charts._save = original
    axes = [ax for ax in fig.axes if ax.patches]
    assert len(axes) == 3, "应有三组柱状图，实际 %d" % len(axes)
    for ax in axes:
        assert len(ax.patches) == 12, \
            "每组应绘制 12 根柱，实际 %d" % len(ax.patches)
        labels = [t.get_text() for t in ax.get_xticklabels()]
        assert len(labels) == 12 and labels[0] < labels[-1], \
            "x 轴应为按时间正序的 12 个交易日"


def test_source_data_still_has_fifteen_days():
    """底层数据不能被误改：Excel / APP / selftest 仍依赖 15 日窗口。"""
    if not DATA.exists():
        return
    import json
    data = json.loads(DATA.read_text(encoding="utf-8"))
    lens = {k: len(v.get("flow", [])) for k, v in data.items() if isinstance(v, dict)}
    assert set(lens.values()) == {15}, \
        "源数据应保持 15 个交易日，实际 %s" % lens
