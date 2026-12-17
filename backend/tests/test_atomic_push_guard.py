# -*- coding: utf-8 -*-
"""守卫：代码推送必须走 Git Data API 原子提交（2026-11-27 六封失败邮件事故）。

逐文件 Contents API PUT 会在每个文件后触发 CI，中间态缺文件 → 连发失败邮件。
本守卫确保专用工具只做一次 ref 更新，且支持 [skip ci] 与路径校验。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.normpath(os.path.join(HERE, '..', '..', 'tools', 'git_atomic_push.py'))


def _src():
    with open(TOOL, encoding='utf-8') as f:
        return f.read()


def test_uses_git_data_api_only():
    src = _src()
    for endpoint in ('/git/blobs', '/git/trees', '/git/commits', '/git/refs/heads/'):
        assert endpoint in src, '必须包含 Git Data API 端点 %s' % endpoint
    assert '/contents/' not in src, '禁止逐文件 Contents API PUT（会触发多次 CI）'
    assert src.count('api(\'PATCH\', base + \'/git/refs/heads/') == 1, \
        '只允许一次 ref 更新，否则仍有中间态'


def test_skip_ci_and_path_guard():
    src = _src()
    assert '--skip-ci' in src and "'[skip ci] '" in src, '必须支持 [skip ci]'
    assert "rel.startswith('..')" in src, '必须拒绝仓库外路径'


def test_dry_run_does_no_network(monkeypatch):
    sys.path.insert(0, os.path.dirname(TOOL))
    import git_atomic_push as gap
    called = []

    def fake_api(*args, **kwargs):
        called.append(args)
        return {}

    monkeypatch.setattr(gap, 'api', fake_api)
    gap.push('owner/repo', 'master', 'test', [TOOL], '', dry_run=True)
    assert not called, 'dry-run 不得调用 GitHub API'
