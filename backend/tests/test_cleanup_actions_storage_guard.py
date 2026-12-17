# -*- coding: utf-8 -*-
"""A249 Actions 存储清理守卫：按对象×层级×路径×边界断言，含故障注入。"""
import datetime as dt
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import cleanup_actions_storage as cleanup  # noqa: E402

NOW = dt.datetime(2026, 12, 15, 20, 0, tzinfo=dt.timezone.utc)


def _ts(hours_ago=0, days_ago=0):
    return (NOW - dt.timedelta(hours=hours_ago, days=days_ago)).isoformat().replace('+00:00', 'Z')


def _cache(cid, key, hours_ago=0, days_ago=0, mb=382):
    return {'id': cid, 'key': key, 'created_at': _ts(hours_ago, days_ago),
            'size_in_bytes': mb * 1048576}


def _art(cid, name, days_ago=0, mb=12):
    return {'id': cid, 'name': name, 'created_at': _ts(days_ago=days_ago),
            'size_in_bytes': mb * 1048576}


def _assert_policy(plan):
    """策略断言集合；真实现和故障注入实现共用。"""
    # 对象：gradle-transforms 22 份同族；层级：缓存收集→归组→保留→删除。
    caches = [_cache(100 + i, f'gradle-transforms-v1-{"a" * 40}{i}',
                     days_ago=1 + i, mb=382) for i in range(22)]
    caches.append(_cache(500, f'gradle-transforms-v1-{"b" * 40}', hours_ago=1))
    del_caches, _ = plan(caches, [], NOW)
    assert 500 not in del_caches, '6 小时内新建的缓存必须保留（构建竞态边界）'
    assert len(del_caches) == 22, '23 份同族缓存只保留最新 1 份，其余 22 份必须删除'

    # 对象：APK 产物；层级：产物收集→保留最近 N→按年龄删除。
    arts = [_art(200 + i, 'haodong-apk', days_ago=i, mb=12) for i in range(8)]
    arts += [_art(400, 'butler-results-236', days_ago=1, mb=1)]
    _, del_arts = plan([], arts, NOW)
    assert not ({200, 201, 202} & set(del_arts)), '最近 3 份 APK 必须保留（fetch_apk 取最新）'
    assert {203, 204, 205, 206, 207}.issubset(set(del_arts)), '超过 3 天的旧 APK 必须删除'
    assert 400 not in del_arts, '3 天内的 butler-results 必须保留'


def test_real_policy_passes_all_dimensions():
    _assert_policy(cleanup.plan_cleanup)


def test_fault_injection_delete_everything_is_detected():
    def broken(caches, artifacts, now, **kwargs):
        return ([c['id'] for c in caches], [a['id'] for a in artifacts])

    with pytest.raises(AssertionError):
        _assert_policy(broken)


def test_cache_group_collapses_hash_variants_not_distinct_families():
    keys = [f'gradle-transforms-v1-{i:040x}' for i in range(22)]
    assert len({cleanup.cache_group(k) for k in keys}) == 1
    assert cleanup.cache_group('playwright-chromium-' + 'a' * 40 + '-v1') == \
        cleanup.cache_group('playwright-chromium-' + 'b' * 40 + '-v1')
    assert cleanup.cache_group('gradle-home-v1|Linux-X64|build[' + 'c' * 40 + ']') == \
        cleanup.cache_group('gradle-home-v1|Linux-X64|build[' + 'd' * 40 + ']')
    assert cleanup.cache_group('gradle-transforms-v1-' + 'a' * 40) != \
        cleanup.cache_group('gradle-dependencies-v1-' + 'a' * 40)


def test_artifact_group_normalizes_run_number():
    assert cleanup.artifact_group('butler-results-236') == 'butler-results'
    assert cleanup.artifact_group('butler-results-999') == 'butler-results'
    assert cleanup.artifact_group('haodong-apk') == 'haodong-apk'


def test_both_quotas_are_reported_not_confused():
    """清理器必须分别处理 artifacts 与 caches 两份独立配额。"""
    src = (ROOT / 'tools' / 'cleanup_actions_storage.py').read_text(encoding='utf-8')
    assert 'actions/caches' in src and 'actions/artifacts' in src
    assert 'cache_group' in src and 'artifact_group' in src


def test_cleanup_workflow_declares_required_permission_and_apply():
    wf = (ROOT / '.github' / 'workflows' / 'cleanup-actions-storage.yml').read_text(encoding='utf-8')
    assert 'actions: write' in wf, '删除产物/缓存必须有 actions: write'
    assert '--apply' in wf, '工作流必须显式确认删除'
    assert re.search(r"cron:\s*'?\d+\s+\d+\s+\*\s+\*\s+\*", wf), '必须每日定时执行'
    assert 'timeout-minutes:' in wf and 'cancel-in-progress: false' in wf


def test_every_upload_artifact_step_has_short_retention():
    """A247：穷举所有 upload-artifact 调用方，不许只改点名的一条。"""
    found = 0
    for wf in sorted((ROOT / '.github' / 'workflows').glob('*.yml')):
        lines = wf.read_text(encoding='utf-8').splitlines()
        for i, line in enumerate(lines):
            if 'uses: actions/upload-artifact@' not in line:
                continue
            found += 1
            block = '\n'.join(lines[i:i + 10])
            m = re.search(r'retention-days:\s*(\d+)', block)
            assert m, f'{wf.name}:{i+1} upload-artifact 缺少 retention-days'
            assert int(m.group(1)) <= 3, f'{wf.name}:{i+1} retention 超 3 天会再次触顶'
    assert found >= 2, '应至少覆盖 APK 与 butler-results 两个上传方'


def test_dry_run_is_default():
    src = (ROOT / 'tools' / 'cleanup_actions_storage.py').read_text(encoding='utf-8')
    assert "ap.add_argument('--apply', action='store_true'" in src
    assert "if not args.apply:" in src
    deletes = [l for l in src.splitlines() if 'method=\'DELETE\'' in l]
    assert len(deletes) == 1, 'DELETE 只能出现在 _api 调用，清理主流程不得绕过 apply'
