# -*- coding: utf-8 -*-
"""A247 守卫：同类审计机制本身不许被架空。

用户 2026-12-15 质问「有同类型的问题为什么要我问你才能修复」。
机制若只写在记忆里，会像 A244 收工动作一样在会话压缩后丢失；
故把流程做成可执行自检器，并用本守卫锁住规则库不被删空/缩水。

故障注入：清空 RULES 后 match_rules 必须返回空，证明守卫确实绑定规则库。
"""
import os
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import same_class_audit as sca  # noqa: E402


def _rule(rid):
    return next(r for r in sca.RULES if r['id'] == rid)


def _blob(rule):
    return ' '.join(d + ' ' + desc for d, desc in rule['dimensions'])


def test_four_domains_registered_with_unique_ids():
    ids = [r['id'] for r in sca.RULES]
    assert len(ids) >= 4, '审计域不足 4 个 → 覆盖不了历史上反复失守的类别'
    assert len(ids) == len(set(ids)), '审计域 id 重复'
    for rid in ('cloud_commit', 'scheduler', 'flight', 'ui'):
        assert rid in ids, '缺 %s 域（历史事故反复发生在此域）' % rid


def test_cloud_commit_domain_lists_all_four_collection_paths():
    blob = _blob(_rule('cloud_commit'))
    for path in ('默认收集', '显式 --files', 'git push 降级', '本机发布器'):
        assert path in blob, '提交域漏 %s 路径（A246 刚因漏显式路径复发）' % path


def test_scheduler_domain_covers_all_task_objects_and_channels():
    blob = _blob(_rule('scheduler'))
    for obj in ('天气', 'ETF', '返程', '自定义', 'custom-*'):
        assert obj in blob, '调度域漏对象 %s' % obj
    for ch in ('原生 cron', '外部准点', 'sweep', 'watchdog', 'force'):
        assert ch in blob, '调度域漏触发通道 %s' % ch


def test_flight_domain_covers_all_airlines_and_both_directions():
    blob = _blob(_rule('flight'))
    for airline in ('南航', '龙江', '春秋', '吉祥'):
        assert airline in blob, '机票域漏航司 %s（A241/A240 复发点）' % airline
    assert '去程' in blob and '返程' in blob, '机票域漏去程或返程'


def test_ui_domain_requires_both_themes():
    blob = _blob(_rule('ui'))
    assert '浅色' in blob and '深色' in blob, 'UI 域未要求双主题验证'


def test_all_registered_guard_files_really_exist():
    """A248：规则库列了不存在的守卫会报虚假缺口，让自检器变成噪音源。"""
    missing = [(r['id'], g) for r in sca.RULES for g in r['guards']
               if not os.path.isfile(os.path.join(ROOT, g.replace('/', os.sep)))]
    assert not missing, '审计规则库引用了不存在的守卫：%s' % missing


def test_common_dimensions_cover_historical_boundaries():
    blob = ' '.join(d + ' ' + desc for d, desc in sca.COMMON_DIMENSIONS)
    for kw in ('时区', '跨天', '幂等', '旧数据', '双源一致'):
        assert kw in blob, '通用边界漏 %s' % kw


def test_render_output_contains_matrix_and_delivery_checklist():
    out = sca.render([], 'cloud_commit')
    assert '同类审计矩阵' in out, '输出缺矩阵标题'
    assert '已验证 / 未验证 / 本机不可验证' in out, '输出缺交付三类自检'
    assert '显式 --files' in out, '输出未展示显式路径维度'


def test_fault_injection_empty_registry_is_detected():
    original = sca.RULES
    try:
        sca.RULES = []
        assert sca.match_rules(['tools/ci_commit_results.py']) == [], \
            '故障注入样本仍命中规则 → 注入失败'
        assert not any(r['id'] == 'cloud_commit' for r in sca.RULES), \
            '故障注入后守卫断言仍成立 → 守卫是假绿'
    finally:
        sca.RULES = original
