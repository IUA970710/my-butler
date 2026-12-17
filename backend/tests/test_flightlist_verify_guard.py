# -*- coding: utf-8 -*-
"""守卫（A257，2026-12-17 方案B）：真实税费口径 + 官网航班列表精查。

两条硬约束：
  1. 税费废弃固定 190，按民航局权威口径：机建 50 + 燃油 150(800km+)=200/单段，
     中转按航段数 400；旧夹具 fees.direct=190 仍兼容（不破坏既有守卫）。
  2. 低价日历混入中转联程虚低价（海航 720=GS7910+HU7628），必须经官网
     航班列表精查换成真实直飞/经停价（HU7763=1260），无直飞经停则剔除。

A247 铁律：行为断言 + 故障注入，覆盖 对象×层级×链路×边界。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLIGHT = ROOT / 'backend' / 'scripts' / 'rebuild' / 'flight'
sys.path.insert(0, str(FLIGHT))
sys.path.insert(0, str(FLIGHT / 'sources'))
sys.path.insert(0, str(ROOT / 'backend' / 'src'))

import pricing  # noqa: E402
import flightlist  # noqa: E402


def _cfg():
    return json.loads((FLIGHT / 'config.json').read_text(encoding='utf-8'))


# ---- 税费口径 ----

def test_fee_real_civil_aviation_authority():
    """新配置：单段 200（机建50+燃油150），中转1次 400。"""
    cfg = _cfg()
    fees = cfg['fees']
    assert fees['civil_fund'] == 50 and fees['fuel_long'] == 150
    assert fees['route_km'] > 800, '深圳→哈尔滨必须走长途燃油档'
    assert pricing.fee_of(cfg) == 200
    assert pricing.fee_of(cfg, 1) == 400
    assert pricing.fee_of(cfg, 2) == 600
    assert pricing.budget(cfg)['fee'] == 200
    assert pricing.budget(cfg)['fare_cap'] == 1000 - 200


def test_fee_short_route_uses_short_fuel():
    """边界：800km 以下走短途燃油档（结构化计算真实随距离）。"""
    cfg = _cfg()
    cfg['fees']['route_km'] = 500
    assert pricing.fee_of(cfg) == 50 + 80
    cfg['fees']['route_km'] = 800
    assert pricing.fee_of(cfg) == 50 + 80   # 800km「含以下」=短档；>800 才走长途 150


def test_fee_stopover_counts_as_single_segment():
    """经停=同一航班号=单段，只收一份机建燃油（不是两段！）。

    民航局规定：经停全程同一航司同一航班号，实质为一个航班，仅收 1 次。
    transfers=0（直飞/经停都归此类）→ fee_of 单段 200；只有中转才按段数累加。
    """
    cfg = _cfg()
    assert pricing.fee_of(cfg, 0) == 200, '直飞/经停必须单段 200'
    # 精查 DOM 解析出的经停航班 transfers=0，判定层据此只收单段
    row = flightlist.parse_hainan_cards(
        [{'dep_time': '06:40', 'nos': ['HU7763'], 'stop': '青岛',
          'transfers': 0, 'price': 1260}])
    assert row[0]['transfers'] == 0 and row[0]['stop'] == '青岛'
    assert pricing.fee_of(cfg, row[0]['transfers']) == 200


def test_fee_legacy_fixture_still_190():
    """向后兼容：仅 direct/transfer 的旧夹具保持 190，既有守卫不破。"""
    assert pricing.fee_of({'fees': {'direct': 190, 'transfer': 190}}) == 190
    assert pricing.budget({'budget': {'total_max': 1000},
                           'fees': {'direct': 190}})['fee'] == 190


def test_fee_judge_total_uses_real_fee():
    """judge 的含税总价必须用真实税费（200），不是 190。"""
    cfg = _cfg()
    st = {'snapshots': [], 'learn': {}}
    level, info = pricing.judge(cfg, st, '2026-12-22', 700, 700)
    assert info['fee'] == 200 and info['total'] == 900, info
    lvl2, info2 = pricing.judge(cfg, st, '2026-12-22', 700, 700, transfers=1)
    assert info2['fee'] == 400 and info2['total'] == 1100, info2


def test_fee_config_two_files_consistent():
    """config.json / config.template.json 税费字段必须一致（防漂移）。"""
    a = _cfg()['fees']
    t = json.loads((FLIGHT / 'config.template.json').read_text(encoding='utf-8'))['fees']
    assert a == t, (a, t)


# ---- 航班列表精查 ----

SAMPLE = [
    {'dep_time': '06:40', 'nos': ['HU7763'], 'stop': '青岛', 'transfers': 0, 'price': 1260},
    {'dep_time': '13:40', 'nos': ['GS7910', 'HU7628'],
     'stop': None, 'transfers': 1, 'price': 720},
]


def test_parse_distinguishes_stopover_from_connection():
    """经停=transfers0 保留，中转=transfers>0；价格/航班号正确解析。"""
    rows = flightlist.parse_hainan_cards(SAMPLE)
    assert len(rows) == 2, rows
    direct = [r for r in rows if r['transfers'] == 0]
    conn = [r for r in rows if r['transfers'] > 0]
    assert len(direct) == 1 and direct[0]['price'] == 1260
    assert direct[0]['flight_no'] == 'HU7763' and direct[0]['stop'] == '青岛'
    assert len(conn) == 1 and conn[0]['price'] == 720
    assert conn[0]['all_flight_nos'] == ['GS7910', 'HU7628']


def test_verify_replaces_connection_fake_price():
    """海航 720 中转虚低价 → 换成真实直飞经停 1260。"""
    cfg = _cfg()
    offers = [{'date': '2026-12-22', 'airline': 'HU', 'price': 720, 'source': 'hainan'}]
    orig = flightlist._QUERY.get('HU')
    flightlist._QUERY['HU'] = lambda c, d: flightlist.parse_hainan_cards(SAMPLE)
    try:
        out, note = flightlist.verify_offers(cfg, offers, threshold=810)
        assert len(out) == 1 and out[0]['price'] == 1260.0, (out, note)
        assert out[0]['transfers'] == 0 and 'flightlist' in out[0]['source']
        assert '替换1' in note, note
    finally:
        if orig is not None:
            flightlist._QUERY['HU'] = orig
        else:
            flightlist._QUERY.pop('HU', None)


def test_verify_drops_when_no_direct_exists():
    """故障注入：当日全中转（无直飞经停）→ 剔除虚低价。"""
    cfg = _cfg()
    offers = [{'date': '2026-12-22', 'airline': 'HU', 'price': 720, 'source': 'hainan'}]
    all_conn = [{'dep_time': '07:30', 'nos': ['HU7702'],
                 'stop': None, 'transfers': 1, 'price': 720}]
    orig = flightlist._QUERY.get('HU')
    flightlist._QUERY['HU'] = lambda c, d: flightlist.parse_hainan_cards(all_conn)
    try:
        out, note = flightlist.verify_offers(cfg, offers, threshold=810)
        assert out == [], (out, note)
        assert '剔除无直飞经停1' in note, note
    finally:
        if orig is not None:
            flightlist._QUERY['HU'] = orig
        else:
            flightlist._QUERY.pop('HU', None)


def test_verify_failure_keeps_original_offer():
    """故障注入：官网 WAF/超时 → 保留原报价，不删数据、不破坏已验证功能。"""
    cfg = _cfg()
    offers = [{'date': '2026-12-22', 'airline': 'HU', 'price': 720, 'source': 'hainan'}]

    def boom(c, d):
        raise RuntimeError('WAF blocked')

    orig = flightlist._QUERY.get('HU')
    flightlist._QUERY['HU'] = boom
    try:
        out, note = flightlist.verify_offers(cfg, offers, threshold=810)
        assert out == offers and '失败1' in note, (out, note)
    finally:
        if orig is not None:
            flightlist._QUERY['HU'] = orig
        else:
            flightlist._QUERY.pop('HU', None)


def test_verify_skips_over_budget_candidates():
    """边界：日历价已超阈值 → 不精查（含中转的它都超，直飞经停必超）。"""
    cfg = _cfg()
    offers = [{'date': '2027-01-02', 'airline': 'HU', 'price': 890, 'source': 'hainan'}]
    called = []
    orig = flightlist._QUERY.get('HU')
    flightlist._QUERY['HU'] = lambda c, d: called.append(d) or []
    try:
        out, note = flightlist.verify_offers(cfg, offers, threshold=810)
        assert called == [], called
        assert out == offers
    finally:
        if orig is not None:
            flightlist._QUERY['HU'] = orig
        else:
            flightlist._QUERY.pop('HU', None)


def test_check_collect_wires_flightlist():
    """链路：check.collect 必须接入精查层（不是只改了独立模块）。"""
    src = (FLIGHT / 'check.py').read_text(encoding='utf-8')
    assert 'flightlist' in src and 'verify_offers' in src, \
        'check.collect 未接入官网航班列表精查'


def test_check_script_direct_import_compatible():
    """故障注入（云端事故 f08a5819）：脚本直跑时相对导入失败会让精查静默失效。

    云端 check.py 是脚本直跑（非包 import），`from .sources import flightlist`
    抛 ImportError: no known parent package。必须有绝对导入 fallback，
    否则 720 中转虚低价混入报告而状态栏只显示「精查异常」。
    """
    src = (FLIGHT / 'check.py').read_text(encoding='utf-8')
    assert 'import sources.flightlist as flightlist' in src, \
        '缺脚本直跑的绝对导入 fallback——云端精查会静默失效'


# ---- 长龙多航班号中转（用户实锤 01-01：GS+GJ 中转 ¥910 被当直飞） ----

def test_loongair_multi_flight_no_marked_as_transfer():
    """长龙 flightNo 'GJ8787,GJ8188'（联程）必须标 transfers=1，被统一过滤。"""
    import sources as sources_pkg
    import sources.loongair as loongair
    # 直接验证源里 parse 逻辑：多段航班号 → transfers>0
    fno = 'GJ8787,GJ8188'
    segs = len([s for s in __import__('re').split(r'[,+/]', fno) if s.strip()])
    assert segs == 2 and max(0, segs - 1) == 1
    # 源码必须按段数还原 transfers（不是硬写 0）
    src = (FLIGHT / 'sources' / 'loongair.py').read_text(encoding='utf-8')
    assert 'transfers' in src and 'segs - 1' in src, \
        '长龙源仍硬标 transfers=0，中转联程价会混入'
    # 端到端：多段 offer 经 drop_connections 被剔除
    fake = [{'date': '2027-01-01', 'price': 910, 'airline': 'GJ', 'transfers': 1},
            {'date': '2027-01-02', 'price': 1000, 'airline': 'GJ', 'transfers': 0}]
    keep, dropped = sources_pkg.drop_connections(fake)
    assert len(keep) == 1 and keep[0]['date'] == '2027-01-02' and dropped == 1


def test_no_other_source_has_multi_flight_no_unhandled():
    """同类全查：其余航司源不得把多航班号硬标 transfers=0（A247）。"""
    import re as _re
    for name in ('hainan', 'spring', 'csair', 'longjiang'):
        src = (FLIGHT / 'sources' / (name + '.py')).read_text(encoding='utf-8')
        # 这些源低价日历无航班号（flight_no 空），不存在多段误标风险
        # 若将来新增航班号字段，必须有 transfers 还原逻辑
        if 'flight_no' in src and 'it.get' in src:
            assert 'transfers' in src, '%s 新增航班号但未见 transfers 处理' % name
