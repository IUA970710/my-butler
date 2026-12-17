"""ETF 日报 3×3 速览矩阵守卫（2026-11-26，L-06）。

用户拍板：邮件端把「最新交易日」与「最近 3 日」两屏信息合成一屏，
删除 ETF成交额 / 指数成交额（用户不关心）。矩阵为 3 日期 × 3 指数，
每日期一行标题（colspan=3）+ 一行 3 格，右下角不再留空。

移动端可读下限：数值 20px、标签/日期 14px、分位 12px（mailkit H4 >=12px）。
（旧版 18/13px 的表述已过时，以本文件断言与 tokens.md 的 L-06 定稿为准。）
所有字号/对齐/底色必须 inline：邮件客户端会剥离 <style>，且模板全局 CSS
有 th,td{text-align:right}，不 inline center 就会预览/邮件两端不一致。
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "backend" / "scripts" / "rebuild" / "send_report.py"
PREVIEW = ROOT / "backend" / "scripts" / "output" / "mail_preview" / "daily.html"


def _matrix_src():
    src = SRC.read_text(encoding="utf-8")
    i = src.index("def _compact_matrix")
    body = src[i:src.index("\ndef ", i + 10)]
    return re.sub(r'"""[\s\S]*?"""', '', body)


def _inline_styles(body):
    return "".join(re.findall(r"'([^']*)'", body))


def test_matrix_fonts_meet_mobile_minimum():
    """数值 20px、日期标题 14px、标签 14px、分位 12px，均不低于 12px 下限。"""
    code = _inline_styles(_matrix_src())
    sizes = [int(x) for x in re.findall(r"font-size:(\d+)px", code)]
    for need in (20, 14, 12):
        assert need in sizes, "缺少 %dpx 字号，实际 %s" % (need, sizes)
    assert min(sizes) >= 12, "邮件端出现低于 12px 的不可读字号"
    assert "font-weight:500" in code, "数值/日期字重须降到 500，避免字体过锐利"


def test_matrix_cells_centered_inline_both_ends_consistent():
    """每格必须 inline text-align:center，杜绝预览左右分叉/邮件端全贴左。"""
    code = _inline_styles(_matrix_src())
    assert code.count("text-align:center") >= 4, (
        "日期标题/标签/数值/分位须内联居中，实际 %d 处"
        % code.count("text-align:center"))
    assert "text-align:right" not in code and 'align="right"' not in code


def test_matrix_is_three_columns_not_two_column_spread():
    """3 列矩阵：每格 33% 宽、日期行 colspan=3；禁止旧 50% 两列或 44% 标签列。"""
    body = _matrix_src()
    assert 'width="33%' in body, "矩阵每格须 33% 宽（单行 3 格）"
    assert 'colspan="3"' in body, "日期标题须跨 3 列，避免第 4 个 td 触发 H1 门禁"
    assert 'width="50%' not in body and 'width="44%"' not in body


def test_matrix_drops_turnover_columns():
    """用户明确不关心的两个成交额字段不得再出现在矩阵源码。"""
    body = _matrix_src()
    assert "ETF成交额" not in body, "ETF成交额应按用户要求移除"
    assert "指数成交额" not in body, "指数成交额应按用户要求移除"


def test_matrix_uses_inline_style_only():
    """邮件客户端剥离 style 标签、不支持 CSS grid：只能 inline style + table。"""
    body = _matrix_src()
    assert "<style" not in body and "display:grid" not in body
    code = _inline_styles(body)
    assert "font-size:" in code and "background:" in code


def test_preview_has_three_by_three_matrix():
    """真实预览：3 个短日期标题 + 3×3 数值，且无成交额字样。

    日期不可硬编码：每个交易日重跑预览都会自然前滚，写死某三天会让守卫
    在"链路完全正常"时假阳性失败（2026-11-27 实发验证踩过）。
    只断言「至少 3 个日期且最近 3 个连续（覆盖周末/节假日最多 4 天）」。
    """
    from datetime import date

    if not PREVIEW.exists():
        pytest.skip("日报预览为本地审核产物，CI 环境不生成")
    html = PREVIEW.read_text(encoding="utf-8")
    assert "净申赎速览 · 近 3 个交易日（亿元）" in html
    dates = sorted(set(re.findall(r"20\d{2}-\d{2}-\d{2}", html)))
    assert len(dates) >= 3, "矩阵日期不足 3 个，实际 %s" % dates
    recent = [date.fromisoformat(x) for x in dates[-3:]]
    assert 0 < (recent[-1] - recent[0]).days <= 4, (
        "近 3 个日期不连续（应覆盖周末/节假日，最多隔 4 天）：%s" % dates)
    assert "ETF成交额" not in html and "指数成交额" not in html
    assert html.count("text-align:center") >= 12, "矩阵格数不足，预览可能未重新生成"
    assert html.count("分位 ") >= 9, "三个日期都须标历史分位（用户反馈不能只标最新日）"
