# -*- coding: utf-8 -*-
"""GitHub Actions 漏跑补执行守卫（2026-11-29 P0 断更事故）。

事故：scheduled.yml 的 cron 实测延迟 ~80 分钟才触发，但 `run --window 6`
只接受距 cron 槽 6 分钟内的任务 → delta=80>6 → due_count=0 整天空跑，
etf/weather/flight 通知与报告全部断更，APP 执行动态空、无弹窗。

修法：新增有界 catch_up 窗口（150 分钟 = config grace_min），迟到触发
仍能识别本该执行的槽；幂等由 _slot_done 保证，不重复执行。

本守卫锁定四条：
  1. 延迟 80 分钟：window=6 抓不到，catch_up=150 能补到同一槽
  2. 有界：catch_up=150 不会把 14:00→20:00 跨时段任务误抓（防错误补跑）
  3. 幂等：迟到触发与后续触发落在同一槽只执行一次
  4. workflow 必须用 --catch-up 150，且云端不发邮件（B13 冻结链）
"""
from pathlib import Path

from butler.models import CST
from butler.registry import Registry
from butler.runner import run_due
from butler.scheduler import due_tasks_with_slot
from datetime import datetime

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "scheduled.yml"
TASKS_CFG = ROOT / "backend" / "config" / "tasks.json"


def _registry():
    return Registry({
        "defaults": {"timezone": "Asia/Shanghai", "grace_min": 150,
                     "notify": False, "timeout_sec": 60, "retry": 0},
        "tasks": [
            {"id": "etf_daily", "name": "ETF", "cron": "30 8 * * *", "enabled": True,
             "kind": "script", "command": ["echo", "etf"]},
            {"id": "flight_1400", "name": "机票14", "cron": "0 14 * * *", "enabled": True,
             "kind": "script", "command": ["echo", "f14"]},
            {"id": "watchdog", "name": "巡检", "cron": "0 20 * * *", "enabled": True,
             "kind": "script", "command": ["echo", "wd"]},
        ],
    })


def test_late_80min_slot_only_caught_with_catch_up():
    """09:50 CST（延迟 80 分钟触发）：旧窗口空跑，catch_up 补到 08:30 槽。"""
    reg = _registry()
    late = datetime(2026, 11, 29, 9, 50, tzinfo=CST)  # cron 08:30 + 80min
    assert due_tasks_with_slot(reg, now=late, window_min=6) == [], \
        "旧 --window 6 抓不到延迟 80 分钟的槽（复现事故）"
    caught = due_tasks_with_slot(reg, now=late, window_min=6, catch_up_min=150)
    assert [t.id for t, _ in caught] == ["etf_daily"], "catch_up 必须补到 etf 08:30 槽"
    assert caught[0][1].hour == 8 and caught[0][1].minute == 30, \
        "补跑必须用原始 cron 槽（08:30）做幂等键，不是当前时刻"


def test_catch_up_is_bounded_no_cross_slot():
    """09:50 时 catch_up=150 只能补 08:30，不能把 14:00/20:00 误抓成到期。"""
    reg = _registry()
    late = datetime(2026, 11, 29, 9, 50, tzinfo=CST)
    caught = due_tasks_with_slot(reg, now=late, window_min=6, catch_up_min=150)
    assert {t.id for t, _ in caught} == {"etf_daily"}, \
        "150 分钟上限不得误抓 14:00/20:00 跨时段任务"
    # 14:00 触发延迟 80 分钟（15:20）：只补 flight_1400，不误抓 20:00 watchdog
    late2 = datetime(2026, 11, 29, 15, 20, tzinfo=CST)
    caught2 = due_tasks_with_slot(reg, now=late2, window_min=6, catch_up_min=150)
    assert {t.id for t, _ in caught2} == {"flight_1400"}


def test_catch_up_slot_dedup_no_double_execution():
    """迟到触发补跑后，后续触发落在同槽 _slot_done 必须挡住重复执行。"""
    class MemStorage:
        def __init__(self):
            self.rows = []
            self.notices = []

        def write_result(self, r):
            self.rows.append(r)

        def read_results(self, task_id=None, limit=50):
            rows = [r for r in self.rows if task_id is None or r.task_id == task_id]
            return rows[-limit:]

        def append_notice(self, n):
            self.notices.append(n)

        def read_notices(self, since=None, limit=100):
            return self.notices[-limit:]

    reg, storage = _registry(), MemStorage()
    # 08:30 槽延迟到 09:50 触发 → 补跑一次
    first = run_due(reg, storage, now=datetime(2026, 11, 29, 9, 50, tzinfo=CST),
                    window_min=6, catch_up_min=150)
    assert [r.task_id for r in first] == ["etf_daily"]
    # 同一槽再来一次（GitHub 重复触发）→ 幂等挡住，不重复执行
    second = run_due(reg, storage, now=datetime(2026, 11, 29, 9, 55, tzinfo=CST),
                     window_min=6, catch_up_min=150)
    assert second == [], "同一 cron 槽只执行一次"
    assert len(storage.read_results("etf_daily")) == 1


def test_workflow_uses_catch_up_and_keeps_mail_frozen():
    """workflow 必须带 --catch-up 150，且云端发信开关保持关闭（B13）。"""
    wf = WORKFLOW.read_text(encoding="utf-8")
    assert "--catch-up 150" in wf, "workflow 未启用漏跑补执行，事故会复发"
    assert "--window 6" in wf, "保留正常窗口 6 分钟，catch-up 只兜迟到触发"
    assert "ETF_NO_MAIL: '1'" in wf, "云端必须继续禁发 ETF 邮件（B13 冻结链）"
    cfg = TASKS_CFG.read_text(encoding="utf-8")
    import json
    tasks = json.loads(cfg)["tasks"]
    for t in tasks:
        if t["id"] == "weather_daily":
            assert "--send" not in " ".join(t["command"]), \
                "云端 weather 命令不得带 --send，否则补跑会重复发信（破 B13）"


# ===== A41 提前补偿（2026-11-29）：让通知回到设定时间附近 =====

def test_lead_slot_catches_future_slot_early():
    """13:56 CST（workflow 提前 60 分钟后触发）应识别 14:00 未来槽提前执行。"""
    reg = _registry()
    early = datetime(2026, 11, 29, 13, 56, tzinfo=CST)  # 目标 14:00 前 4 分钟
    assert due_tasks_with_slot(reg, now=early, window_min=6, catch_up_min=150) == [], \
        "无 lead 时未来槽抓不到（对照）"
    led = due_tasks_with_slot(reg, now=early, window_min=6, catch_up_min=150, lead_min=60)
    assert [t.id for t, _ in led] == ["flight_1400"], "lead 必须识别 14:00 未来槽"
    assert led[0][1].hour == 14 and led[0][1].minute == 0, \
        "提前执行的幂等键必须是目标槽 14:00，不是 now=13:56"


def test_lead_is_bounded_no_cross_slot():
    """lead=60 只能提前 60 分钟内的槽，不误抓 14:00→20:00 跨时段。"""
    reg = _registry()
    at13 = datetime(2026, 11, 29, 13, 0, tzinfo=CST)  # 距 14:00 正好 60 分
    caught = due_tasks_with_slot(reg, now=at13, window_min=6, catch_up_min=150, lead_min=60)
    assert [t.id for t, _ in caught] == ["flight_1400"], \
        "13:00 只应提前抓 14:00，不得把 20:00 watchdog 也抓进来"
    # 19:01 只应抓 20:00 巡检
    at19 = datetime(2026, 11, 29, 19, 1, tzinfo=CST)
    caught2 = due_tasks_with_slot(reg, now=at19, window_min=6, catch_up_min=150, lead_min=60)
    assert [t.id for t, _ in caught2] == ["watchdog"]


def test_lead_execution_dedup_with_later_real_slot():
    """提前跑过 14:00 槽后，14:56 真实触发（catch-up 命中同槽）不得重复执行。"""
    class MemStorage2:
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

    reg, storage = _registry(), MemStorage2()
    # 13:56 提前执行 14:00 槽
    first = run_due(reg, storage, now=datetime(2026, 11, 29, 13, 56, tzinfo=CST),
                    window_min=6, catch_up_min=150, lead_min=60)
    assert [r.task_id for r in first] == ["flight_1400"], "提前执行 14:00 槽"
    # 14:56 GitHub 延迟触发，catch_up 命中同一 14:00 槽 → 幂等挡住
    second = run_due(reg, storage, now=datetime(2026, 11, 29, 14, 56, tzinfo=CST),
                     window_min=6, catch_up_min=150, lead_min=60)
    assert second == [], "提前执行与后续同槽触发只跑一次"
    assert len(storage.read_results("flight_1400")) == 1


def test_workflow_cron_prepared_by_60min_and_lead_flag():
    """workflow 触发时刻必须提前 60 分钟并带 --lead 60，否则通知仍晚 1 小时。"""
    wf = WORKFLOW.read_text(encoding="utf-8")
    assert "--lead 60" in wf, "workflow 未启用提前补偿，通知会晚 56 分钟"
    # 机票① 目标 14:00 -> 触发 13:00 CST = 05:00 UTC
    assert "cron: '0 5 * * *'" in wf, "机票 14:00 槽未提前到 05:00 UTC 触发"
    assert "cron: '0 6 * * *'" not in wf, "不得残留未提前的 06:00 UTC 触发"
    # A36 不破：catch-up 与 window 仍在
    assert "--catch-up 150" in wf and "--window 6" in wf
