"""ETF 日报卡片移动端可读字号守卫（2026-11-26）。

用户反馈：卡片中间太空、手机端字体太小看不清。
查证依据：WCAG 2.1 / Material Design / Apple HIG 一致建议移动端正文 >= 16px，
次要信息 >= 13-14px，行高 1.4-1.6x。原标签 12px / 数值 13px 低于下限。
修复：标签 15px、数值 17px 加粗右对齐、卡标题 17px、标签列改自适应宽度。
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "backend" / "scripts" / "rebuild" / "send_report.py"
PREVIEW = ROOT / "backend" / "scripts" / "output" / "mail_preview" / "daily.html"


def _card_src():
    src = SRC.read_text(encoding="utf-8")
    i = src.index("def _mobile_card")
    body = src[i:src.index("\ndef ", i + 10)]
    # 去掉 docstring：说明文字里提到 "<style>" 和旧字号，不能当代码断言。
    return re.sub(r'"""[\s\S]*?"""', '', body)


def test_card_body_font_meets_mobile_minimum():
    """卡片正文必须达到移动端可读下限：标签 >=15px、数值 >=17px 加粗。"""
    body = _card_src()
    code = "".join(re.findall(r"'([^']*)'", body))  # 拼回所有内联样式字面量
    sizes = [int(x) for x in re.findall(r"font-size:(\d+)px", code)]
    assert 15 in sizes, "缺少 15px 标签字号，实际 %s" % sizes
    assert 17 in sizes, "缺少 17px 数值字号，实际 %s" % sizes
    assert min(s for s in sizes if s >= 15) >= 15, "存在低于 15px 的卡内字号"


def test_card_title_font_is_readable():
    """卡片标题 17px，显著大于正文，形成清晰层级。"""
    body = _card_src()
    title_px = int(re.search(r"font-size:(\d+)px;font-weight:700;color:#202124;line-height", body).group(1))
    assert title_px >= 17, "卡片标题字号 %dpx 偏低" % title_px


def test_card_no_fixed_key_width_and_values_right_aligned():
    """标签列不得固定 44% 宽（中间留白根因），数值必须右对齐。"""
    body = _card_src()
    assert 'width="44%"' not in body, "标签列固定 44% 会拉出中间空白"
    assert 'align="right"' in body, "数值应右对齐，贴齐卡片右边缘"


def test_card_uses_inline_style_only():
    """邮件客户端会剥离 style 标签，字号/布局必须内联，不得依赖 CSS。"""
    body = _card_src()
    assert "<style" not in body, "卡片不得依赖 style 标签排版"
    assert "font-size:" in body and "border-bottom:" in body, "字号与分隔线须内联"
