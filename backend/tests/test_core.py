"""核心模块测试：注册表、调度、执行、存储。"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from butler.config import expand
from butler.executor import execute
from butler.models import CST, Notice, RunResult, new_decision_id
from butler.registry import Registry
from butler.runner import run_due
from butler.scheduler import due_tasks, is_missed, schedule_report
from butler.storage import LocalStorage


SAMPLE_CONFIG = {
    "version": 2,
    "defaults": {"timezone": "Asia/Shanghai", "timeout_sec": 60, "retry": 1, "grace_min": 150},
    "tasks": [
        {
            "id": "test_job",
            "name": "测试任务",
            "enabled": True,
            "cron": "0 14 * * *",
            "kind": "script",
            "command": ["python", "-c", "print('HELLO_TEST')"],
            "expect": ["HELLO_TEST"],
            "notify": True,
            "notify_title": "测试",
        },
        {
            "id": "disabled_job",
            "name": "禁用任务",
            "enabled": False,
            "cron": "0 8 * * *",
            "command": ["python", "-c", "print('X')"],
        },
    ],
}


@pytest.fixture
def registry():
    return Registry(SAMPLE_CONFIG)


@pytest.fixture
def storage(tmp_path):
    return LocalStorage(tmp_path / "data")


def test_registry_loads(registry):
    assert len(registry) == 2
    assert len(registry.enabled()) == 1
    assert registry.get("test_job").name == "测试任务"
    assert registry.get("test_job").timeout_sec == 60


def test_expand_env(monkeypatch):
    monkeypatch.setenv("MY_TEST_VAR", "hello")
    assert expand("${MY_TEST_VAR}/x") == "hello/x"
    assert expand(["${MY_TEST_VAR}"]) == ["hello"]
    assert expand({"k": "${MISSING_VAR}"}) == {"k": "${MISSING_VAR}"}


def test_due_tasks(registry):
    at_1400 = datetime(2026, 11, 25, 14, 5, tzinfo=CST)
    due = due_tasks(registry, now=at_1400, window_min=15)
    assert [t.id for t in due] == ["test_job"]

    at_1401 = datetime(2026, 11, 25, 14, 1, tzinfo=CST)
    assert [t.id for t in due_tasks(registry, now=at_1401)] == ["test_job"]

    at_1500 = datetime(2026, 11, 25, 15, 0, tzinfo=CST)
    assert due_tasks(registry, now=at_1500) == []


def test_run_due_skips_duplicate_slot(registry, storage):
    """相邻触发窗口落在同一 cron 时间槽时，只执行一次。"""
    first = run_due(registry, storage, now=datetime(2026, 11, 25, 14, 1, tzinfo=CST), window_min=15)
    assert [r.task_id for r in first] == ["test_job"]
    second = run_due(registry, storage, now=datetime(2026, 11, 25, 14, 5, tzinfo=CST), window_min=15)
    assert second == []
    assert len(storage.read_results("test_job")) == 1


def test_is_missed(registry):
    spec = registry.get("test_job")
    now = datetime(2026, 11, 25, 20, 0, tzinfo=CST)
    recent = datetime(2026, 11, 25, 14, 5, tzinfo=CST)
    old = datetime(2026, 11, 22, 14, 5, tzinfo=CST)
    assert is_missed(spec, recent, now=now)[0] is False
    assert is_missed(spec, old, now=now)[0] is True


def test_execute_success(registry, storage):
    spec = registry.get("test_job")
    result = execute(spec, storage, decision_id="test-decision-1")
    assert result.status == "ok"
    assert result.exit_code == 0
    assert result.expect_ok is True
    assert "HELLO_TEST" in result.stdout_tail
    assert len(storage.read_results("test_job")) == 1
    notices = storage.read_notices()
    assert len(notices) == 1
    assert notices[0].level == "info"


def test_execute_failure(registry, storage):
    spec = registry.get("test_job")
    spec.expect = ["NEVER_APPEARS"]
    spec.retry = 0
    result = execute(spec, storage, decision_id="test-decision-2")
    assert result.status == "fail"
    assert result.expect_ok is False
    assert result.attempt == 1
    notices = storage.read_notices()
    assert notices[0].level == "error"


def test_dry_run(registry, storage):
    spec = registry.get("test_job")
    result = execute(spec, storage, dry_run=True)
    assert result.status == "skipped"
    assert "dry_run" in result.note


def test_schedule_report(registry):
    rows = schedule_report(registry)
    assert len(rows) == 2
    assert rows[0]["next_run"] != "INVALID"


def test_decision_id_unique():
    ids = {new_decision_id() for _ in range(100)}
    assert len(ids) == 100


def test_notice_consume(storage):
    n = Notice(id="n1", decision_id="d1", task_id="t1", title="t", body="b",
               level="info", created_at="2026-01-01T00:00:00+08:00")
    storage.append_notice(n)
    assert len(storage.read_notices()) == 1
    storage.mark_consumed(["n1"])
    assert storage.read_notices(since="2026-01-01T00:00:00+08:00") == []
