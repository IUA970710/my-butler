# -*- coding: utf-8 -*-
"""守卫：龙江官网低价日历渠道的接入与口径（2026-11-27 用户授权后）。

防退化点：
  1. 渠道必须注册进 sources.load_all()（否则又回到 12-10 漏报）
  2. config 必须启用 longjiang
  3. 取价口径必须是"票面价"（不能在这里加 190，否则与系统统一口径冲突）
  4. 失败必须优雅降级（ready 不可用时不抛异常、不阻断其他渠道）
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FLIGHT = os.path.normpath(os.path.join(HERE, '..', 'scripts', 'rebuild', 'flight'))


def _src(rel):
    with open(os.path.join(FLIGHT, rel), encoding='utf-8') as f:
        return f.read()


def test_source_registered():
    init = _src(os.path.join('sources', '__init__.py'))
    assert 'longjiang' in init, 'longjiang 必须从 sources.load_all() 注册，否则官网低价日历不生效'
    assert 'register(longjiang)' in init


def test_config_enabled():
    """config.json 含 token 不进仓库；CI 里缺失时改为校验源码默认启用。"""
    cfg_path = os.path.join(FLIGHT, 'config.json')
    if os.path.exists(cfg_path):
        cfg = json.load(open(cfg_path, encoding='utf-8'))
        lj = (cfg.get('sources') or {}).get('longjiang') or {}
        assert lj.get('enabled') is True, 'longjiang 渠道必须启用'
    else:
        # CI 无 config（含敏感 token，不入库）：校验 ready() 默认不因缺配置而关闭
        sys.path.insert(0, FLIGHT)
        from sources import longjiang
        ok, why = longjiang.ready({})   # 空配置：无 disabled 标记即视为"未显式关闭"
        assert 'disabled' not in why, '空配置不应被当成 disabled'


def test_price_is_fare_not_total():
    """价格必须是票面价：源里不得出现 +190 之类的加费逻辑。"""
    src = _src(os.path.join('sources', 'longjiang.py'))
    assert "'price': price" in src, 'offer 必须直接用官网返回的 price（票面价）'
    # 只检查代码行，注释里说明口径允许出现 190 字样
    code_lines = [ln for ln in src.splitlines() if not ln.strip().startswith('#')]
    assert not any("'price': price +" in ln or "'price': price*" in ln for ln in code_lines), \
        'longjiang 不得自己加基建燃油，统一由 pricing 层加'


def test_uses_calendar_api_and_headers():
    src = _src(os.path.join('sources', 'longjiang.py'))
    assert 'calendarSearch' in src, '必须调用官网低价日历接口'
    assert 'crypto-chars' in src.lower() or 'headers' in src, '必须复用浏览器动态请求头'


def test_failure_degrades():
    """渠道不可用时 ready 返回 False，不抛异常（不依赖真实 config）。"""
    sys.path.insert(0, FLIGHT)
    from sources import longjiang
    cfg2 = {'sources': {'longjiang': {'enabled': False}}}
    ok, why = longjiang.ready(cfg2)
    assert ok is False and why, 'disabled 时必须降级且给出原因'
