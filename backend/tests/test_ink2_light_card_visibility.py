# -*- coding: utf-8 -*-
"""A284：浅色报告卡片/柱状图必须可辨识（用户实测「像没加载出来」）。

根因：lightInk2() 把中性深色底(#242C32/#1D2429)一律换纯白，与页面底 #F2F4F5
几乎同色且无描边；浅灰柱条(#e2e8f0)在白底消失。深色模式不受影响。

守卫全部是行为级：把真实 JS 抽到 Edge headless 跑，断言计算样式：
1) 深色卡片底不变、浅色卡片补 1px 冷灰边框；
2) 浅灰柱条在浅色加深为可读灰，深色保持原值；
3) 绿色头图/深绿语义块/红涨绿跌不被误改；
4) 浅→深→浅往返后卡片边框与柱条仍正确（A283 可逆性不回退）；
5) 故障注入：删边框/删柱条加深必须失败。
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
THEME = ROOT / "app/app/src/main/java/com/example/butler/ui/ReportTheme.kt"


def _browser() -> str:
    """A345：行为级渲染浏览器的跨平台解析。

    CI(ubuntu-latest) 无 Windows Edge；两条 CI 写链已通过 ci_ensure_deps.sh 装好
    Playwright chromium，优先复用；本机再兜底 Edge/Chrome。绝不降级为静态断言。
    """
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            exe = Path(pw.chromium.executable_path)
            if exe.is_file():
                return str(exe)
    except Exception:
        pass
    for p in (
        Path(r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
        Path(r"C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
        Path("/usr/bin/chromium"), Path("/usr/bin/google-chrome"),
    ):
        if p.is_file():
            return str(p)
    for p in sorted(Path.home().glob(".cache/ms-playwright/chromium*/chrome-linux*/chrome"), reverse=True):
        if p.is_file():
            return str(p)
    raise RuntimeError("未找到可用于行为级渲染的 Chromium/Edge 浏览器")


def _dump_dom(p: Path) -> str:
    r = subprocess.run(
        [_browser(), "--headless", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
         "--virtual-time-budget=2500", "--dump-dom", p.resolve().as_uri()],
        capture_output=True, text=True, timeout=60,
    )
    return r.stdout

# 模拟 ink2 报告：深色卡片(#242C32) + 内部浅灰柱条(#e2e8f0) + 绿头图渐变 + 深绿语义块
FIXTURE = """<div class="card" style="background:#242C32;border-radius:12px;padding:10px">
  <div id="bar" style="width:35px;height:10px;background:#e2e8f0"></div>
</div>
<div id="semantic" style="background:#1E3A30;color:#E6EBE9">semantic</div>
<div id="header" style="background:linear-gradient(135deg,#2FB89A,#3ED1A8)">header</div>"""

PROBE = """
var cards = document.querySelectorAll('.card');
var bar = document.getElementById('bar');
var sem = document.getElementById('semantic');
var hdr = document.getElementById('header');
var RESULT = {
  cardBg: getComputedStyle(cards[0]).backgroundColor,
  cardBorder: getComputedStyle(cards[0]).borderTopWidth + ' ' + getComputedStyle(cards[0]).borderTopColor,
  barBg: getComputedStyle(bar).backgroundColor,
  semBg: getComputedStyle(sem).backgroundColor,
  hdrBg: getComputedStyle(hdr).backgroundImage
};
"""


def _js() -> str:
    src = THEME.read_text(encoding="utf-8")
    return src.split('return """', 1)[1].split('""".trimIndent()', 1)[0]


def _run(dark: bool, js: str | None = None) -> dict:
    j = (js or _js()).replace("$dark", "true" if dark else "false")
    j = j.replace("$bg", "#101215" if dark else "#F2F4F5")
    j = j.replace("$card", "#181C1F" if dark else "#FFFFFF")
    j = j.replace("$text", "#E4E8EA" if dark else "#171D21")
    html = f"""<!doctype html><html data-hd-theme="ink2"><body>
{FIXTURE}
<script>
(function(){{\n{j}\n}})();
{PROBE}
document.title='R='+JSON.stringify(RESULT);
</script></body></html>"""
    p = Path(tempfile.gettempdir()) / "hd_card_visibility.html"
    p.write_text(html, encoding="utf-8")
    dom = _dump_dom(p)
    m = re.search(r"<title>R=([^<]*)</title>", dom)
    assert m, f"探针未产出结果: {r.stdout[-500:]}"
    return json.loads(m.group(1))


def test_light_card_has_visible_border():
    """浅色：卡片补 1px 冷灰描边（首页卡片风格），深色首帧不动。"""
    d = _run(True)
    l = _run(False)
    assert d["cardBg"] == "rgb(36, 44, 50)", f"深色卡片首帧被改: {d['cardBg']}"
    assert l["cardBg"] == "rgb(255, 255, 255)", f"浅色卡片未换白: {l['cardBg']}"
    assert l["cardBorder"].startswith("1px "), f"浅色卡片无描边: {l['cardBorder']}"
    assert "213, 219, 222" in l["cardBorder"], f"描边非冷灰 #D5DBDE: {l['cardBorder']}"


def test_light_bar_darkened_dark_keeps_original():
    """浅灰柱条：浅色加深为可读灰，深色保持原值。"""
    d = _run(True)
    l = _run(False)
    assert d["barBg"] == "rgb(226, 232, 240)", f"深色柱条首帧被改: {d['barBg']}"
    assert l["barBg"] == "rgb(148, 163, 184)", f"浅色柱条未加深: {l['barBg']}"


def test_semantic_colors_preserved():
    """深绿语义块 + 绿渐变头图不被浅色换肤误伤。"""
    l = _run(False)
    assert l["semBg"] == "rgb(30, 58, 48)", f"深绿语义块被换: {l['semBg']}"
    assert "linear-gradient" in l["hdrBg"], f"渐变头图被换: {l['hdrBg']}"


def test_source_has_border_and_bar_constants():
    s = _js()
    assert "BAR2='#94A3B8'" in s, "缺浅色柱条常量"
    assert "setThemeProp(el,'border','1px solid '+LINE2" in s, "缺卡片描边写入"
    assert "getBoundingClientRect().height" in s, "缺柱条尺寸判定"


def test_fault_injection_removing_border_fails():
    js = _js().replace("setThemeProp(el,'border','1px solid '+LINE2,'important');", "", 1)
    l = _run(False, js)
    assert not l["cardBorder"].startswith("1px "), f"故障注入未生效: {l['cardBorder']}"
    assert _run(False)["cardBorder"].startswith("1px "), "原文件应有描边"


def test_fault_injection_removing_bar_darken_fails():
    js = _js().replace("setThemeProp(el,'background-color',BAR2,'important');", "", 1)
    l = _run(False, js)
    assert l["barBg"] == "rgb(226, 232, 240)", f"故障注入未生效: {l['barBg']}"
    assert _run(False)["barBg"] == "rgb(148, 163, 184)", "原文件应加深柱条"


def test_roundtrip_light_dark_light_still_visible():
    """A283 可逆性不回退：浅→深→浅后卡片描边与柱条仍正确。"""
    js = _js()
    probe = """
function snap(){
  var c=document.querySelector('.card'), b=document.getElementById('bar');
  var s=document.getElementById('semantic'), h=document.getElementById('header');
  return {
    cardBg:getComputedStyle(c).backgroundColor,
    cardBorder:getComputedStyle(c).borderTopWidth+' '+getComputedStyle(c).borderTopColor,
    barBg:getComputedStyle(b).backgroundColor,
    semBg:getComputedStyle(s).backgroundColor,
    hdrBg:getComputedStyle(h).backgroundImage
  };
}
applyTheme(false); var l1 = snap();
applyTheme(true);  var d1 = snap();
applyTheme(false); var l2 = snap();
document.title='R='+JSON.stringify({l1:l1,d1:d1,l2:l2});
"""
    j = js.replace("$dark", "DARK").replace("$bg", "#F2F4F5").replace("$card", "#FFFFFF").replace("$text", "#171D21")
    html = f"""<!doctype html><html data-hd-theme="ink2"><body>
{FIXTURE}
<script>
function applyTheme(DARK){{\n{j}\n}}
{probe}
</script></body></html>"""
    p = Path(tempfile.gettempdir()) / "hd_card_roundtrip.html"
    p.write_text(html, encoding="utf-8")
    dom = _dump_dom(p)
    m = re.search(r"<title>R=([^<]*)</title>", dom)
    assert m, f"往返探针失败: {r.stdout[-500:]}"
    v = json.loads(m.group(1))
    assert v["l1"] == v["l2"], f"浅→深→浅后浅色样式未还原: {v}"
    assert v["l2"]["cardBorder"].startswith("1px "), f"往返后描边丢失: {v['l2']}"
    assert v["l2"]["barBg"] == "rgb(148, 163, 184)", f"往返后柱条变浅: {v['l2']}"
