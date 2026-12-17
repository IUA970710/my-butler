# -*- coding: utf-8 -*-
"""防复发设计库守卫（2026-12-09 用户要求固化）。

锁定四件事：
1. ANTI_REGRESSION.md 存在且四条铁律齐全、被 WORKFLOW/硬约束清单引用；
2. A161 两处居中的 CSS 单一源与两份定稿一致（实况条框内居中、更新时间上下居中）；
3. 报告预览脚本量的是正确锚点（卡片顶而非含 spacer），且带居中断言；
4. 预览脚本仍不碰 CI/出包链路（与 quick_preview_guard 呼应）。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _read(rel: str) -> str:
    p = ROOT / rel
    assert p.exists(), f"缺少文件 {rel}"
    return p.read_text(encoding="utf-8")


def test_anti_regression_doc_exists_and_referenced():
    ar = _read("docs/design-system/ANTI_REGRESSION.md")
    for key in ("铁律 1", "铁律 2", "铁律 3", "铁律 4",
                "假预览", "CI", "出预览就只出预览", "居中", "几何"):
        assert key in ar, f"ANTI_REGRESSION.md 缺关键条目 {key}"
    wf = _read("docs/design-system/WORKFLOW.md")
    hard = _read("docs/需求硬约束清单.md")
    assert "ANTI_REGRESSION.md" in wf, "WORKFLOW.md 未引用防复发铁律"
    assert "ANTI_REGRESSION.md" in hard, "需求硬约束清单未引用防复发铁律"


def test_a161_centered_css_single_source_and_two_outputs():
    theme = _read("backend/scripts/shared/report_theme.py")
    assert "body>div#hd-live-strip{margin-top:14px!important;padding:22px 14px 22px!important;}" in theme, \
        "实况条框内上下居中 CSS 漂移（应 padding 上22/下22）"
    assert "body>div#hd-stamp{padding:6.5px 14px 6.5px!important;}" in theme, \
        "更新时间须按【绿线↔墨绿卡片顶】居中：上下各 6.5px 保持总高不变，只把字形上移"
    assert 'body>table[data-hd-report="weather"]{padding-top:2px!important;}' in theme, \
        "外层 table padding-top 保持 2（居中对齐已由 #hd-stamp 的 13px 承担）"
    for rel in ("backend/data/reports/weather.html",
                "app/app/src/main/assets/reports/weather.html"):
        html = _read(rel)
        assert "padding:22px 14px 22px!important" in html, f"{rel} 实况条居中未同步"
        assert "padding-top:2px!important" in html, f"{rel} 更新时间居中未同步"


def test_report_preview_uses_real_anchors_and_centered_asserts():
    q = _read("tools/quick_report_preview.py")
    assert 'table[data-hd-report="weather"] table' in q, \
        "下边界应取【墨绿色工作区上边缘】即内层卡片 table 顶，不是亮绿头图 td"
    assert "range.selectNodeContents(stamp)" in q, "更新时间须用 Range 定位文字行盒"
    assert "stripInkTop" in q and "stripInkBottom" in q, "缺实况条框内居中度量"
    assert "stampGapUp" in q and "stampGapDown" in q, "缺更新时间上下间隙度量"
    assert "actualBoundingBoxAscent" in q and "fontBoundingBoxAscent" in q, \
        "更新时间须量字形墨迹；只量 Range 行盒会假绿、肉眼仍偏下（A162）"
    assert "assert abs(float(m[\"stripInkTop\"]) - float(m[\"stripInkBottom\"]))" in q, \
        "缺实况条居中断言"
    assert "assert abs(float(m[\"stampGapUp\"]) - float(m[\"stampGapDown\"]))" in q, \
        "缺更新时间居中断言"


def test_quick_preview_still_avoids_ci_and_build():
    q = _read("tools/quick_preview.py")
    cmd_start = q.find("cmd = ")
    cmd = q[cmd_start:] if cmd_start >= 0 else q
    for forbidden in ("ci_build", "git_atomic_push", "dispatch", "publish_gitee", "assembleDebug"):
        assert forbidden not in cmd, f"quick_preview 不得触发 {forbidden}"
