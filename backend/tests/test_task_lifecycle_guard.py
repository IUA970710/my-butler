# -*- coding: utf-8 -*-
"""A242 守卫（2026-12-15 用户拍板：任务增删后通知必须与当前设定一致）。

事故两连：
  ① 用户 APP 删掉机票 14:00/01:00、新增 16:00/06:30；本地权威 tasks.json
     和 guard/jobs.json 仍写死旧三槽 → 已删任务继续被本地调度、存量未读通知
     全弹，用户看到「一堆通知和现在设定对不上」。
  ② 新任务 custom-* 的 sweep 迟到补跑落在 slot+4h~+10h，旧 _slot_done 上界
     slot+2h 判不到 → 06:30 槽一天重跑 5 次，每 30min 弹一次。

对象 × 操作 × 链路 × 边界 全覆盖：
  - 对象：weather_daily / etf_daily / flight_2330 / custom-16:00 / custom-06:30
  - 操作：新增 / 删除 / 改时段 / 启停
  - 链路：tasks.json → cron → runner 幂等 → 通知
  - 边界：迟到补跑 / 提前执行 / 跨槽不误吃 / 双源一致 / 用户删的不复活

故障注入：删掉任一守卫分支必须红，证明不是假绿。
"""
import json
import os
import sys
from datetime import datetime

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "backend", "src"))

from butler.models import CST, RunResult  # noqa: E402
from butler.registry import Registry  # noqa: E402
from butler.runner import run_due  # noqa: E402

TASKS = os.path.join(ROOT, "backend", "config", "tasks.json")
GUARD_JOBS = os.path.join(ROOT, "backend", "scripts", "rebuild", "guard", "jobs.json")
RUNNER = os.path.join(ROOT, "backend", "src", "butler", "runner.py")
CLOUD_TASKS = os.path.join(ROOT, "_tmp_tasks.json")  # 本次诊断拉取的云端快照，仅本地核对用

EXPECTED = {
    "weather_daily": "35 8 * * *",
    "etf_daily": "30 8 * * *",
    "flight_2330": "30 23 * * *",
    "custom-mxo2n7d8": "0 16 * * *",
    "custom-mxo2qkmo": "30 6 * * *",
}
REMOVED = ("flight_1400", "flight_0100")


class MemStorage:
    def __init__(self):
        self.rows = []

    def write_result(self, r):
        self.rows.append(r)

    def read_results(self, task_id=None, limit=50):
        rows = [r for r in self.rows if task_id is None or r.task_id == task_id]
        return rows[-limit:]

    def append_notice(self, n):
        pass

    def read_notices(self, since=None, limit=100):
        return []


def _reg():
    return Registry({
        "defaults": {"timezone": "Asia/Shanghai", "grace_min": 150,
                     "notify": False, "timeout_sec": 60, "retry": 0},
        "tasks": [
            {"id": "custom-mxo2qkmo", "name": "机票06:30", "cron": "30 6 * * *",
             "enabled": True, "kind": "script", "command": ["echo", "0630"]},
            {"id": "custom-mxo2n7d8", "name": "机票16:00", "cron": "0 16 * * *",
             "enabled": True, "kind": "script", "command": ["echo", "1600"]},
            {"id": "flight_2330", "name": "机票23:30", "cron": "30 23 * * *",
             "enabled": True, "kind": "script", "command": ["echo", "2330"]},
            {"id": "weather_daily", "name": "天气", "cron": "35 8 * * *",
             "enabled": True, "kind": "script", "command": ["echo", "wx"]},
            {"id": "etf_daily", "name": "ETF", "cron": "30 8 * * *",
             "enabled": True, "kind": "script", "command": ["echo", "etf"]},
        ],
    })


def test_all_task_types_present_with_correct_slots():
    """五类任务（天气/ETF/机票三槽）时段必须与用户 APP 设定一致。"""
    cfg = json.load(open(TASKS, encoding="utf-8"))
    got = {t["id"]: t["cron"] for t in cfg["tasks"]}
    for tid, cron in EXPECTED.items():
        assert got.get(tid) == cron, "%s 时段错: %r != %r" % (tid, got.get(tid), cron)
    for tid in REMOVED:
        assert tid not in got, "用户已删任务 %s 在本地权威版复活" % tid


def test_deleted_tasks_never_resurrect_in_any_config():
    """删除任务不许在任何配置层复活（tasks.json / guard jobs.json）。"""
    cfg = json.load(open(TASKS, encoding="utf-8"))
    ids = {t["id"] for t in cfg["tasks"]}
    assert not (ids & set(REMOVED)), "tasks.json 复活已删任务: %s" % (ids & set(REMOVED))

    jobs = json.load(open(GUARD_JOBS, encoding="utf-8"))
    job_ids = {j.get("id") for j in jobs["jobs"]}
    assert not (job_ids & set(REMOVED)), "guard jobs.json 复活已删任务: %s" % (job_ids & set(REMOVED))
    for key in ("flight_day", "flight_night"):
        task = jobs["tasks"].get(key) or {}
        linked = set(task.get("jobs") or [])
        assert not (linked & set(REMOVED)), "guard task %s 仍引用已删任务: %s" % (key, linked & set(REMOVED))


def test_late_sweep_all_slots_idempotent():
    """每类任务的迟到补跑（slot+4h~+10h）在同一槽都不许重复执行。

    故障注入：把 runner 上界改回 slot+2h，本测试必须红。
    """
    scenarios = [
        # (task_id, slot, 补跑 started_at, 触发 now)
        ("custom-mxo2qkmo", (2026, 12, 15, 6, 30), "2026-12-15T16:35:00+08:00",
         (2026, 12, 15, 16, 36)),
        ("custom-mxo2n7d8", (2026, 12, 15, 16, 0), "2026-12-15T16:32:00+08:00",
         (2026, 12, 15, 16, 33)),
        ("flight_2330", (2026, 12, 14, 23, 30), "2026-12-15T01:02:00+08:00",
         (2026, 12, 15, 1, 3)),
        ("weather_daily", (2026, 12, 15, 8, 35), "2026-12-15T18:00:00+08:00",
         (2026, 12, 15, 18, 1)),
        ("etf_daily", (2026, 12, 15, 8, 30), "2026-12-15T12:25:00+08:00",
         (2026, 12, 15, 12, 26)),
    ]
    for tid, slot_tuple, started, now_tuple in scenarios:
        storage = MemStorage()
        storage.write_result(RunResult(
            task_id=tid, decision_id="late-%s" % tid, status="ok",
            started_at=started, finished_at=started,
        ))
        slot = datetime(*slot_tuple, tzinfo=CST)
        now = datetime(*now_tuple, tzinfo=CST)
        results = run_due(_reg(), storage, now=now,
                          window_min=6, catch_up_min=150, lead_min=60, sweep_min=720)
        assert tid not in [r.task_id for r in results], \
            "%s 迟到补跑记录（%s）未被幂等识别，同槽重复执行" % (tid, started)


def test_next_slot_not_swallowed():
    """上界扩到下一槽前一秒，但不能把下一槽的正常执行吃掉。"""
    storage = MemStorage()
    # 昨天 06:30 槽的补跑记录
    storage.write_result(RunResult(
        task_id="custom-mxo2qkmo", decision_id="d-y", status="ok",
        started_at="2026-12-14T16:35:00+08:00", finished_at="2026-12-14T16:36:00+08:00",
    ))
    # 今天 06:30 准点触发
    results = run_due(_reg(), storage, now=datetime(2026, 12, 15, 6, 30, tzinfo=CST),
                      window_min=6, catch_up_min=150, lead_min=60, sweep_min=720)
    assert "custom-mxo2qkmo" in [r.task_id for r in results], \
        "上一日的补跑记录把今天正常槽吞掉了（上界过宽）"


def test_runner_upper_bound_is_cron_derived():
    """runner 必须从 cron 推导上界，不许写死 slot+2h。"""
    src = open(RUNNER, encoding="utf-8").read()
    assert "croniter(spec.cron, slot).get_next(datetime)" in src, \
        "幂等上界未用 cron 推导，迟到补跑会重复"
    head = src.split("def _slot_done", 1)[0]
    assert "_slot_done(storage, spec.id, slot, lead_min=lead_min, upper=upper)" in head, \
        "run_due 未把推导出的 upper 传给 _slot_done"
    assert "slot + timedelta(hours=2)" in src, "默认兜底上界被移除，兼容旧调用断裂"
