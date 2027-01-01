# -*- coding: utf-8 -*-
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def test_root_causes_recorded_without_weakening_f14_or_injection_anchor():
    d=(ROOT/'docs/A378-天气概览位置与ETF时效根因.md').read_text(encoding='utf-8')
    for token in ('pageReady.contains(key)','document.body.appendChild(wrap)','anchorSummaryWrap','F14 份额覆盖不足','深 2026-12-01','拒绝重建，保留云端上一份完整报告','未放宽 F14 份额覆盖门禁'):
        assert token in d, '根因记录缺：'+token
    wf=(ROOT/'.github/workflows/refresh-report.yml').read_text(encoding='utf-8')
    assert 'F14' in wf or '份额覆盖' in wf, 'F14 保护门禁仍须存在'
