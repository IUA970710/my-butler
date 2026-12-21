# -*- coding: utf-8 -*-
"""未来窗口文案守卫：窗口后不得附裸百分比（用户 12-21 反馈看不懂）。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "weather" / "weather_report_html.py").read_text(encoding="utf-8")


def test_no_bare_percent_suffix_in_future_window():
    """未来几天表格的窗口形如 08:30–10:00，不得再拼 ·2% 这种裸百分比。"""
    assert 'win += f"·{best[5][\'pop\']:.0f}%"' not in SRC, "裸百分比附加逻辑已删除，禁止回潮"
    assert "win = f\"{fmt(best[1])}–{fmt(best[2])}\" if ok else \"不宜\"" in SRC, "窗口只保留时段"


def test_risk_still_explained_in_plain_language():
    """删裸百分比不能删掉风险说明：骑行卡仍须用文字说明降水概率。"""
    assert "pop_text(risk)" in SRC, "骑行窗口仍须有文字版降水概率说明"
    assert "降水概率 {risk['pop']:.0f}%" in SRC or "降水概率 {risk[\"pop\"]:.0f}%" in SRC, \
        "文字版概率须保留（如'降水概率 2%'）"
