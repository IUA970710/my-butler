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


def test_headline_removed_no_duplicate_info():
    """用户 12-21 反馈：置顶一句话结论与下方三张建议卡重复，删掉。"""
    assert "head_line = headline(" not in SRC, "置顶结论调用已删除，禁止回潮"
    assert "{head_line}" not in SRC, "HTML 不得再渲染 head_line"
    assert "border-left:4px solid #0ea5e9" not in SRC, "置顶结论蓝色块已删除"


def test_points_card_removed_wind_moved_into_ride_card():
    """用户 12-21：现场要点整卡删除，风向/顺逆风并入骑行卡小字。"""
    assert 'points_html = ""' in SRC, "现场要点卡须置空，禁止回潮"
    assert '+ bullet("风向", wind_line, wind_sub)' not in SRC, "风向不得再单独成卡"
    assert 'ride_sub += f" · {wind_line}"' in SRC, "风向须并入骑行卡副文案"
    assert "wind_sub" in SRC and "ride_sub +=" in SRC, "顺逆风说明须随风向一起并入"


def test_footer_disclaimer_removed():
    """用户 12-21：底部数据来源说明整块删除，只留底部留白。"""
    assert "基准数据：广东应急气象" not in SRC, "底部说明已删除，禁止回潮"
    assert "每日 08:30 自动推送 · WorkBuddy" not in SRC, "底部推送署名已删除"
    assert '<tr><td style="height:26px;"></td></tr>' in SRC, "删说明后须保留底部留白"
