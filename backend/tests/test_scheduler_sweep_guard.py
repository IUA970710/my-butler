# -*- coding: utf-8 -*-
"""A77 守卫：整槽漏跑兜底扫描（2026-12-01 23:30 夜间机票断更事故）。

事故：23:30 CST 目标对应 workflow cron `30 14 * * *`（14:30Z lead60），
GitHub 直接丢弃该次调度，当日零 run。catch_up=150 只补"触发了但迟到"，
补不了"整槽从未触发"——必须扫过去 N 分钟所有应跑未跑的槽。

本守卫锁定四条：
  1. 整槽漏跑：sweep=720 能扫回被丢弃的槽（旧 catch_up 抓不到）
  2. 幂等：已成功执行过的槽，sweep 不再重复跑（_slot_done 兜底）
  3. 有界：sweep 只扫过去 N 分钟，不把昨天的槽误抓
  4. workflow 必须带 --sweep 720，且保留原有 --catch-up/--lead/禁邮件
"""
from datetime import datetime
from pathlib import Path

from butler.models import CST
from butler.registry import Registry
from butler.runner import run_due
from butler.scheduler import missed_slots

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "scheduled.yml"


def _registry():
    return Registry({
        "defaults": {"timezone": "Asia/Shanghai", "grace_min": 150,
                     "notify": False, "timeout_sec": 60, "retry": 0},
        "tasks": [
            {"id": "flight_1400", "name": "机票14", "cron": "0 14 * * *", "enabled": True,
             "kind": "script", "command": ["echo", "f14"]},
            {"id": "flight_2330", "name": "机票23:30", "cron": "30 23 * * *", "enabled": True,
             "kind": "script", "command": ["echo", "f2330"]},
        ],
    })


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


def test_missed_slot_sweeps_back_whole_lost_cron():
    """23:30 槽整条漏跑：次日 00:00 触发，sweep=720 必须扫回 23:30 槽。"""
    reg = _registry()
    now = datetime(2026, 12, 2, 0, 0, tzinfo=CST)
    # 旧 catch_up=150 只能覆盖 21:30 之后，抓不到 23:30 之前漏的（对照：必须靠 sweep）
    got = {(s.id, slot.hour, slot.minute) for s, slot in missed_slots(reg, now, 720)}
    assert ("flight_2330", 23, 30) in got, f"sweep 未扫回 23:30 漏跑槽: {got}"
    assert ("flight_1400", 14, 0) in got, f"sweep 未扫回 14:00 槽: {got}"


def test_sweep_is_bounded_by_window():
    """sweep=120 只扫过去 2 小时的槽，不误抓更早的 14:00。"""
    reg = _registry()
    now = datetime(2026, 12, 2, 0, 0, tzinfo=CST)
    got = [s.id for s, _ in missed_slots(reg, now, 120)]
    assert got == ["flight_2330"], f"sweep=120 误抓了更早的槽: {got}"
    assert missed_slots(reg, now, 0) == [], "sweep=0 必须关闭兜底扫描"


def test_sweep_dedup_no_double_execution():
    """已成功跑过的槽，sweep 再扫也不重复执行（幂等靠 _slot_done）。"""
    reg, storage = _registry(), MemStorage()
    # 模拟 23:30 槽已成功执行过（started_at 落在 slot 窗口内）
    from butler.models import RunResult
    storage.write_result(RunResult(
        task_id="flight_2330", decision_id="d1", status="ok",
        started_at="2026-12-01T23:32:00+08:00",
        finished_at="2026-12-01T23:35:00+08:00",
    ))
    results = run_due(reg, storage, now=datetime(2026, 12, 2, 0, 0, tzinfo=CST),
                      window_min=6, sweep_min=720)
    assert "flight_2330" not in [r.task_id for r in results], \
        "已跑过的 23:30 槽被 sweep 重复执行"
    assert "flight_1400" in [r.task_id for r in results], \
        "未跑过的 14:00 槽应被 sweep 补跑"


def test_workflow_enables_sweep_without_breaking_existing_flags():
    """workflow 必须带 --sweep 720，且不破坏 catch-up/lead/禁邮件。"""
    wf = WORKFLOW.read_text(encoding="utf-8")
    assert "--sweep 720" in wf, "workflow 未启用整槽漏跑兜底，事故会复发"
    assert "--catch-up 150" in wf and "--lead 60" in wf, "不得破坏既有补跑/提前补偿"
    assert "--window 6" in wf, "保留正常窗口"
    assert "FLIGHT_NO_MAIL: '1'" in wf and "ETF_NO_MAIL: '1'" in wf, \
        "补跑不得破 A71 全停邮件"
