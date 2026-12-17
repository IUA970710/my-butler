# -*- coding: utf-8 -*-
"""A100 守卫（2026-12-02 用户拍板 cron-job.org 根治 GitHub 定时延迟）：

GitHub 官方承认 schedule 是低优先级队列、延迟 10-60min、整槽可能被丢弃，
自托管 runner 也无效（排队在 GitHub 侧）。根治=把时钟移出 GitHub：
cron-job.org 按目标时刻准点调 workflow_dispatch（trigger_source=external），
原生 schedule 全套兜底不动。

锁四条回归（行为断言为主）：
  1. workflow_dispatch 有 trigger_source 输入，且 Run due tasks 有 external 分支；
  2. external 分支走 run_due(带lead60)、不用 run_one --force（无幂等会双弹）；
  3. 双向幂等：原生提前先跑 / 外部准点先跑，同槽都被 _slot_done 挡住；
  4. external 分支不带 catch_up/sweep（那是原生兜底职责，避免抢跑旧槽）。
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))
WF = ROOT / ".github" / "workflows" / "scheduled.yml"


def _wf() -> str:
    return WF.read_text(encoding="utf-8")


def test_workflow_has_external_trigger_input():
    wf = _wf()
    assert "trigger_source:" in wf, "缺 trigger_source 输入，cron-job.org 无法标记准点主触发"
    assert "TRIGGER_SOURCE" in wf, "缺 TRIGGER_SOURCE 环境变量传递"


def test_external_branch_uses_run_due_with_lead60():
    wf = _wf()
    assert '"$TRIGGER_SOURCE" = "external"' in wf, "缺 external 触发分支"
    # A255：external 分支同样加 --punctual-wait 3（挡相邻槽触发连带抢跑未来槽），
    # 准点自身 ahead≈0 不受影响。
    assert "python -m butler.cli run --window 6 --catch-up 0 --lead 60 --sweep 0 --punctual-wait 3" in wf, \
        "external 分支必须走 run_due + lead60 + punctual-wait（幂等窗口与原生对齐且不抢跑）"


def test_external_branch_not_run_one_force():
    """external 分支绝不能走 run_one --force——该路径无槽幂等，会与原生双弹。"""
    wf = _wf()
    ext = wf.split('"$TRIGGER_SOURCE" = "external"')[1].split("elif")[0]
    assert "run_one" not in ext and "--task" not in ext and "--force" not in ext, \
        "external 分支走了无幂等的 run_one"


def test_external_branch_no_catchup_no_sweep():
    """external 准点触发不需要迟到/漏槽补偿——那是原生兜底的职责。"""
    wf = _wf()
    ext = wf.split('python -m butler.cli run --window 6 --catch-up 0 --lead 60 --sweep 0 --punctual-wait 3')[1][:200]
    assert "--sweep 720" not in ext, "external 分支不应重复扫漏槽"


def _store_with_run(started):
    from butler.models import RunResult
    from butler.storage import Storage

    class MemStore(Storage):
        def __init__(self):
            self.rows = []
        def read_results(self, task_id=None, limit=50):
            return [r for r in self.rows if task_id is None or r.task_id == task_id]
        def write_result(self, r):
            self.rows.append(r)

    st = MemStore()
    st.rows.append(RunResult(task_id="etf_daily", decision_id="d", status="ok",
                             started_at=started.isoformat(), missed=False))
    return st


def test_bidirectional_idempotency_no_double_notify():
    """两路都用 lead60 后，原生先跑/外部先跑，同槽都被挡住。"""
    from butler.models import CST
    from butler.runner import _slot_done
    slot = datetime(2026, 12, 2, 8, 30, tzinfo=CST)
    for label, started in [
        ("原生提前25分先跑", slot - timedelta(minutes=25)),
        ("外部准点先跑", slot),
        ("原生提前60分边界", slot - timedelta(minutes=60)),
    ]:
        st = _store_with_run(started)
        assert _slot_done(st, "etf_daily", slot, lead_min=60), \
            "%s 未被幂等挡住——会双弹" % label


# ---- A120：准点优先，删除 A98「±20min 容差」验收口径（2026-12-05 用户拍板） ----

def _punctual_jobs():
    import json
    sys.path.insert(0, str(ROOT / "tools"))
    import sync_cronjobs as sc
    tasks = json.loads((ROOT / "backend" / "config" / "tasks.json").read_text(encoding="utf-8"))["tasks"]
    active = [t for t in tasks if t.get("enabled", True)]
    jobs = sc._desired_jobs(active, "dummy-pat")
    expected = {}
    for t in active:
        slot = sc.parse_daily_slot(t.get("cron", ""))
        if slot:
            expected[slot] = t["id"]
    return sc, jobs, expected


def _a120_offset_problems(jobs, expected) -> list:
    """纯函数：准点 job 与任务 cron 有任何偏移/缺失/时区错都报出（空=健康）。"""
    problems = []
    if set(jobs) != set(expected):
        problems.append("slot-mismatch: jobs=%s expected=%s" % (set(jobs), set(expected)))
    for slot, job in jobs.items():
        sch = job["schedule"]
        if sch["hours"] != [slot[0]] or sch["minutes"] != [slot[1]]:
            problems.append("offset at %s: %s:%s" % (slot, sch["hours"], sch["minutes"]))
        if sch["timezone"] != "Asia/Shanghai":
            problems.append("timezone at %s: %s" % (slot, sch["timezone"]))
    return problems


def test_a120_punctual_dispatch_slot_equals_task_cron():
    """A120：准点通道触发时刻必须严格等于 APP 设定的任务 cron，不许人为提前/延后。

    这是「尽量贴近设定时间」的机制保证——cron-job.org job 的 hours/minutes
    直接取 tasks.json 的 cron，不经 refresh job 那种 +10min 偏移。
    A98 的 ±20min 不再当合格线；catch_up/sweep 只保"不漏"，不参与准点验收。
    """
    _, jobs, expected = _punctual_jobs()
    assert expected, "tasks.json 无可用日频任务，准点守卫失去意义"
    assert _a120_offset_problems(jobs, expected) == [], \
        "准点通道时刻与任务设定不符：%s" % _a120_offset_problems(jobs, expected)


def test_a120_fault_injection_offset_must_go_red():
    """故障注入：给准点 job 人为加 -5min 偏移，A120 检查必须报红（证明非假绿）。"""
    import copy
    _, jobs, expected = _punctual_jobs()
    assert _a120_offset_problems(jobs, expected) == [], "基线不健康，故障注入无意义"
    broken = copy.deepcopy(jobs)
    slot0 = next(iter(broken))
    broken[slot0]["schedule"]["minutes"] = [(slot0[1] - 5) % 60]
    problems = _a120_offset_problems(broken, expected)
    assert problems and any("offset" in p for p in problems), \
        "故障注入未报红，A120 准点守卫是假绿"
