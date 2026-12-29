# -*- coding: utf-8 -*-
"""方向漂移归因监测的可执行闭环：只读采样、前后日志、漂移停手、无写入or恢复。"""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/orientation_drift_guard.py"


def _mod():
    spec = importlib.util.spec_from_file_location("orientation_drift_guard_under_test", TOOL)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


LOCKED = {"accelerometer_rotation": "0", "user_rotation": "0", "wm_user_rotation": "lock 0"}


def test_sampler_queries_only_three_readonly_values_and_parses_crlf(monkeypatch):
    m = _mod()
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        query = " ".join(cmd[4:])
        return SimpleNamespace(returncode=0, stdout={
            "settings get system accelerometer_rotation": "0\r\n",
            "settings get system user_rotation": "0\n",
            "wm user-rotation": "lock 0\r\n",
        }[query], stderr="")

    monkeypatch.setattr(m.subprocess, "run", fake_run)
    assert m.read_state("adb-x", "SER") == LOCKED
    assert calls == [["adb-x", "-s", "SER", "shell", "settings", "get", "system", "accelerometer_rotation"],
                     ["adb-x", "-s", "SER", "shell", "settings", "get", "system", "user_rotation"],
                     ["adb-x", "-s", "SER", "shell", "wm", "user-rotation"]]
    flat = " ".join(" ".join(c) for c in calls)
    for mutate in (" put ", " delete ", " set ", " rotation free", " rotation lock "):
        assert mutate not in flat


def test_drift_classification_keeps_locked_baseline_and_reports_all_changed_fields():
    m = _mod()
    assert m.drift_fields(m.normalize_wm("lock 0\n") and LOCKED) == []
    assert m.normalize_wm("lock 0\r\n") == "lock 0"
    drifted = {"accelerometer_rotation": "1", "user_rotation": "0", "wm_user_rotation": "free"}
    got = m.drift_fields(drifted)
    assert got == [{"field": "accelerometer_rotation", "expected": "0", "actual": "1"},
                   {"field": "wm_user_rotation", "expected": "lock 0", "actual": "free"}]


def test_run_refuses_execution_when_before_sample_already_drifted(tmp_path):
    m = _mod()
    executed = []

    def sampler(adb, serial):
        return {"accelerometer_rotation": "1", "user_rotation": "0", "wm_user_rotation": "free"}

    def executor(cmd, **kw):
        executed.append(cmd)
        return SimpleNamespace(returncode=0)

    log = tmp_path / "j.jsonl"
    rc = m.run_guarded("adb", "SER", "唤起第三方前", log, ["shell", "input", "tap", "1", "2"], action_id="a1",
                       sampler=sampler, executor=executor)
    assert rc == 2 and executed == []
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and rows[0]["phase"] == "before" and len(rows[0]["drift"]) == 2
    assert rows[0]["read_only"] is True and rows[0]["time"] and rows[0]["action_id"] == "a1"


def test_run_executes_exactly_once_between_before_after_logs_and_flags_adjacent_drift(tmp_path):
    m = _mod()
    events = []
    states = [dict(LOCKED), {"accelerometer_rotation": "1", "user_rotation": "0", "wm_user_rotation": "free"}]

    def sampler(adb, serial):
        events.append("sample")
        return states.pop(0)

    def executor(cmd, **kw):
        events.append("executed")
        assert cmd == ["adb", "-s", "SER", "shell", "monkey", "-p", "pkg", "1"]
        return SimpleNamespace(returncode=0)

    log = tmp_path / "j.jsonl"
    rc = m.run_guarded("adb", "SER", "唤起第三方", log, ["shell", "monkey", "-p", "pkg", "1"], action_id="a2",
                       sampler=sampler, executor=executor)
    assert rc == 4 and events == ["sample", "executed", "sample"] and not states
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert [r["phase"] for r in rows] == ["before", "after"]
    assert rows[0]["drift"] == [] and len(rows[1]["drift"]) == 2 and rows[1]["command_rc"] == 0
    assert rows[0]["action_id"] == rows[1]["action_id"] == "a2" and rows[1]["action"] == "唤起第三方"
    assert all(r["read_only"] is True and r["time"] for r in rows)


def test_run_with_no_drift_returns_original_command_code_and_never_retries(tmp_path):
    m = _mod()
    runs = []
    rc = m.run_guarded("adb", "SER", "点击确认", tmp_path / "j.jsonl", ["shell", "input", "tap", "9", "9"],
                       sampler=lambda a, s: dict(LOCKED), executor=lambda cmd, **kw: (runs.append(cmd) or SimpleNamespace(returncode=0)))
    assert rc == 0 and len(runs) == 1
    rows = [json.loads(x) for x in (tmp_path / "j.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2 and all(not r["drift"] for r in rows)


def test_tool_source_has_no_device_mutation_or_auto_restore_commands():
    src = TOOL.read_text(encoding="utf-8")
    for forbidden in ('"put"', '"delete"', '"accelometer"', '"accelerometer_rotation", "1"', 'wm_user_rotation = "lock 0"', "subprocess.run([adb"):
        if forbidden == "subprocess.run([adb":
            continue
    for forbidden in ('"put"', '"delete"', '"set", "system"', 'wm", "user-rotation", "lock', 'wm", "user-rotation", "free'):
        assert forbidden not in src
    # 仅三个只读query常量；不提供任何恢复/锁定命令选项。
    assert src.count('("accelerometer_rotation"') == 1 and src.count('("wm_user_rotation"') == 1
    for option in ("--restore", "--lock", "--unlock", "--rotate"):
        assert option not in src
