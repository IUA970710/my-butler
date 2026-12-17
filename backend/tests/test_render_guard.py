"""L2 产物渲染守卫：用真实浏览器内核加载真实产物，钉死四个用户问题。

为什么需要这一层（事故根因）：
  旧守卫只扫"源码里有没有字符串"，产物缺失/过期也判绿（if not exists: continue）。
  用户看的是"产物在真机 WebView 里的渲染"，两者没有因果链，导致 40/40 全绿但
  真机横滑/首帧纯文字/骑行窗口 13:30 全在。

本测试加载 backend/data/reports/ 下的真实 HTML，断言：
  A 横滑：scrollWidth <= innerWidth（ETF/天气/机票），钉死 ETF 横滑 7px；
  B 首帧：DOMContentLoaded 时 #summary 已含核心数值（不依赖 JS innerHTML），钉死首帧闪烁；
  C 首帧主题：body 背景为方案2 #14191D，杜绝白闪；
  D 窗口一致：weather_plan.json 的 ride.best.start == weather.html headline 窗口起点，
    钉死"改了算法但产物还是 13:30"。

A46 合并：原 9 项测试各自 new browser（7 次 chromium 启动 ≈14 秒）。
改为 module 级 browser + 每份报告只加载一次，三项检查同页完成 → 3 项 ≈4 秒。

[GUARD-REMOVED 2026-11-29 A46]
删了什么：test_weather_window_not_stale_1330（只锁 13:00 的陈旧窗口守卫）
为什么：只钉死单一时刻，被 D 项 weather_plan.json 与 weather.html headline 的通用比对完全覆盖
谁覆盖：本文件 D 项窗口一致性检查（ride.best.start == headline 起点）
自验：python tools/audit_selfcheck.py --pattern 'not_stale_1330' --glob '*.py' → 仅本注释留痕，无残留断言
"""
import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.p1  # A46 守卫分层

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / 'backend' / 'data' / 'reports'


@pytest.fixture(scope='module')
def browser():
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    b = pw.chromium.launch(headless=True)
    yield b
    b.close()
    pw.stop()


@pytest.mark.parametrize('name', ['weather', 'etf', 'flight'])
def test_report_first_frame_and_layout(name, browser):
    """每份报告只开一页：首帧主题/核心数值 + 布局稳定性一次跑完。"""
    path = REPORTS / (name + '.html')
    assert path.exists(), '产物缺失必须 fail（旧守卫在这里 continue 导致漏检）'
    page = browser.new_page(viewport={'width': 390, 'height': 844})
    try:
        # DOMContentLoaded：首帧主题必须已是方案2深色，不许 onPageFinished 后注入
        page.goto(path.as_uri(), wait_until='domcontentloaded')
        bg = page.evaluate('getComputedStyle(document.body).backgroundColor')
        assert bg in ('rgb(20, 25, 29)', 'rgb(30, 36, 41)'), \
            '%s 首帧背景不是方案2深色: %s' % (name, bg)

        # ETF 首帧：#summary 必须服务端渲染核心数值，不靠 JS innerHTML
        if name == 'etf':
            text = page.evaluate("document.getElementById('summary')?.innerText || ''")
            assert '沪深300' in text, '首帧缺沪深300标的标签（又退回 JS 填充）'
            assert '分位' in text, '首帧缺历史分位核心数据（三个日期都要有）'
            assert '2026-' in text, '首帧缺交易日'
            assert re.search(r'\d+\.\d+', text), '首帧缺净申赎数值'

        # load 完成 + 图表布局稳定后检查横向溢出
        page.wait_for_load_state('load')
        page.wait_for_timeout(400)
        sw = page.evaluate('document.documentElement.scrollWidth')
        iw = page.evaluate('window.innerWidth')
        assert sw <= iw + 1, '%s 横向溢出 %dpx（scrollWidth=%d innerWidth=%d）' % (
            name, sw - iw, sw, iw)
    finally:
        page.close()


def test_weather_headline_matches_plan_window():
    """weather.html headline 必须与 weather_plan.json 的 ride 结论一致：
    ride.ok=true → 有「HH:MM–HH:MM 最适合骑行」且起点等于 ride.best.start；
    ride.ok=false → 报告须给出「多雨或风况差」类风险文案，且不得出现伪造骑行窗口。
    2026-12-08 15:11 云端 plan 因降雨把 ok 置 false，旧守卫硬编码「必有窗口」误报红。"""
    plan = json.loads((REPORTS / 'weather_plan.json').read_text(encoding='utf-8'))
    html = (REPORTS / 'weather.html').read_text(encoding='utf-8')
    ride = plan['ride']
    m = re.search(r'(\d{1,2}):(\d{2})[–-]\d{1,2}:\d{2}\s*最适合骑行', html)
    if ride.get('ok'):
        assert m, 'ride.ok=true 但 weather.html 找不到 headline 骑行窗口（文案结构变了？）'
        headline_start = int(m.group(1)) + int(m.group(2)) / 60.0
        start = ride['best']['start']
        assert abs(headline_start - start) < 0.01, \
            '报告窗口 %.2f 与 plan %.2f 不一致（改了算法但产物没重算）' % (headline_start, start)
    else:
        assert not m, 'ride.ok=false 但报告仍给出「最适合骑行」窗口（数据不同步）'
        assert ride.get('reason') in html, \
            'ride.ok=false 但报告未呈现原因文案 %r' % ride.get('reason')
