# -*- coding: utf-8 -*-
"""A220 · ETF 报告「数据截至」标注真实性守卫。

防复发：禁止用 max(fusion or fin) 把滞后指标（如深交所融资余额周末未发布）
标成最新交易日，掩盖数据滞后。各指标必须按真实末日期分别标注，绝不夸大。
"""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REBUILD = os.path.join(ROOT, 'backend', 'scripts', 'rebuild')
sys.path.insert(0, REBUILD)

from report_dates import badge_dates, assert_honest  # noqa: E402


SAMPLE = {
    'hs300': {'fusion': '2026-12-11', 'flow': '2026-12-11', 'fin': '2026-12-11'},
    'sse50': {'fusion': '2026-12-11', 'flow': '2026-12-11', 'fin': '2026-12-11'},
    'chinext': {'fusion': '2026-12-11', 'flow': '2026-12-11', 'fin': '2026-12-10'},
}


def test_badge_dates_uses_min_per_indicator():
    """每个指标取所有组真实末日期最小值，不因某组最新而夸大。"""
    labels = badge_dates(SAMPLE)
    assert labels == {'market': '2026-12-11', 'flow': '2026-12-11',
                      'margin': '2026-12-10'}


def test_badge_dates_indicators_independent():
    """fusion/flow/fin 三组互不串用：融资滞后不拖累行情/净申赎标注。"""
    only_margin_lag = badge_dates(SAMPLE)
    assert only_margin_lag['market'] == '2026-12-11'
    assert only_margin_lag['flow'] == '2026-12-11'
    assert only_margin_lag['margin'] == '2026-12-10'


def test_assert_honest_rejects_max_footprint():
    """旧逻辑 max 会把 margin 标 12-11 —— 必须被 assert_honest 拦下。"""
    with pytest.raises(AssertionError):
        assert_honest({'market': '2026-12-11', 'flow': '2026-12-11',
                       'margin': '2026-12-11'}, SAMPLE)


def test_assert_honest_accepts_honest_labels():
    labels = badge_dates(SAMPLE)
    assert_honest(labels, SAMPLE)  # 不抛异常即通过


def test_missing_group_returns_blank_not_fake():
    """缺口组不伪造日期，返回空串由调用方显示 '-'。"""
    assert badge_dates({'x': {'fusion': '', 'flow': '', 'fin': ''}}) == {
        'market': '', 'flow': '', 'margin': ''}


def test_make_html_has_no_max_footprint():
    """源码不得再用 max(fusion or fin) 混标 —— 防旧逻辑回归。"""
    src = open(os.path.join(REBUILD, 'make_html.py'), encoding='utf-8').read()
    assert "max((v['fusion'] or v['fin']" not in src, '旧 max 混标逻辑回归'
    assert '__MARGINDATE__' in src, '融资余额独立标注 badge 缺失'
    assert 'badge_dates(ALL_LATEST)' in src, '未使用分项标注函数'


@pytest.mark.skipif(
    '融资余额截至' not in open(
        os.path.join(ROOT, 'backend', 'data', 'reports', 'etf.html'),
        encoding='utf-8').read(),
    reason='报告尚未按 A220 重算（无融资余额独立 badge）')
def test_report_labels_match_embedded_data():
    """端到端：报告页头三标注 <= 内嵌各序列真实末日期，绝不夸大。"""
    html = open(os.path.join(ROOT, 'backend', 'data', 'reports', 'etf.html'),
                encoding='utf-8').read()
    shown = {
        'market': re.search(r'行情/份额截至\s*([0-9-]+)', html).group(1),
        'margin': re.search(r'融资余额截至\s*([0-9-]+)', html).group(1),
        'flow': re.search(r'净申赎截至\s*([0-9-]+)', html).group(1),
    }
    i = html.find('{"hs300"')
    data, _ = json.JSONDecoder().raw_decode(html[i:])
    all_latest = {k: {f: (v[f][-1]['date'] if v.get(f) else '')
                      for f in ('flow', 'fusion', 'fin')}
                  for k, v in data.items() if isinstance(v, dict)}
    assert_honest(shown, all_latest)
    # 融资余额标注必须等于最滞后组的真实末日期（非 max）
    assert shown['margin'] == min(v['fin'] for v in all_latest.values() if v['fin'])


if __name__ == '__main__':
    pytest.main([__file__, '-q'])
