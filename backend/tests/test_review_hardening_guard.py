# -*- coding: utf-8 -*-
"""2026-12-26 审查修复回归：失败不覆盖、发布先资产后清单、漂移保护 fail-closed。"""
import json
from pathlib import Path

import pytest

from butler.storage import LocalStorage, _write_json

ROOT = Path(__file__).resolve().parents[2]


def test_atomic_write_failure_keeps_previous_file_and_no_temp(tmp_path):
    target = tmp_path / "notices.json"
    target.write_text('[{"id": "old"}]', encoding="utf-8")
    with pytest.raises(TypeError):
        _write_json(target, {"bad": object()})
    assert json.loads(target.read_text(encoding="utf-8")) == [{"id": "old"}]
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("action", ["append_notice", "mark_consumed"])
def test_corrupt_notices_are_never_overwritten_by_empty_list(tmp_path, action):
    store = LocalStorage(tmp_path / "data")
    store.notices_file.write_text('{"broken": ', encoding="utf-8")
    before = store.notices_file.read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        (store.append_notice(object()) if action == "append_notice"
         else store.mark_consumed(["x"]))
    assert store.notices_file.read_text(encoding="utf-8") == before


def test_release_publishes_assets_before_cloud_manifest():
    src = (ROOT / "tools" / "release_local.py").read_text(encoding="utf-8")
    body = src[src.index("def publish_and_deliver("):src.index("def main(")]
    order = (body.index("上传 GitHub asset"), body.index("补推 Gitee"), body.index("原子推送"))
    assert order[0] < order[1] < order[2], "必须两源资产均就绪后再原子推送清单，失败不得让清单指向空资产"
    assert body.index("原子推送") < body.index("双源核验")
    assert "_restore_local_manifest_on_abort()" in body


def test_ci_commit_refuses_stale_notice_overwrite():
    src = (ROOT / "tools" / "ci_commit_results.py").read_text(encoding="utf-8")
    assert "按本地直推" not in src, "云端通知合并失败时禁止退回本地整份覆盖"
    assert "拒绝以本地快照覆盖远端" in src


def test_cloud_drift_fails_closed_on_truncated_tree(monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import git_atomic_push as gap
    monkeypatch.setattr(gap, "api", lambda *a, **k: {"tree": [], "truncated": True})
    with pytest.raises(RuntimeError, match="截断"):
        gap._cloud_blobs("t", "b", "o/r", "tok")
