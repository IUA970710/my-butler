# -*- coding: utf-8 -*-
"""A259 守卫：禁止用本地陈旧 tasks.json 覆盖 APP 已写出的云端任务清单。

事故（2026-12-17）：
  10:55 用户在 APP 删除 6 个任务 → 云端 tasks.json 已是 5 项（ee28382b）。
  11:09 我用本地陈旧副本（11 项）推 A258 → 把删掉的 6 项又写回云端（70812da4），
  制造了「APP 删除没同步」的假象，实际是本地覆盖。

守卫：推送 APP 可写文件前，比对台账记录的云端基线 blob 与云端当前 blob；
不一致即判定 APP 改过，拒绝推送（除非 --allow-cloud-drift 显式放行）。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
TOOLS = os.path.join(ROOT, 'tools')
TOOL = os.path.join(TOOLS, 'git_atomic_push.py')
TASKS_REL = 'backend/config/tasks.json'


def _mod():
    if TOOLS not in sys.path:
        sys.path.insert(0, TOOLS)
    import git_atomic_push as gap
    return gap


def _src():
    with open(TOOL, encoding='utf-8') as f:
        return f.read()


def _patch_ledger(gap, tmp_path, files):
    ledger_path = tmp_path / 'sync_ledger.json'
    ledger_path.write_text(json.dumps({'files': files}), encoding='utf-8')
    gap.SYNC_LEDGER = str(ledger_path)
    return ledger_path


def test_app_writable_covers_tasks_json():
    gap = _mod()
    assert TASKS_REL in gap.APP_WRITABLE, 'tasks.json 必须纳入漂移检测'


def test_push_wires_drift_check_before_blob():
    """推送前必须做漂移检测，且检测点在生成 blob 之前（否则已经晚了）。"""
    src = _src()
    assert 'check_cloud_drift(' in src
    assert '--allow-cloud-drift' in src
    check_i = src.index('drifted = check_cloud_drift(')
    blob_i = src.index("api('POST', base + '/git/blobs'")
    assert check_i < blob_i, '漂移检测必须在生成 blob 之前'


def test_drift_refused_when_cloud_changed(tmp_path, monkeypatch):
    """故障注入：云端 blob 与台账基线不同 → 必须判定漂移。"""
    gap = _mod()
    _patch_ledger(gap, tmp_path, {TASKS_REL: {'cloud_blob_sha': 'a' * 40}})
    monkeypatch.setattr(gap, '_cloud_blobs', lambda *a: {TASKS_REL: 'b' * 40})
    out = gap.check_cloud_drift([TASKS_REL], '/base', 'o/r', 'tok', 'tree')
    assert len(out) == 1 and out[0][0] == TASKS_REL, 'APP 改写必须被识别为漂移'


def test_no_drift_when_cloud_matches_baseline(tmp_path, monkeypatch):
    """云端 == 台账基线 → 放行（正常同步后的推送，如 A258 修复）。"""
    gap = _mod()
    _patch_ledger(gap, tmp_path, {TASKS_REL: {'cloud_blob_sha': 'a' * 40}})
    monkeypatch.setattr(gap, '_cloud_blobs', lambda *a: {TASKS_REL: 'a' * 40})
    assert gap.check_cloud_drift([TASKS_REL], '/base', 'o/r', 'tok', 'tree') == []


def test_non_app_writable_file_not_checked(tmp_path, monkeypatch):
    """普通代码文件不做漂移检测，避免阻碍正常发布。"""
    gap = _mod()
    _patch_ledger(gap, tmp_path, {TASKS_REL: {'cloud_blob_sha': 'a' * 40}})
    called = []

    def boom(*a):
        called.append(1)
        raise AssertionError('非 APP 文件不该触发云端查询')

    monkeypatch.setattr(gap, '_cloud_blobs', boom)
    assert gap.check_cloud_drift(['tools/git_atomic_push.py'], '/base', 'o/r', 'tok', 'tree') == []
    assert not called


def test_no_baseline_allows_first_push(tmp_path, monkeypatch):
    """首次推送无基线可比 → 放行，由 record_sync 建立基线。"""
    gap = _mod()
    _patch_ledger(gap, tmp_path, {})
    monkeypatch.setattr(gap, '_cloud_blobs', lambda *a: {TASKS_REL: 'b' * 40})
    assert gap.check_cloud_drift([TASKS_REL], '/base', 'o/r', 'tok', 'tree') == []


def test_push_aborts_on_drift(tmp_path, monkeypatch):
    """端到端：检测到漂移时 push 必须在生成 blob 前抛错，不产生任何写请求。"""
    gap = _mod()
    _patch_ledger(gap, tmp_path, {TASKS_REL: {'cloud_blob_sha': 'a' * 40}})
    monkeypatch.setattr(gap, '_cloud_blobs', lambda *a: {TASKS_REL: 'b' * 40})
    writes = []

    def fake_api(method, path, body, tok):
        writes.append((method, path))
        if path.endswith('/git/ref/heads/master'):
            return {'object': {'sha': 'h'}}
        if '/git/commits/' in path:
            return {'tree': {'sha': 't'}}
        raise AssertionError('漂移时不应继续发起写请求：%s %s' % (method, path))

    monkeypatch.setattr(gap, 'api', fake_api)
    try:
        gap.push('o/r', 'master', 'msg', [os.path.join(ROOT, TASKS_REL)], 'tok')
    except RuntimeError as e:
        assert '拒绝覆盖' in str(e), '错误信息必须明确拒绝覆盖'
    else:
        assert False, '漂移时必须抛错'
    assert not any(m in ('POST', 'PATCH') for m, _ in writes), '不得产生写请求'


def test_push_allows_drift_with_flag(tmp_path, monkeypatch):
    """显式 --allow-cloud-drift 时放行（用于确实要以本地为准的场景）。"""
    gap = _mod()
    _patch_ledger(gap, tmp_path, {TASKS_REL: {'cloud_blob_sha': 'a' * 40}})
    monkeypatch.setattr(gap, '_cloud_blobs', lambda *a: {TASKS_REL: 'b' * 40})
    # 放行后走完整流程，用 dry_run 避免网络；check 在 dry_run 之后，用一个最小桩验证不会因漂移抛错
    calls = []

    def fake_api(method, path, body, tok):
        calls.append((method, path))
        if path.endswith('/git/ref/heads/master'):
            return {'object': {'sha': 'h'}}
        if '/git/commits/' in path:
            return {'tree': {'sha': 't'}}
        raise AssertionError('不应继续：%s %s' % (method, path))

    monkeypatch.setattr(gap, 'api', fake_api)
    # allow_cloud_drift 分支在 check 之后直接记录 WARN，不阻断
    src = _src()
    assert 'allow_cloud_drift=a.allow_cloud_drift' in src
    # A305 修复：detail 必须在 if drifted 外层定义，放行分支也要能引用；
    # 旧结构 `if drifted and not allow_cloud_drift: detail=...` 导致放行时
    # UnboundLocalError（cannot access local variable 'detail'），出包被阻断。
    seg = src[src.index('drifted = check_cloud_drift'):src.index('1.5) A263') if '1.5) A263' in src else len(src)]
    assert 'if drifted:' in seg, '漂移判定必须是独立 if drifted 外层'
    assert seg.index('detail =') < seg.index('if not allow_cloud_drift:') < seg.index("log('WARN: 显式放行云端漂移"), \
        'detail 必须在放行 WARN 之前定义，否则放行分支引用未定义变量'


def test_record_sync_drops_deleted_paths(tmp_path):
    """A339：云端 --delete 成功后必须同步摘除台账条目，否则 cloud_report 误判 missing 阻塞发版。"""
    gap = _mod()
    ledger_path = _patch_ledger(gap, tmp_path, {
        'gesture/GestureOverlay.kt': {'cloud_blob_sha': 'a' * 40},
        'gesture/GestureRgba.kt': {'cloud_blob_sha': 'b' * 40},
    })
    gap.record_sync([], [], [], 'c' * 40, 'master', deleted=['gesture/GestureOverlay.kt'])
    out = json.loads(ledger_path.read_text(encoding='utf-8'))
    assert 'gesture/GestureOverlay.kt' not in out['files']
    assert 'gesture/GestureRgba.kt' in out['files']
    assert 'deleted=dels' in _src(), 'push 必须把删除列表传给 record_sync'
