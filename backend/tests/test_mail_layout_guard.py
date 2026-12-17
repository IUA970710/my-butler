# -*- coding: utf-8 -*-
"""邮件排版 P0 守卫：禁止再次出现"建议卡文字堆左侧、右侧空白"。

2026-11-26 事故：用户连续两天反馈天气邮件建议卡右侧大片空白。
根因有两层：
  1) 模板把三张卡做成 <td width="33.33%"> 三等分并排，手机窄屏挤在左侧；
  2) 昨天"修复"只往 <style> 里加 grid 两栏 —— 但 QQ 邮箱/微信会剥离 <style>，
     邮件端从未生效。真正的修复必须是模板 inline style + table 布局。
本守卫确保任何模板都不许再用三等分 td 堆建议卡，也不许依赖 <style> 做排版。
"""
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
_MODULES = ("build_report.py", "weather_report_html.py", "weather_data.py", "window_score.py")


def _read(p):
    """2026-12-01 拆模块后，源码断言须同时看主文件与全部子模块（断言本身不变）。"""
    if p == 'build':
        return "\n".join(
            open(os.path.join(ROOT, 'backend', 'scripts', 'weather', n), encoding='utf-8').read()
            for n in _MODULES)
    with open(p, encoding='utf-8') as f:
        return f.read()


def _strip_comments(s):
    """去掉 docstring/注释文字，避免守卫被说明文字里的示例字符串误伤。"""
    return re.sub(r'"""[\s\S]*?"""', '', s)


def test_weather_card_no_thirds_td():
    """天气建议卡禁止再用 33.33% 三等分 td（窄屏必然堆左侧、右侧空）。"""
    s = _strip_comments(_read('build'))
    assert 'width="33.33%"' not in s, (
        'P0: 建议卡不得用三等分 td；手机窄屏会把图标/标题挤在左侧 1/3，右侧大片空白')


def test_weather_card_inline_two_columns():
    """建议卡必须用 inline style 的两栏 table，邮件客户端才保留。"""
    s = _read('build')
    assert 'role="presentation"' in s
    assert '<td width="62"' in s, 'P0: 建议卡缺固定宽度的图标列（L 版定稿 62）'
    assert 'position:absolute;right:14px;top:10px;' in s, \
        'P0: 徽章须绝对定位到卡片右上角（A171，取代旧垂直居中/text-align:right）'
    assert 'word-break:break-word' in s, 'P0: 说明文字需可换行铺满，不能溢出'


def test_card_renders_as_rows():
    """三张卡必须逐行拼装（各自 <tr>），而不是同一 <tr> 里并排。"""
    s = _strip_comments(_read('build'))
    card_fn = s[s.index('def card('):s.index('def wind_chill_offset(')]
    assert card_fn.strip().startswith('def card(')
    assert "'<tr><td" in card_fn, 'P0: card() 必须返回独占一行的 <tr>'
    # 调用处不应再出现把三张 card 塞进同一个 <tr> 的写法
    assert '<tr>\n      {card(' not in s, 'P0: 三张建议卡不得塞进同一个 <tr>'


def test_mailer_uses_inline_not_style_tag():
    """邮件端排版不得依赖 <style> 标签（客户端会剥离）。"""
    s = _strip_comments(_read('build'))
    # 建议卡函数体内不允许出现 <style> 或 grid（邮件客户端不支持）
    card_fn = s[s.index('def card('):s.index('def wind_chill_offset(')]
    assert '<style' not in card_fn, 'P0: 建议卡不得依赖 <style>，邮件客户端会剥离'
    assert 'display:grid' not in card_fn, 'P0: 邮件排版不得用 CSS grid'
