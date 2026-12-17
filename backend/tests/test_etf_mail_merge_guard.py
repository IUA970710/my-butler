"""ETF 邮件合封守卫（2026-11-26）。

用户要求：异动不再单独发一封邮件，提示放进日报同一封，节省邮箱空间。
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "backend" / "scripts" / "rebuild" / "send_report.py"
PREVIEW = ROOT / "backend" / "scripts" / "output" / "mail_preview" / "daily.html"


def _src():
    return SRC.read_text(encoding="utf-8")


def test_no_separate_alert_mail():
    """不得再单独发异动邮件，也不得生成独立异动预览。"""
    src = _src()
    assert "build_alert_html" not in src, "独立异动邮件构造函数应删除"
    assert "异动提醒已发送" not in src, "仍有独立异动发信路径"
    assert "alert.html" not in src, "不应再生成独立异动预览文件"
    # main 里只应有一处 send 调用
    body = src[src.index("def main("):]
    assert body.count("send(cfg,") == 1, "每天只发一封邮件（日报含异动提示）"


def test_alert_is_inside_daily_body_and_subject():
    """异动必须进日报正文 alertbox，主题带标记便于识别。"""
    src = _src()
    assert "异动提示（分位" in src, "日报正文缺少异动提示区"
    assert "含 %d 项异动" in src, "主题未标注异动，用户无法一眼识别"
    assert "alert_html" in src, "日报正文应插入 alert_html 区块"


def test_dry_run_preview_has_alert_no_second_file():
    """本地预览：日报含异动提示，且不再有独立异动预览文件。
    预览是本地 dry-run 产物、不入库，CI 无此文件时跳过（源码断言仍覆盖）。"""
    if not PREVIEW.exists():
        pytest.skip("日报预览为本地审核产物，CI 环境不生成")
    html = PREVIEW.read_text(encoding="utf-8")
    assert "异动提示" in html, "预览日报缺少异动提示（预览与发信须同源）"
    assert not (PREVIEW.parent / "alert.html").exists(), "仍残留独立异动预览文件"
