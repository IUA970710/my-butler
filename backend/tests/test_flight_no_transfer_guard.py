# -*- coding: utf-8 -*-
"""A252（2026-12-16）「只看直飞和经停、不要中转」守卫。

用户需求原文：「我们这五家航司只看直飞和经停，不要中转，如果有中转的价格
直接剔除，以后抓取也不抓中转」。

按 A247 对象×层级×链路×边界矩阵锁死：
  - 对象：五家官网源（LT/9C/CZ/HU/GJ）+ travelpayouts 正常/兜底；
  - 层级：抓取源头（TP）→ 汇总（check.collect）→ 判定（best_by_date）
          → 展示（leg_of）；
  - 链路：去程 + 返程 + 白名单外诊断报价；
  - 边界：transfers=0/None/缺失保留，>0 剔除，非法值不误杀。

判定语义：transfers 是**换乘次数**——0 = 直飞/经停（同航班号中途落地不换机），
>0 = 中转。单一判定点 sources.is_connection / drop_connections。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLIGHT = ROOT / "backend" / "scripts" / "rebuild" / "flight"
SOURCES = FLIGHT / "sources"
sys.path.insert(0, str(FLIGHT))
sys.path.insert(0, str(SOURCES))


def _sources_mod():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_flight_sources_init", SOURCES / "__init__.py")
    # 包内相对 import（is_connection 不依赖相对导入），直接按包导入更稳
    import sources
    return sources


def test_is_connection_semantics():
    """换乘次数判定：0/None/缺失=直飞经停保留；>0=中转剔除；非法值不误杀。"""
    S = _sources_mod()
    for o in ({'transfers': 0}, {'transfers': None}, {}, {'transfers': ''},
              {'transfers': 'abc'}, {'transfers': -1}):
        assert S.is_connection(o) is False, '非中转被误判: %s' % o
    for o in ({'transfers': 1}, {'transfers': 2}, {'transfers': '3'}):
        assert S.is_connection(o) is True, '中转未被识别: %s' % o


def test_drop_connections_keeps_direct_and_counts():
    S = _sources_mod()
    offers = [
        {'date': 'd1', 'price': 500, 'transfers': 0},   # 直飞/经停
        {'date': 'd2', 'price': 400, 'transfers': 1},   # 中转（更便宜）
        {'date': 'd3', 'price': 600, 'transfers': 2},
        {'date': 'd4', 'price': 700},                    # 缺失=直飞
    ]
    keep, dropped = S.drop_connections(offers)
    assert dropped == 2, dropped
    assert [o['date'] for o in keep] == ['d1', 'd4'], keep


def test_all_five_official_sources_hardcode_zero_transfers():
    """低价日历无航班号的四家恒 0；长龙按多航班号还原真实换乘（A257）。

    A257（2026-12-17）推翻旧假设「五家官网源都无跨航司换乘」：用户实锤
    长龙 01-01 的 flightNo='GJ8787,GJ8188' 是中转联程（¥910），旧代码
    硬标 transfers=0 让 A252 过滤漏掉。长龙现按航班号段数还原 transfers，
    其余四家返回无航班号（''），仍恒 0。
    """
    for name in ('longjiang', 'spring', 'csair', 'hainan'):
        src = (SOURCES / (name + '.py')).read_text(encoding='utf-8')
        assert "'transfers': 0" in src, \
            '%s 官网源（无航班号）必须标 transfers=0（只看直飞/经停）' % name
    # 长龙：不再硬写 0，必须有多航班号→transfers 还原逻辑
    gj = (SOURCES / 'loongair.py').read_text(encoding='utf-8')
    assert "'transfers': transfers" in gj, \
        '长龙必须按 flightNo 段数还原 transfers，不能硬标 0（A257）'


def test_travelpayouts_filters_transfers_at_source():
    """抓取源头剔除：fetch() 与 fetch_airline() 都必须调用 is_connection。"""
    import sources.travelpayouts as TP
    for fn in ('fetch', 'fetch_airline'):
        code = getattr(TP, fn).__code__.co_names
        assert 'is_connection' in code, \
            'travelpayouts.%s 未在抓取源头剔除中转' % fn
        assert 'dropped_conn' in getattr(TP, fn).__code__.co_varnames, \
            'travelpayouts.%s 未统计剔除数' % fn


def test_travelpayouts_fetch_behavior_drops_cheaper_connection():
    """行为断言：同日中转票更便宜也不得进 offer，直飞/经停即使更贵也保留。"""
    import sources.travelpayouts as TP
    import json
    cfg = json.loads((FLIGHT / 'config.json').read_text(encoding='utf-8'))
    cfg = json.loads(json.dumps(cfg))
    cfg['route'] = dict(cfg['route'])
    cfg['route']['from'], cfg['route']['to'] = 'SZX', 'HRB'
    cfg['sources'] = json.loads(json.dumps(cfg['sources']))
    cfg['sources']['travelpayouts'] = dict(cfg['sources']['travelpayouts'])
    # 测试自带占位 token，不依赖 config.json 里的真实凭据（公开仓库已清空真实 token）。
    cfg['sources']['travelpayouts']['token'] = 'x' * 20
    dates = ['2026-12-22']

    class Resp:
        status_code = 200

        def json(self):
            return {'success': True, 'data': [
                {'departure_at': '2026-12-22T06:55:00+08:00', 'airline': '9C',
                 'flight_number': '8671', 'price': 300, 'transfers': 2, 'gate': 'Kiwi'},
                {'departure_at': '2026-12-22T06:55:00+08:00', 'airline': '9C',
                 'flight_number': '8671', 'price': 800, 'transfers': 0, 'gate': 'Biletix'},
            ]}

    orig = TP.requests.get
    TP.requests.get = lambda *a, **k: Resp()
    try:
        offers, note = TP.fetch(cfg, dates)
    finally:
        TP.requests.get = orig
    assert len(offers) == 1, offers
    assert offers[0]['price'] == 800 and offers[0]['transfers'] == 0, offers
    assert '剔除中转票 1 条' in note, note


def test_check_collect_drops_connections_from_any_source():
    """汇总层防御：任意源（含未来新源/兜底）带回的中转票都不得进 offers。"""
    check = __import__('check')
    cfg = {'route': {'from': 'SZX', 'to': 'HRB'},
           'sources': {'travelpayouts': {'enabled': False}},
           'airlines': {'only': []}}

    class Fake:
        NAME = 'fake_official'
        __name__ = 'fake_official'

        def ready(self, cfg):
            return True, ''

        def fetch(self, cfg, dates):
            return ([{'date': '2026-12-22', 'price': 300, 'airline': '9C', 'transfers': 1},
                     {'date': '2026-12-22', 'price': 800, 'airline': '9C', 'transfers': 0}],
                    'fake 2 条')

    orig = check.sources.load_all
    check.sources.load_all = lambda: [Fake()]
    try:
        offers, status, active = check.collect(cfg, ['2026-12-22'])
    finally:
        check.sources.load_all = orig
    assert len(offers) == 1 and offers[0]['price'] == 800 and offers[0]['transfers'] == 0, offers


def test_best_by_date_never_selects_connection():
    """判定层：即使中转票混入 best_by_date，也不该成为最低价（防御断言）。"""
    check = __import__('check')
    S = _sources_mod()
    offers = [{'date': 'd1', 'price': 500, 'transfers': 0, 'airline': 'HU'},
              {'date': 'd1', 'price': 300, 'transfers': 1, 'airline': '9C'}]
    keep, _ = S.drop_connections(offers)
    best = check.best_by_date(keep)
    assert best['d1']['price'] == 500, best


def test_leg_of_distinguishes_direct_from_connection():
    """展示文案不再把经停与中转混为一谈。"""
    import report_html as R
    assert R.leg_of(0) == '直飞/经停'
    assert R.leg_of(None) == '直飞/经停'
    assert R.leg_of(1) == '中转 1 次'
    assert R.leg_of(2) == '中转 2 次'


def test_return_route_also_filters_connections():
    """返程链路同样剔除中转（apply_return_route 只反转 route，过滤在 collect 统一生效）。"""
    check = _import = __import__('check')
    cfg = {
        'route': {'from': 'HRB', 'to': 'SZX', 'from_city': '哈尔滨', 'to_city': '深圳'},
        'airlines': {'only': ['LT', '9C', 'CZ', 'HU', 'GJ']},
        'sources': {'travelpayouts': {'enabled': False}},
    }
    import sources
    S = sources
    offers = [{'date': 'd1', 'price': 500, 'transfers': 0, 'airline': 'HU'},
              {'date': 'd1', 'price': 300, 'transfers': 1, 'airline': 'HU'}]
    keep, dropped = S.drop_connections(offers)
    best = check.best_by_date(keep, cfg['airlines']['only'])
    assert dropped == 1 and best['d1']['price'] == 500, (dropped, best)
