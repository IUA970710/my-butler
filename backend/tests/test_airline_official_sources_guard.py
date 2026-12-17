# -*- coding: utf-8 -*-
"""守卫：春秋/南航官网低价日历渠道的接入与口径（2026-11-27 复用龙江方法）。

防退化点：
  1. 两个渠道都注册进 sources.load_all()
  2. 配置启用（CI 无含 token 的 config.json 时校验源码默认不 disabled）
  3. 返回票面价，不许在源里加 190
  4. 南航必须过 WAF，春必须用真实抓包参数
  5. 任一渠道不可用时优雅降级
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FLIGHT = os.path.normpath(os.path.join(HERE, '..', 'scripts', 'rebuild', 'flight'))


def _src(rel):
    with open(os.path.join(FLIGHT, rel), encoding='utf-8') as f:
        return f.read()


def _cfg():
    path = os.path.join(FLIGHT, 'config.json')
    return json.load(open(path, encoding='utf-8')) if os.path.exists(path) else None


def test_both_sources_registered():
    init = _src(os.path.join('sources', '__init__.py'))
    for name in ('spring', 'csair'):
        assert 'register(%s)' % name in init, '%s 必须注册，否则官网日历不生效' % name


def test_config_enabled_or_default():
    cfg = _cfg()
    for name in ('spring', 'csair'):
        if cfg is not None:
            s = (cfg.get('sources') or {}).get(name) or {}
            assert s.get('enabled') is True, '%s 渠道必须启用' % name
        else:
            sys.path.insert(0, FLIGHT)
            mod = __import__('sources.%s' % name, fromlist=['ready'])
            ok, why = mod.ready({})
            assert ok and 'disabled' not in why, '%s 空配置不应被当成 disabled' % name


def test_spring_uses_captured_endpoint_and_fare():
    src = _src(os.path.join('sources', 'spring.py'))
    assert 'Flights/MinPriceTrends' in src
    for param in ('Departure', 'Arrival', 'BeginDate', 'EndDate',
                  'IsShowTaxprice'):
        assert "'%s'" % param in src, '缺少真实抓包参数 %s' % param
    assert "'airline': '9C'" in src
    assert "'price': price" in src
    code_lines = [ln for ln in src.splitlines() if not ln.strip().startswith('#')]
    assert not any("'price': price +" in ln for ln in code_lines), '春秋不得自己加 190'


def test_csair_uses_waf_warmup_and_fare():
    src = _src(os.path.join('sources', 'csair.py'))
    assert 'queryMinPriceInSeven' in src
    assert 'acw_sc__v2' in src, '必须处理南航 WAF 挑战'
    assert 'STEP_DAYS = 6' in src, '7 天接口必须 6 天步长覆盖窗口'
    assert "'airline': 'CZ'" in src
    code_lines = [ln for ln in src.splitlines() if not ln.strip().startswith('#')]
    assert not any("'price': price +" in ln for ln in code_lines), '南航不得重复加 190'


def test_failure_degrades():
    sys.path.insert(0, FLIGHT)
    for name in ('spring', 'csair'):
        mod = __import__('sources.%s' % name, fromlist=['ready'])
        ok, why = mod.ready({'sources': {name: {'enabled': False}}})
        assert ok is False and why, '%s disabled 时必须给出原因并降级' % name


# ── 2026-12-16 五家扩展（A251）：新增海航 HU / 长龙 GJ 官网源 ──────────────
def test_new_official_sources_registered_and_enabled():
    """海航/长龙必须注册进 load_all()，并且本地+模板配置都启用且配齐兜底码。"""
    init = _src(os.path.join('sources', '__init__.py'))
    for name in ('hainan', 'loongair'):
        assert 'register(%s)' % name in init, '%s 必须注册，否则新航司比价不生效' % name
    tpl = json.loads(_src('config.template.json'))
    assert tpl['airlines']['only'] == ['LT', '9C', 'CZ', 'HU', 'GJ'], \
        '模板白名单必须扩为五家（LT/9C/CZ/HU/GJ）'
    cfg = _cfg()
    for label, c in (('config.template.json', tpl),
                     ('config.json', cfg or tpl)):
        for name, code in (('hainan', 'HU'), ('loongair', 'GJ')):
            s = (c.get('sources') or {}).get(name) or {}
            assert s.get('enabled') is True, '%s %s 必须启用' % (label, name)
            assert s.get('fallback_airline') == code, \
                '%s %s 必须配 fallback_airline=%s' % (label, name, code)


def test_hainan_uses_lowprice_api_and_fare():
    src = _src(os.path.join('sources', 'hainan.py'))
    assert 'lowPriceSearchForJson.do' in src, '海航必须调官网低价日历接口'
    for param in ('originCity', 'destCity', 'selectedDate'):
        assert "'%s'" % param in src, '海航缺少实测参数 %s' % param
    assert "'airline': 'HU'" in src
    assert 'resilience' in src and 'is_transient_http_failure' in src, \
        '海航必须接共享韧性判定（A99/A251）'
    code_lines = [ln for ln in src.splitlines() if not ln.strip().startswith('#')]
    assert not any("'price': price +" in ln for ln in code_lines), '海航不得自己加 190'


def test_loongair_uses_webhandler_and_fare():
    src = _src(os.path.join('sources', 'loongair.py'))
    for kw in ('webhandler.ashx', 'FlightService_LowPriceHandler',
               'DepartureAirport', 'ArriveAirport', 'LowPrices'):
        assert kw in src, '长龙缺少实测字段/接口 %s' % kw
    assert "'airline': 'GJ'" in src
    assert 'playwright' in src, '长龙有 WAF 动态签名（直连 403），必须走浏览器上下文'
    code_lines = [ln for ln in src.splitlines() if not ln.strip().startswith('#')]
    assert not any("'price': price +" in ln for ln in code_lines), '长龙不得自己加 190'


def test_new_sources_failure_degrades():
    sys.path.insert(0, FLIGHT)
    for name in ('hainan', 'loongair'):
        mod = __import__('sources.%s' % name, fromlist=['ready'])
        ok, why = mod.ready({'sources': {name: {'enabled': False}}})
        assert ok is False and why, '%s disabled 时必须给出原因并降级' % name
