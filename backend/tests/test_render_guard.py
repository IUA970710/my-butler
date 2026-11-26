"""L2 产物渲染守卫：用真实浏览器内核加载真实产物，钉死四个用户问题。

为什么需要这一层（事故根因）：
  旧守卫只扫"源码里有没有字符串"，产物缺失/过期也判绿（if not exists: continue）。
  用户看的是"产物在真机 WebView 里的渲染"，两者没有因果链，导致 40/40 全绿但
  真机横滑/首帧纯文字/骑行窗口 13:30 全在。

本测试加载 backend/data/reports/ 下的真实 HTML，断言：
  A 横滑：scrollWidth <= innerWidth（ETF/天气/机票），钉死 ETF 横滑 7px；
  B 首帧：DOMContentLoaded 时 #summary 已含核心数值（不依赖 JS innerHTML），钉死首帧闪烁；
  C 首帧主题：body 背景为方案2 #14191D，钉死白闪；
  D 窗口一致：weather_plan.json 的 ride.best.start == weather.html headline 窗口起点，
    钉死"改了算法但产物还是 13:30"。
"""
import json
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / 'backend' / 'data' / 'reports'


def _browser():
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    return pw, pw.chromium.launch(headless=True)


@pytest.mark.parametrize('name', ['weather', 'etf', 'flight'])
def test_no_horizontal_overflow(name):
    """三份报告在 390px 手机宽度下不得横向溢出（钉死 ETF 横滑 7px）。"""
    path = REPORTS / (name + '.html')
    assert path.exists(), '产物缺失必须 fail（旧守卫在这里 continue 导致漏检）'
    pw, browser = _browser()
    try:
        page = browser.new_page(viewport={'width': 390, 'height': 844})
        page.goto(path.as_uri(), wait_until='load')
        page.wait_for_timeout(400)  # 等图表 canvas 布局稳定
        sw = page.evaluate('document.documentElement.scrollWidth')
        iw = page.evaluate('window.innerWidth')
        assert sw <= iw + 1, '%s 横向溢出 %dpx（scrollWidth=%d innerWidth=%d）' % (
            name, sw - iw, sw, iw)
    finally:
        browser.close()
        pw.stop()


def test_etf_first_frame_has_core_values():
    """DOMContentLoaded 时 #summary 已含核心数值，不能靠 JS 事后 innerHTML 填充。"""
    path = REPORTS / 'etf.html'
    assert path.exists()
    pw, browser = _browser()
    try:
        page = browser.new_page(viewport={'width': 390, 'height': 844})
        page.goto(path.as_uri(), wait_until='domcontentloaded')  # 不等 load/JS 执行完
        text = page.evaluate("document.getElementById('summary')?.innerText || ''")
        assert '沪深300' in text, '首帧缺沪深300标的标签（又退回 JS 填充）'
        assert '分位' in text, '首帧缺历史分位核心数据（L-06：三个日期都要有）'
        assert '2026-' in text, '首帧缺交易日'
        assert re.search(r'\d+\.\d+', text), '首帧缺净申赎数值'
    finally:
        browser.close()
        pw.stop()


@pytest.mark.parametrize('name', ['weather', 'etf', 'flight'])
def test_first_frame_dark_background(name):
    """首帧 body 必须是方案2深色 #14191D，杜绝白闪（不是 onPageFinished 后注入）。"""
    path = REPORTS / (name + '.html')
    assert path.exists()
    pw, browser = _browser()
    try:
        page = browser.new_page(viewport={'width': 390, 'height': 844})
        page.goto(path.as_uri(), wait_until='domcontentloaded')
        bg = page.evaluate('getComputedStyle(document.body).backgroundColor')
        assert bg in ('rgb(20, 25, 29)', 'rgb(30, 36, 41)'), \
            '%s 首帧背景不是方案2深色: %s' % (name, bg)
    finally:
        browser.close()
        pw.stop()


def test_weather_headline_matches_plan_window():
    """weather.html 今日 headline 骑行窗口起点必须等于 weather_plan.json 的 ride.best.start。"""
    plan = json.loads((REPORTS / 'weather_plan.json').read_text(encoding='utf-8'))
    start = plan['ride']['best']['start']
    html = (REPORTS / 'weather.html').read_text(encoding='utf-8')
    # headline 形如 "15:00–16:30 最适合骑行"
    m = re.search(r'(\d{1,2}):(\d{2})[–-]\d{1,2}:\d{2}\s*最适合骑行', html)
    assert m, 'weather.html 找不到 headline 骑行窗口（文案结构变了？）'
    headline_start = int(m.group(1)) + int(m.group(2)) / 60.0
    assert abs(headline_start - start) < 0.01, \
        '报告窗口 %.2f 与 plan %.2f 不一致（改了算法但产物没重算）' % (headline_start, start)


def test_weather_window_not_stale_1330():
    """钉死用户报的具体症状：今日 headline 不能还是旧的 13:00–14:30。"""
    html = (REPORTS / 'weather.html').read_text(encoding='utf-8')
    m = re.search(r'(\d{1,2}:\d{2})[–-]\d{1,2}:\d{2}\s*最适合骑行', html)
    assert m, '找不到今日骑行窗口 headline'
    assert m.group(1) != '13:00', '今日 headline 仍是旧窗口 13:00–14:30（产物没重算）'
