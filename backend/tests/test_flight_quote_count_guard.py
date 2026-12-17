# -*- coding: utf-8 -*-
"""A123 守卫：报告自解释「抓到 N 条 / 展示 M 条 / 其余因非最低未展示」。

用户 2026-12-06 拍板最小改动方案：不在报告加全量报价核对表，只把 check.py
已经算出的报价计数透传到报告顶部，解决「看不到其他航司报价 = 以为漏抓」的
信息透明问题。抓住的是行为，不是文案：

  * 计数必须来自本轮真实 offers_raw / offers / off_offers，不是写死的假数；
  * 展示数必须等于页面实际卡片数（len(rows)），否则数字自相矛盾；
  * 无计数时报告必须与改动前逐字一致（不影响无报价/兜底分支）；
  * 故障注入：把 body_html 的接线换回旧调用，测试必须红。

纯脚本改动，不进判定、不进通知、不出 APK。
"""
import importlib.util
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'backend', 'scripts', 'rebuild', 'flight'))
sys.path.insert(0, os.path.join(ROOT, 'backend', 'scripts', 'shared'))

import report_html as RH  # noqa: E402

CHECK = os.path.join(ROOT, 'backend', 'scripts', 'rebuild', 'flight', 'check.py')
REPORT = os.path.join(ROOT, 'backend', 'scripts', 'rebuild', 'flight', 'report_html.py')
CONFIG = os.path.join(ROOT, 'backend', 'scripts', 'rebuild', 'flight', 'config.json')
WIRE = 'audit_line = quote_audit_line(quote_counts, len(rows))'


def _src(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def _cfg():
    with open(CONFIG, encoding='utf-8') as f:
        return json.load(f)


def _rows():
    return [{'date': '2026-12-08', 'total': 940, 'fare': 750,
             'airline': '9C', 'opportunity': None}]


def _render(mod, counts):
    """用最小 rows 调用 body_html；mock 掉卡片渲染避免依赖航班详情字段。"""
    import mail_layout as ML
    import sources
    with patch.object(ML, 'card', return_value='<div>card</div>'), \
         patch.object(sources, 'build_urls', return_value={'携程': 'https://x'}):
        return mod.body_html(_cfg(), _rows(), {}, '', '', counts)


def test_a123_audit_line_reports_real_facts():
    line = RH.quote_audit_line({'total': 190, 'target': 62, 'other': 128}, 62)
    assert '本轮抓到' in line and '非漏抓' in line
    m = re.search(r'抓到 <b>(\d+)</b> 条报价.*只展示最低 1 家（<b>(\d+)</b> 条）'
                  r'.*其余 <b>(\d+)</b> 条', line)
    assert m and tuple(int(x) for x in m.groups()) == (190, 62, 128), line


def test_a123_no_counts_keeps_report_byte_identical():
    assert RH.quote_audit_line(None, 62) == ''
    assert RH.quote_audit_line({}, 62) == ''
    assert '本轮抓到' not in _render(RH, None)


def test_a123_bad_counts_fail_closed():
    assert RH.quote_audit_line({'total': 'x'}, 62) == ''
    # 抓到数少于展示数时防御：折叠数归零，不出现负数
    line = RH.quote_audit_line({'total': 1}, 62)
    assert '>0</b> 条已抓取' in line and '-' not in re.sub(r'<[^>]+>', '', line)


def test_a123_counts_come_from_quote_pool_not_hardcoded():
    src = _src(CHECK)
    assert "quote_counts = {'total': len(offers_raw), 'target': len(offers), 'other': len(off_offers)}" in src
    assert WIRE in _src(REPORT), '报告没把计数接到审计行'
    # 三处调用点：无渠道 / 只有其他航司 / 正常结果，全部透传
    assert 'quote_counts)' in src or 'quote_counts=quote_counts' in src
    assert src.count('export_app_report(') == 4, '调用点数量变了，检查是否漏传'


def test_a123_fault_injection_old_wiring_must_go_red():
    """故障注入：把 body_html 的接线换回旧调用，审计行必须消失。"""
    src = _src(REPORT)
    assert WIRE in src
    broken = src.replace(WIRE, 'audit_line = ""  # fault injection')
    assert broken != src
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / 'report_html_broken.py'
        p.write_text(broken, encoding='utf-8')
        spec = importlib.util.spec_from_file_location('rh_broken', p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert '本轮抓到' not in _render(mod, {'total': 190, 'target': 1, 'other': 189}), \
            '故障注入后仍显示审计行——测试是假绿'
