# -*- coding: utf-8 -*-
"""A315 守卫：云端任务唯一写入方=用户 APP；集合差异只警告，禁止本地覆盖误删。

事故（2026-12-21）：用户 APP 新增 12:00 天气任务 custom-mxwserda，
check_cloud_tasks 判"云端多出任务=APP误写" → 我加 --allow-cloud-drift 用本地
5 项覆盖云端 6 项 → 用户任务被静默删除。根因是把本地副本当权威（A78 云端才权威）。

合同：backend/scripts/cloud_task_authorship_contract.json
"""
import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "backend/scripts/cloud_task_authorship_contract.json"


def _mod():
    spec = importlib.util.spec_from_file_location(
        "check_cloud_tasks", ROOT / "tools" / "check_cloud_tasks.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _local():
    return json.loads((ROOT / "backend/config/tasks.json").read_text(encoding="utf-8"))


def _clone(d):
    return json.loads(json.dumps(d))


def test_contract_registered_and_guard_wired():
    c = json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert c["id"] == "A315-cloud-task-authorship"
    assert "cloud_task_authorship_guard.py" in str(c["guards"])
    pre = (ROOT / "tools/preflight_ci.py").read_text(encoding="utf-8")
    assert "test_cloud_task_authorship_guard.py" in pre, "合同守卫必须挂出包门禁"


def test_user_added_custom_task_only_in_cloud_must_not_block():
    """用户 APP 新增 custom 任务（云端多出）→ 只 WARN，不 BLOCK。"""
    m = _mod()
    local = _local()
    cloud = _clone(local)
    cloud["tasks"].append({"id": "custom-brandnew", "name": "新天气", "cron": "0 12 * * *",
                           "enabled": True, "command": ["x"], "notify": True})
    problems = m.check(local, cloud)
    assert not [p for p in problems if not p.startswith("WARN ")], \
        "用户新增任务被判 BLOCK —— A315 会复发"
    assert any("WARN" in p and "custom-brandnew" in p for p in problems)


def test_user_deleted_custom_task_only_in_local_must_not_block():
    """用户 APP 删除任务（本地陈旧副本仍保留）→ 只 WARN，不补回、不 BLOCK。"""
    m = _mod()
    local = _local()
    cloud = _clone(local)
    victim = next(t["id"] for t in cloud["tasks"] if t["id"].startswith("custom-"))
    cloud["tasks"] = [t for t in cloud["tasks"] if t["id"] != victim]
    problems = m.check(local, cloud)
    assert not [p for p in problems if not p.startswith("WARN ")], \
        "用户删除被判 BLOCK —— 守卫会逼 AI 补回（A75 同款事故）"
    assert any("WARN" in p and victim in p for p in problems)


def test_engineering_field_changed_must_block():
    """故障注入：交集任务 command 被改 → 必须 BLOCK（A58 防线不能丢）。"""
    m = _mod()
    local = _local()
    cloud = _clone(local)
    cloud["tasks"][0]["command"] = ["echo", "hacked"]
    problems = m.check(local, cloud)
    assert any(not p.startswith("WARN ") and "command 被改" in p for p in problems), \
        "工程字段被改未 BLOCK —— A58 防线被削弱"


def test_notify_false_must_block():
    """故障注入：notify=false → 必须 BLOCK（关机后无弹窗）。"""
    m = _mod()
    local = _local()
    cloud = _clone(local)
    cloud["tasks"][0]["notify"] = False
    problems = m.check(local, cloud)
    assert any(not p.startswith("WARN ") and "notify=false" in p for p in problems)


def test_defaults_changed_must_block():
    m = _mod()
    local = _local()
    cloud = _clone(local)
    cloud["defaults"]["notify"] = False
    problems = m.check(local, cloud)
    assert any(not p.startswith("WARN ") and "defaults.notify 被改" in p for p in problems)


def test_drift_message_must_say_sync_from_cloud():
    """故障注入提示语：漂移必须指引'以云端为准同步本地'，不许诱导覆盖。"""
    src = (ROOT / "tools/git_atomic_push.py").read_text(encoding="utf-8")
    assert "以云端为准" in src, "漂移提示未写明以云端为准，会诱导再次覆盖误删"
    assert "同步到本地" in src
    reguard = (ROOT / "backend/tests/test_atomic_push_cloud_drift_guard.py").read_text(encoding="utf-8")
    assert "拒绝覆盖" in reguard


def test_offline_selftest_still_catches_real_damage():
    """回归：A58 自检仍须抓到真异常，不被 A315 放宽误伤。"""
    m = _mod()
    local = _local()
    found = m.check(local, m._bad_sample(local))
    assert any(not p.startswith("WARN ") for p in found)


def test_recovered_task_present_with_original_definition():
    """恢复的 12:00 天气任务必须原样存在（id/cron/command 不变）。"""
    local = _local()
    t = next((x for x in local["tasks"] if x["id"] == "custom-mxwserda"), None)
    assert t, "用户 12:00 天气任务仍缺失（A315 未恢复）"
    assert t["cron"] == "0 12 * * *"
    assert t["enabled"] is True
    assert "build_report.py" in " ".join(t["command"])
    assert "weather" in t["tags"]
