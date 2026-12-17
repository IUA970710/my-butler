# -*- coding: utf-8 -*-
"""A73 守卫（2026-12-01 用户拍板）：南航 405 韧性 + 降级横幅不可洗白。

事故：00:56 机票报告南航 12 个取样点全返回 HTTP 405，整源降级，横幅提示
「1/3 官网渠道不可用（南方航空）」。用户拍板两条：
  1. 加防护——405 重建会话重试 + 聚合源单航司兜底补位；
  2. 横幅必须保留——即便兜底补上了 CZ 报价，只要官网失败过，横幅照常显示。

本守卫锁四条回归：
  1. csair.is_transient_http_failure 正确识别 405/403/429 与非 JSON；
  2. csair.fetch 源码确有"重建整套 context（清 cookie）"逻辑，不是复用旧 headers；
  3. collect 兜底只加 offers、不改 status[官网渠道名]，且写独立 status 键；
  4. channel_health 只看官网源 status——兜底补数后横幅依然显示（核心）。

这些守卫全部是 P0 真逻辑/静态断言，不依赖 playwright 实际网络（慢且脆）。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLIGHT = ROOT / "backend" / "scripts" / "rebuild" / "flight"
CHECK_PY = FLIGHT / "check.py"
CSAIR_PY = FLIGHT / "sources" / "csair.py"
TP_PY = FLIGHT / "sources" / "travelpayouts.py"


def _import_check():
    sys.path.insert(0, str(FLIGHT))
    sys.path.insert(0, str(FLIGHT.parent / "guard"))
    import check
    return check


def _import_csair():
    sys.path.insert(0, str(FLIGHT / "sources"))
    import csair
    return csair


# ── 1. 405 识别 ──────────────────────────────────────────────────────────
def test_csair_detects_transient_waf_http_failures():
    csair = _import_csair()
    for status in (403, 405, 429):
        assert csair.is_transient_http_failure(status, '') is True, status
    assert csair.is_transient_http_failure(200, '<html>challenge</html>') is True
    assert csair.is_transient_http_failure(200, '  {"success":true}') is False
    assert csair.is_transient_http_failure(200, '{"data":[]}') is False


def test_csair_rebuilds_whole_context_not_reuses_cookie():
    """405 根因修复：必须重建 browser/context（新 cookie jar），不是复用旧 headers。"""
    src = CSAIR_PY.read_text(encoding="utf-8")
    assert 'MAX_CTX_REBUILD' in src, '缺少重建次数上限（防死循环）'
    assert 'def _open_ctx' in src, '缺少新建 context 的函数'
    assert 'b, ctx = _open_ctx(p)' in src, '重建时未新建整套 browser/context'
    assert 'b.close()' in src, '重建前未关闭旧 browser（cookie 没真正清掉）'
    # 旧逻辑"复用同一 ctx 重新 _warm" 的痕迹必须消失
    assert 'waf_retry' not in src, '仍在用旧的复用 cookie 重试逻辑'


# ── 2. 兜底只补位、不洗白横幅（核心）────────────────────────────────────
def test_fallback_does_not_whiten_degradation_banner():
    """用户拍板核心：南航官网失败 + 聚合兜底补上 CZ 报价 → 横幅仍必须显示。"""
    check = _import_check()
    cfg = {
        'sources': {
            'longjiang': {'enabled': True},
            'spring': {'enabled': True},
            'csair': {'enabled': True, 'fallback_airline': 'CZ'},
        }
    }
    # 官网 405 失败，但兜底已经把 CZ 报价补进 offers（模拟 collect 之后的状态）
    status = {
        'longjiang': '官网低价日历 59 天（59 条）',
        'spring': '官网低价日历 67 天（67 条）',
        'csair': '12-04 官网返回非 JSON（HTTP 405，重建 2 次仍失败）（0 条，20.0s）',
        'travelpayouts_fallback_cz': 'CZ 官网失败兜底：67 天（67 条，3.6s）',
    }
    online, offline = check.channel_health(cfg, status)
    assert {name for name, _ in offline} == {'南方航空'}, offline
    html = check.channel_health_html(cfg, status)
    assert '1/3' in html and '南方航空' in html, '兜底补数后横幅被洗白，用户将不知情'


def test_channel_offline_single_口径():
    """横幅与兜底共用同一掉线判定，杜绝两处关键词漂移。"""
    check = _import_check()
    assert check.channel_offline('未安装 playwright（可选渠道）') is True
    assert check.channel_offline('HTTP 405，重建 2 次仍失败') is True
    assert check.channel_offline('异常 TimeoutError') is True
    assert check.channel_offline('官网低价日历 67 天（67 条）') is False
    assert check.channel_offline('会话被拒，重建重试 1/2（67 条）') is False


def test_recovery_notes_never_trigger_offline_banner():
    """A251（2026-12-16）：重试后恢复的 note 残留触发词会让横幅误亮。

    实证：长龙首次"页面加载异常"→重建恢复成功（52 条），note 仍带"异常"，
    OFFLINE_MARKERS 命中 → 横幅误报"长龙航空不可用"+触发无谓兜底。
    穷举五家所有"重试中/重试后恢复"文案，断言一律不判掉线；真失败
    （耗尽"仍失败"/整源"异常"）仍必须判掉线，防止把真故障洗白。
    """
    check = _import_check()
    recovered = [
        '会话被拒，重建重试 1/2',              # csair / longjiang
        '临时拒绝，换新会话重试 1/2',           # spring / hainan
        '页面加载失败，重建重试 1/2',           # loongair（本条修复）
        '页面预热重建 1 次后恢复',              # longjiang 预热
        '重建 1 次后恢复',                      # longjiang / loongair
        '重试 1 次后恢复',                      # spring / hainan
        '重建 1 次后恢复；官网低价日历 52 天（52 条）',
    ]
    for note in recovered:
        assert check.channel_offline(note) is False, \
            '恢复文案不得误判掉线: %s' % note
    # 真失败仍须掉线（防止为了图绿把失败路径一起洗白）
    for note in ('长龙官网页面加载异常（重建 2/2 次仍失败）：TimeoutError',
                 '海南航空官网返回 HTTP 405，重建 2/2 次仍失败',
                 '异常 TimeoutError: xxx'):
        assert check.channel_offline(note) is True, \
            '真失败必须亮横幅: %s' % note


def test_collect_fallback_keeps_official_status_and_writes_independent_key():
    """兜底必须：①只加 offers ②不改 status[csair] ③写独立 status 键。"""
    check = _import_check()
    cfg = {
        'sources': {
            'longjiang': {'enabled': True},
            'spring': {'enabled': True},
            'csair': {'enabled': True, 'fallback_airline': 'CZ'},
            'travelpayouts': {'enabled': True, 'token': 'x' * 20},
        }
    }
    dates = ['2026-12-01', '2026-12-02']

    class FakeTP:
        NAME = 'travelpayouts'
        __name__ = 'travelpayouts'   # 真实模块有 __name__，mock 需对齐

        def ready(self, cfg):
            return True, ''

        def fetch_airline(self, cfg, ds, code):
            assert code == 'CZ'
            return [{'date': d, 'price': 700, 'airline': 'CZ'} for d in ds], '模拟兜底'

    class FakeCsair:
        NAME = 'csair'
        __name__ = 'csair'

        def ready(self, cfg):
            return True, ''

        def fetch(self, cfg, ds):
            return [], '官网返回非 JSON（HTTP 405，重建 2 次仍失败）'

    fake_sources = [FakeTP(), FakeCsair()]
    orig = check.sources.load_all
    try:
        check.sources.load_all = lambda: fake_sources
        offers, status, active = check.collect(cfg, dates)
    finally:
        check.sources.load_all = orig

    assert 'HTTP 405' in status['csair'], '官网失败状态被兜底洗白'
    assert check.channel_offline(status['csair']) is True
    assert 'travelpayouts_fallback_cz' in status, '兜底结果未写独立 status 键'
    assert all(o['source'] == 'travelpayouts_fallback' and o['airline'] == 'CZ'
               for o in offers), offers
    # 兜底补数后，横幅判定依旧掉线
    online, offline = check.channel_health(cfg, status)
    assert {n for n, _ in offline} == {'南方航空'}, offline


# ── 3. 结构约束 ──────────────────────────────────────────────────────────
def test_travelpayouts_has_single_airline_fetch():
    """聚合源必须有绕过「每日白名单最低」屏蔽的单航司抓取函数。"""
    src = TP_PY.read_text(encoding="utf-8")
    assert 'def fetch_airline' in src, '缺少单航司兜底抓取函数'
    assert 'gate' in src and '聚合兜底' in src, '兜底报价未标注来源，用户无法分辨'


def test_configs_enable_fallback():
    """A73 只锁南航；A240（2026-12-15 春秋 HTTP 502 未补发事故）推广到三家。
    本地与模板配置都必须为三家官网航司配齐 fallback_airline，杜绝同类漏配。"""
    import json
    expected = {'csair': 'CZ', 'spring': '9C', 'longjiang': 'LT',
                'hainan': 'HU', 'loongair': 'GJ'}
    for path in (FLIGHT / 'config.json', FLIGHT / 'config.template.json'):
        cfg = json.loads(path.read_text(encoding='utf-8'))
        for name, code in expected.items():
            assert cfg['sources'][name].get('fallback_airline') == code, (path.name, name)


def test_fallback_covers_all_three_official_airlines():
    """A240 同类推广验证：三家官网掉线各自触发对应航司兜底，且横幅不被洗白。

    A73 事故只给被点名的南航配兜底，春秋/龙江漏配 → 12-15 春秋 HTTP 502 掉线
    却没补发。本测试把 A73 的整套验证（只补 offers / 不改官网 status / 独立
    status 键 / 横幅照常）套到三家每一类，防止再次单点修。"""
    import json
    check = _import_check()
    # 渠道名 → (兜底航司码, 真实掉线状态串)
    cases = {
        'csair': ('CZ', '官网返回非 JSON（HTTP 405，重建 2 次仍失败）'),
        'spring': ('9C', '临时拒绝，换新会话重试 1/2；春秋官网接口 HTTP 502'),
        'longjiang': ('LT', '未安装 playwright（可选渠道）'),
        'hainan': ('HU', '海南航空官网返回 HTTP 429，重建 2/2 次仍失败'),
        'loongair': ('GJ', '长龙航空官网返回 HTTP 403，重建 2/2 次仍失败'),
    }
    # ① 三家掉线串都必须被统一口径识别（否则兜底不会触发）
    for name, (_code, note) in cases.items():
        assert check.channel_offline(note) is True, name
    # ② 本地 + 模板配置三家都配齐
    for path in (FLIGHT / 'config.json', FLIGHT / 'config.template.json'):
        cfg = json.loads(path.read_text(encoding='utf-8'))
        for name, (code, _note) in cases.items():
            assert cfg['sources'][name].get('fallback_airline') == code, (path.name, name)

    dates = ['2026-12-15', '2026-12-16']

    class FakeTP:
        NAME = 'travelpayouts'
        __name__ = 'travelpayouts'

        def ready(self, cfg):
            return True, ''

        def fetch(self, cfg, ds):
            return [], '聚合源'

        def fetch_airline(self, cfg, ds, code):
            assert code in ('CZ', '9C', 'LT', 'HU', 'GJ'), code
            return [{'date': d, 'price': 700, 'airline': code} for d in ds], '模拟兜底'

    for offline_name, (code, note) in cases.items():
        fake_sources = [FakeTP()]
        for sname in ('csair', 'spring', 'longjiang', 'hainan', 'loongair'):
            is_off = (sname == offline_name)

            class FakeOfficial:
                NAME = sname
                __name__ = sname

                def ready(self, cfg):
                    return True, ''

                def fetch(self, cfg, ds, _n=note, _o=is_off):
                    if _o:
                        return [], _n
                    return [{'date': d, 'price': 999, 'airline': ''} for d in ds], '官网低价日历'

            fake_sources.append(FakeOfficial())

        cfg = {'sources': {
            'csair': {'enabled': True, 'fallback_airline': 'CZ'},
            'spring': {'enabled': True, 'fallback_airline': '9C'},
            'longjiang': {'enabled': True, 'fallback_airline': 'LT'},
            'hainan': {'enabled': True, 'fallback_airline': 'HU'},
            'loongair': {'enabled': True, 'fallback_airline': 'GJ'},
            'travelpayouts': {'enabled': True, 'token': 'x' * 20},
        }}
        orig = check.sources.load_all
        try:
            check.sources.load_all = lambda fs=fake_sources: fs
            offers, status, active = check.collect(cfg, dates)
        finally:
            check.sources.load_all = orig

        # ③ 官网失败状态未被兜底洗白
        assert check.channel_offline(status[offline_name]) is True, offline_name
        # ④ 兜底写独立 status 键
        key = 'travelpayouts_fallback_%s' % code.lower()
        assert key in status, (offline_name, key, list(status))
        # ⑤ 兜底报价按对应航司补进池（不串码）
        fb = [o for o in offers if o['source'] == 'travelpayouts_fallback']
        assert fb and all(o['airline'] == code for o in fb), (offline_name, fb)
        # ⑥ 横幅照常显示：恰好一家掉线，且不是兜底键
        online, offline = check.channel_health(cfg, status)
        assert len(offline) == 1 and offline[0][0], (offline_name, offline)


def test_report_channel_banner_still_rendered():
    """报告两条分支（有/无报价）都必须渲染渠道横幅——A50 不被 A73 破坏。"""
    # 拆分后横幅函数与两条调用分支都在 report_html.py，拼接后统一断言。
    src = CHECK_PY.read_text(encoding="utf-8") \
        + (CHECK_PY.parent / "report_html.py").read_text(encoding="utf-8")
    assert src.count('channel_health_html(cfg, status)') >= 2
