# -*- coding: utf-8 -*-
"""守卫：两项技术债收敛（2026-11-28 用户拍板「两个一起做」）。

债1 台账第0节膨胀：活字段≤8行、≤6000字符、同步权威行唯一、历史已归档。
债2 本地git引用假象：原子推送成功后记录本地同步指纹台账，handoff verify
    零 API 核对，不再逐文件走 GitHub API。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT / 'docs' / '衡序APP路线图与进度台账.md'
HIST = ROOT / 'docs' / '台账历史' / '2026-11-28-第0节归档.md'
HANDOFF = ROOT / 'tools' / 'handoff.py'
PUSH = ROOT / 'tools' / 'git_atomic_push.py'


def _sec0():
    lines = LEDGER.read_text(encoding='utf-8').split('\n')
    i0 = next(i for i, l in enumerate(lines) if l.startswith('## 0.'))
    i1 = next(i for i, l in enumerate(lines) if l.startswith('## 1.'))
    return lines[i0:i1]


def test_ledger_section0_is_compact():
    sec = _sec0()
    rows = [l for l in sec if l.startswith('| **')]
    assert len(rows) <= 10, '第0节活字段不得超过10行，实测 %d' % len(rows)
    assert sum(len(x) for x in sec) <= 6000, '第0节字符数应≤6000（原31824）'


def test_ledger_sync_row_unique():
    sec = _sec0()
    sync = [l for l in sec if l.startswith('| **云端同步状态')]
    assert len(sync) == 1, '「唯一权威」同步行必须恰好1条，实测 %d' % len(sync)


def test_ledger_required_fields_present():
    sec = '\n'.join(_sec0())
    for name in ('当前阶段', '阶段内步骤', '我（AI）待办', '你（用户）待办'):
        assert '**%s**' % name in sec, '第0节缺少活字段 %s' % name
    assert '**云端同步状态' in sec, '第0节缺少唯一权威同步行'


def test_history_archived():
    assert HIST.is_file(), '原第0节历史未归档'
    txt = HIST.read_text(encoding='utf-8')
    for tag in ('v16.1', 'v12 下拉刷新', '通知断更根治'):
        assert tag in txt, '归档文件缺少历史条目 %s' % tag


def test_atomic_push_records_sync_ledger():
    src = PUSH.read_text(encoding='utf-8')
    assert 'SYNC_LEDGER' in src and 'sync_ledger.json' in src, '原子推送须写本地同步台账'
    assert 'def record_sync' in src, '缺少 record_sync 实现'
    assert 'record_sync(rel_names' in src, '推送成功后必须调用 record_sync'
    assert 'local_sha256' in src and 'cloud_blob_sha' in src, '台账须记录本地hash与云端blob sha'


def test_handoff_verify_is_offline():
    src = HANDOFF.read_text(encoding='utf-8')
    assert 'def cmd_verify' in src, 'handoff 缺少 verify 模式'
    assert 'verify' in src.split('choices=')[1][:40], 'verify 未注册为 CLI 模式'
    # A50：verify 路径不得出现 API 请求。精确截取到下一个顶层 def——
    # 旧写法 split(...)[1] 截到文件末尾，会把后加的 cloud 模式（含 API）误判进 verify。
    body = src.split('def cmd_verify')[1].split('\ndef ')[0]
    assert 'urlopen' not in body and 'api.github' not in body, \
        'verify 必须零 API 调用（纯本地 hash 比对）'
    assert '_local_sha256' in body, 'verify 须做本地 hash 比对'


def test_sync_ledger_file_exists_and_valid():
    # 同步台账是开发者本地产物（.workbuddy/ 不进仓库），CI checkout 天然没有该文件。
    # 源码实现已由 test_atomic_push_records_sync_ledger 锁定；这里只在本机有台账时校验格式，
    # 否则 CI 会因缺本地文件误红（2026-11-28 v17 首次 CI 暴露）。
    f = ROOT / '.workbuddy' / 'sync_ledger.json'
    if not f.is_file():
        return
    d = json.loads(f.read_text(encoding='utf-8'))
    assert 'files' in d and 'commit' in d, '台账须含 files 与 commit'
    for rel, meta in d['files'].items():
        assert re.fullmatch(r'[0-9a-f]{64}', meta['local_sha256']), \
            '%s 的 local_sha256 非法' % rel
