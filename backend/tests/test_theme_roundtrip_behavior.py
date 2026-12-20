# -*- coding: utf-8 -*-
"""A283：主题切换必须双向可逆——修浅色不得破坏深色首帧。

事故：v130 的 lightInk2() 用 inline !important 把 ink2 报告改成浅色；
切回深色时旧逻辑走 `if(DARK) return`，浅色样式残留 → 深色模式天气/ETF/机票
三页仍整片浅色（用户实测反馈「修B破坏A，命令禁止」）。

本守卫不是源码文本断言，而是把 ReportTheme.script() 的真实 JS 抽出来，
在 Edge headless 里跑「浅→深」「深→浅→深」往返，直接断言计算样式：
1) ink2 报告：浅色改造生效，切回深色后 body/数值标签精确恢复后端首帧；
2) 多次往返幂等（切主题不叠加残留）；
3) 非 ink2 finance 变量：浅色覆盖生效，切回深色恢复首帧变量；
4) 故障注入：删 restoreThemeProps() 调用、或把 setThemeProp 改回裸 setProperty，
   往返断言必须失败——证明守卫真的能抓住回归，不是恒真。
"""
import json
import re
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
THEME = ROOT / "app/app/src/main/java/com/example/butler/ui/ReportTheme.kt"
EDGE = Path(r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")

# 后端 finalize 注入的 ink2 深色首帧（与报告 HTML 一致）
INK2_BG = "rgb(20, 25, 29)"
INK2_FG = "rgb(230, 235, 233)"
LIGHT_BG = "rgb(242, 244, 245)"
LIGHT_FG = "rgb(23, 29, 33)"


def _js(mutate=None) -> str:
    s = THEME.read_text(encoding="utf-8")
    js = s.split('return """', 1)[1].split('""".trimIndent()', 1)[0]
    if mutate:
        js = mutate(js)
    return js.replace("$dark", "dark").replace("$bg", "#F2F4F5").replace(
        "$card", "#FFFFFF").replace("$text", "#171D21")


def _run(js: str, body_extra: str, probe: str, theme: str = "ink2", html_style: str = "") -> dict:
    html = f"""<!doctype html><html data-hd-theme="{theme}" style="{html_style}"><head><style>
body{{background:#14191D;color:#E6EBE9;margin:0}}
#shell{{background:#14191D;padding:20px}}
#num{{color:#E6EBE9}}
</style></head><body style="background:#14191D;color:#E6EBE9">
<div id="shell" style="background:#14191D"><b id="num" style="color:#E6EBE9">123</b></div>
{body_extra}
<script>
function applyTheme(dark){{
{js}
}}
function snap(){{
  var b=getComputedStyle(document.body), n=getComputedStyle(document.getElementById('num'));
  var r=document.documentElement;
  return {{bg:b.backgroundColor, fg:b.color, num:n.color,
           txt:r.style.getPropertyValue('--txt').trim(), up:r.style.getPropertyValue('--up').trim()}};
}}
try {{
{probe}
document.body.setAttribute('data-result', JSON.stringify(RESULT));
}} catch(e) {{
document.body.setAttribute('data-result', JSON.stringify({{error: String(e)}}));
}}
</script></body></html>"""
    with tempfile.TemporaryDirectory(prefix="hd-theme-") as td:
        d = Path(td)
        page = d / "probe.html"
        page.write_text(html, encoding="utf-8")
        if not EDGE.exists():
            pytest.skip("Edge headless 不可用")
        out = subprocess.run(
            [str(EDGE), "--headless", "--disable-gpu", "--no-sandbox",
             f"--user-data-dir={d / 'profile'}", "--virtual-time-budget=3000",
             "--dump-dom", page.as_uri()],
            capture_output=True, text=True, timeout=60,
        ).stdout
    m = re.search(r'data-result="([^"]+)"', out)
    assert m, f"主题探针未产出结果（JS 执行失败）: {out[-800:]}"
    return json.loads(m.group(1).replace("&quot;", '"'))


INK2_HTML = ""  # ink2 报告无需额外节点
# finance.html 首帧把深色变量定义在 html 上（脚本正是读 documentElement.style）
FINANCE_STYLE = "--txt:#E4E8EA;--acc:#C4D0D9;--up:#FF6B6B;--down:#3ED1A8;--warn:#D4B45A"


def test_ink2_light_to_dark_restores_first_frame():
    """浅色改造必须生效，切回深色必须精确恢复后端首帧（修B不破坏A）。"""
    probe = """
applyTheme(false); var light = snap();
applyTheme(true);  var dark = snap();
var RESULT = {light: light, dark: dark};
"""
    r = _run(_js(), INK2_HTML, probe)
    assert r["light"]["bg"] == LIGHT_BG, f"浅色改造未生效: {r['light']}"
    assert r["light"]["num"] == LIGHT_FG, f"浅色数值标签未换肤: {r['light']}"
    assert r["dark"]["bg"] == INK2_BG, f"切回深色背景被浅色污染: {r['dark']}"
    assert r["dark"]["fg"] == INK2_FG, f"切回深色正文被浅色污染: {r['dark']}"
    assert r["dark"]["num"] == INK2_FG, f"切回深色数值被浅色污染: {r['dark']}"


def test_ink2_multiple_roundtrips_are_idempotent():
    """反复切主题不得叠加残留。"""
    probe = """
applyTheme(false); applyTheme(true); applyTheme(false); applyTheme(true);
var RESULT = {dark: snap()};
"""
    r = _run(_js(), INK2_HTML, probe)
    assert r["dark"]["bg"] == INK2_BG
    assert r["dark"]["fg"] == INK2_FG
    assert r["dark"]["num"] == INK2_FG


def test_finance_vars_restore_on_dark():
    """同类：非 ink2 finance 变量浅色覆盖后，深色必须恢复首帧。"""
    probe = """
applyTheme(false); var light = snap();
applyTheme(true);  var dark = snap();
var RESULT = {light: light, dark: dark};
"""
    r = _run(_js(), "", probe, theme="finance", html_style=FINANCE_STYLE)
    assert r["light"]["txt"] == "#171D21", f"finance 浅色未覆盖: {r['light']}"
    assert r["light"]["up"] == "#C0392B", f"finance 红涨浅色未覆盖: {r['light']}"
    assert r["dark"]["txt"] == "#E4E8EA", f"finance 深色变量被浅色污染: {r['dark']}"
    assert r["dark"]["up"] == "#FF6B6B", f"finance 红涨深色变量被污染: {r['dark']}"


def test_fault_injection_removing_restore_breaks_roundtrip():
    """故障注入：删掉 restoreThemeProps() 调用，往返断言必须失败。"""
    def mutate(js: str) -> str:
        return js.replace("  restoreThemeProps();\n", "", 1)

    probe = """
applyTheme(false); applyTheme(true);
var RESULT = {dark: snap()};
"""
    r = _run(_js(mutate), INK2_HTML, probe)
    assert r["dark"]["bg"] != INK2_BG, "故障注入未生效：删恢复后深色仍正确，守卫恒真"


def test_fault_injection_using_plain_setproperty_breaks_roundtrip():
    """故障注入：主题写入改回裸 setProperty（不记原值），深色不能恢复。"""
    def mutate(js: str) -> str:
        return js.replace("el.style.setProperty(prop, val, prio || '');",
                          "el.style.setProperty(prop, val, prio || ''); /* no orig */", 1).replace(
            "if(!Object.prototype.hasOwnProperty.call(bag, prop)){", "if(false){", 1)

    probe = """
applyTheme(false); applyTheme(true);
var RESULT = {dark: snap()};
"""
    r = _run(_js(mutate), INK2_HTML, probe)
    assert r["dark"]["bg"] != INK2_BG, "故障注入未生效：不记原值仍恢复，守卫恒真"
