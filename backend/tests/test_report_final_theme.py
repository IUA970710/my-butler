"""报告落地终版守卫：防止"报告首帧白闪/白边/隐形字"回归。

背景（2026-11-26）：三份报告落地到 reports/ 供 APP WebView 读取时，
若写的是原始浅色邮件模板、靠 APP 端 JS 事后换肤，首帧必然白闪。
闭环约束：报告落地前必须经 report_theme.finalize() 处理，使 HTML 自身
即方案2深墨青绿（inline 换色 + 排版 CSS + 标记），APP inject 见到标记
后跳过整体换肤，只做红涨绿跌着色。
"""
import importlib.util
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "backend" / "scripts" / "shared"
REPORTS = ROOT / "backend" / "data" / "reports"


def _load_report_theme():
    spec = importlib.util.spec_from_file_location("report_theme", SHARED / "report_theme.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_finalize_produces_dark_first_frame():
    """finalize 后首帧即深色：body 背景写成方案2色，不依赖 JS。"""
    rt = _load_report_theme()
    raw = "<html><head></head><body style='background:#eef2f7;color:#1f2a37'>x</body></html>"
    out = rt.finalize(raw)
    assert rt.MARKER in out, "缺少主题标记，APP inject 会重复换肤"
    assert 'id="hd-app-theme"' in out, "缺少首帧排版 CSS"
    assert "#14191D" in out, "首帧背景未写入方案2深墨青绿"
    assert "#eef2f7" not in out.lower(), "浅色背景残留会导致白闪"


def test_finalize_is_idempotent():
    """重复 finalize 不重复注入样式/标记。"""
    rt = _load_report_theme()
    raw = "<html><head></head><body>x</body></html>"
    once = rt.finalize(raw)
    twice = rt.finalize(once)
    assert twice == once, "finalize 非幂等，重复注入会撑大报告"


def test_finalize_handles_fragment_without_html_tag():
    """机票等邮件片段无 <html> 根标签时也要打标记。"""
    rt = _load_report_theme()
    out = rt.finalize("<div style='background:#ffffff'>x</div>")
    assert rt.MARKER in out, "片段缺少标记包裹"


def test_landed_reports_are_finalized():
    """已落地的三份报告必须是方案2终版（防有人直接写原始浅色模板）。"""
    rt = _load_report_theme()
    for name in ("weather", "etf", "flight"):
        p = REPORTS / f"{name}.html"
        if not p.exists():
            continue
        s = p.read_text(encoding="utf-8")
        assert rt.MARKER in s, f"{name}.html 未经 finalize，APP 加载会白闪"
        assert 'id="hd-app-theme"' in s, f"{name}.html 缺少首帧排版 CSS"


def test_ink_theme_registered_and_default():
    """mailkit 必须注册方案2 ink 主题并设为默认，邮件/APP 配色同源。"""
    import sys
    guard = ROOT / "backend" / "scripts" / "rebuild" / "guard"
    sys.path.insert(0, str(guard))
    import mailkit
    assert "ink" in mailkit.THEMES, "缺少方案2 ink 主题"
    assert mailkit.DEFAULT_THEME == "ink", "默认主题应为方案2"
    t = mailkit.THEMES["ink"]
    assert t["bg_page"] == "#14191D" and t["accent2"], "ink 色板不完整"
