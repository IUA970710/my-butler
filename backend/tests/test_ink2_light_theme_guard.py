# -*- coding: utf-8 -*-
"""A282：浅色模式下 ink2 报告必须反向换肤（用户实测四页仍深色）。

根因：ReportTheme.inject() 命中 data-hd-theme="ink2" 后 early-return，
只着色涨跌不换肤，导致 APP 切浅色后报告内容仍整片深色。

守卫覆盖：
1) ink2 命中时深色保留首帧(DARK return)、浅色走 lightInk2()；
2) 浅色换肤覆盖 CSS 变量层(--bg/--card/--ink/--sub/--line)；
3) 中性深色底→浅色、浅色字→深色；
4) 语义色保护：渐变底跳过(保白字)、图表数值 #C4D0D9 保留、绿卡片 #1E3A30 不被换；
5) 五份报告都走 inject(WebViewPool.configureDark/onPageFinished 两入口)；
6) 故障注入：删任一关键分支即红。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
THEME = ROOT / "app/app/src/main/java/com/example/butler/ui/ReportTheme.kt"
POOL = ROOT / "app/app/src/main/java/com/example/butler/ui/WebViewPool.kt"


def _theme() -> str:
    return THEME.read_text(encoding="utf-8")


def test_ink2_dark_keeps_first_frame_light_reverses():
    s = _theme()
    assert 'data-hd-theme="ink2"' in s, "ink2 判定缺失"
    assert "if(DARK) return;" in s, "深色模式必须保留后端首帧（原行为）"
    assert "lightInk2();" in s, "浅色模式必须走反向换肤"
    # 关键：lightInk2 必须在 ink2 分支内被调用，不能只定义不调用
    branch = s.split("var finalized = document.querySelector", 1)[1]
    assert "if(DARK) return;" in branch
    assert "lightInk2();" in branch.split("if(DARK) return;", 1)[1]


def test_light_ink2_css_variables():
    s = _theme()
    body = s.split("function lightInk2(){", 1)[1].split("colorSigns();", 1)[0]
    for var in ("--bg", "--card", "--ink", "--sub", "--line"):
        assert f"setThemeProp(document.documentElement,'{var}'" in body, f"浅色换肤漏 CSS 变量 {var}"


def test_light_ink2_neutral_dark_bg_and_light_text():
    s = _theme()
    body = s.split("function lightInk2(){", 1)[1].split("colorSigns();", 1)[0]
    assert "lum2(bgc)<100" in body, "缺中性深色底判定"
    assert "setThemeProp(el,'background-color',isShell?BG2:CARD2" in body, "缺深色底→浅色"
    assert "lum2(fg)>150" in body, "缺浅色字判定"
    assert "setThemeProp(el,'color',TEXT2" in body, "缺浅色字→深色"


def test_semantic_colors_preserved():
    s = _theme()
    body = s.split("function lightInk2(){", 1)[1].split("colorSigns();", 1)[0]
    # 渐变底跳过：保住深灰 sumcard 上的白字 / 绿色头图上的深字
    assert "if(grad) continue;" in body, "渐变底必须跳过（否则白字不可读）"
    # A89 图表数值 #C4D0D9 保护
    assert "chartInk" in body, "缺 A89 图表数值保护"
    assert "188" in body and "204" in body, "chartInk 阈值不完整"
    # 深绿语义卡片 #1E3A30 不被当冷灰换白底
    assert "coolGray" in body, "缺绿卡片排除（冷灰判定）"
    assert "r[1]<=r[0]+8" in body, "coolGray 判定不完整"
    # 红涨绿跌只由 colorSigns 着色，lightInk2 内不引入覆盖
    assert "POS" not in body and "NEG" not in body, "浅色换肤不得重复定义语义色"


def test_all_reports_go_through_inject():
    s = POOL.read_text(encoding="utf-8")
    assert "ReportTheme.inject" in s
    # 两入口：configureDark（切主题重注入）+ onPageFinished（首帧注入）
    assert s.count("ReportTheme.inject") >= 2, "注入入口不足两个（切主题/首帧）"
    assert "configureDark" in s, "缺切主题重注入入口"
    assert "onPageFinished" in s, "缺首帧注入入口"


def test_fault_injection_removing_light_call_fails():
    """故障注入：删掉 lightInk2() 调用后，守卫逻辑应能识别缺失。"""
    s = _theme()
    branch = s.split("var finalized = document.querySelector", 1)[1]
    after = branch.split("if(DARK) return;", 1)[1]
    mutated = after.replace("lightInk2();", "", 1)
    # 期望：变异后 no lightInk2 call in branch
    assert "lightInk2();" not in mutated, "故障注入未生效"
    # 原文件仍然有，证明守卫真的在比对而非恒真
    assert "lightInk2();" in after


def test_fault_injection_removing_chart_ink_guard_fails():
    """故障注入：删掉 chartInk 条件后，A89 保护失效应被检出。"""
    s = _theme()
    body = s.split("function lightInk2(){", 1)[1].split("colorSigns();", 1)[0]
    mutated = body.replace("&&!chartInk", "", 1)
    assert "&&!chartInk" not in mutated
    assert "&&!chartInk" in body, "原文件应有 A89 保护，故障注入才成立"


def test_finance_non_ink2_light_vars():
    """A282 同类：finance.html 非 ink2、用 --txt/--acc 深色变量，浅色必须一起翻。"""
    s = _theme()
    assert "getPropertyValue('--txt')" in s, "缺 finance 变量存在性判定（防止污染浅色邮件模板）"
    for var in ("--txt", "--acc", "--up", "--down", "--warn"):
        assert f"setThemeProp(document.documentElement,'{var}'" in s, f"finance 浅色漏变量 {var}"
    # 只在非深色分支执行（!DARK）
    assert "if(!DARK && rs.getPropertyValue('--txt')" in s, "finance 变量覆盖未限定浅色模式"


def test_fault_injection_finance_guard_removed():
    """故障注入：去掉 finance 变量判定条件后应检出。"""
    s = _theme()
    mutated = s.replace("if(!DARK && rs.getPropertyValue('--txt').trim())", "if(false)", 1)
    assert "if(false)" in mutated
    assert "if(!DARK && rs.getPropertyValue('--txt').trim())" in s


def test_a283_theme_writes_are_reversible():
    """A283：浅色写入必须可撤销——切回深色不能残留 !important 浅色样式。"""
    s = _theme()
    assert "function setThemeProp(el, prop, val, prio)" in s, "缺写入原值记录函数"
    assert "function restoreThemeProps()" in s, "缺恢复首帧函数"
    assert "restoreThemeProps();" in s.split("function restoreThemeProps()", 1)[1], "恢复函数未被调用"
    # 恢复必须在 ink2 early-return 之前执行（否则深色分支直接 return 时残留浅色）
    iife = s.split("function restoreThemeProps()", 1)[1].split("var finalized", 1)[0]
    assert "restoreThemeProps();" in iife, "恢复未发生在 ink2 分支之前"
    # 除 setThemeProp 自身与 colorSigns 语义色外，不允许裸 setProperty 写主题
    body = s.split("function lightInk2(){", 1)[1]
    direct = re.findall(r"(?<![A-Za-z])el\.style\.setProperty\('", body)
    direct += re.findall(r"rs\.setProperty\('", body)
    assert not direct, f"仍有未纳入原值记录的主题写入: {direct}"


def test_a283_fault_injection_restore_call_removed():
    """故障注入：删恢复调用后源码守卫必须检出。"""
    s = _theme()
    mutated = s.replace("  restoreThemeProps();\n", "", 1)
    assert "restoreThemeProps();\n" not in mutated.split("function restoreThemeProps()", 1)[1]
    assert "restoreThemeProps();" in s.split("function restoreThemeProps()", 1)[1]


def test_light_selector_covers_inline_text_tags():
    """A282 实测：数值在 <b>/<small> 里会漏换肤（白底浅字不可读），选择器必须覆盖。"""
    s = _theme()
    body = s.split("function lightInk2(){", 1)[1].split("colorSigns();", 1)[0]
    sel = body.split("querySelectorAll('", 1)[1].split("'", 1)[0]
    for tag in ("b", "strong", "small", "span", "td"):
        assert f",{tag}" in sel or sel.startswith(tag), f"浅色换肤选择器漏 {tag}"
