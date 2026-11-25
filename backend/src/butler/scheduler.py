"""调度决策：判断任务是否到期、是否漏跑，生成决策ID。

设计原则：Smart Scheduler, Dumb Executor。
调度器负责所有判断（cron、漏跑、超时窗口、幂等），执行器只管跑命令。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from croniter import croniter

from .models import CST, TaskSpec, iso, now_cst
from .observability import info, warn


def due_tasks(registry, now: datetime | None = None, window_min: int = 15) -> list[TaskSpec]:
    """返回当前时间窗口内应该执行的任务（CronTrigger 风格）。"""
    now = (now or now_cst()).astimezone(CST)
    due: list[TaskSpec] = []
    for spec in registry.enabled():
        try:
            prev = croniter(spec.cron, now).get_prev(datetime)
        except (ValueError, KeyError) as exc:
            warn("invalid_cron", task_id=spec.id, cron=spec.cron, error=str(exc))
            continue
        delta = (now - prev).total_seconds() / 60.0
        if 0 <= delta <= window_min:
            due.append(spec)
    return due


def is_missed(spec: TaskSpec, last_run: datetime | None, now: datetime | None = None) -> tuple[bool, float]:
    """判断任务是否漏跑（超过预期间隔 + grace 仍未运行）。"""
    now = (now or now_cst()).astimezone(CST)
    if last_run is None:
        return False, 0.0
    try:
        itr = croniter(spec.cron, now)
        prev = itr.get_prev(datetime)
        interval = (prev - itr.get_prev(datetime)).total_seconds() / 3600.0
    except (ValueError, KeyError):
        interval = 24.0
    grace_h = spec.grace_min / 60.0
    elapsed_h = (now - last_run.astimezone(CST)).total_seconds() / 3600.0
    threshold = interval + grace_h
    return elapsed_h > threshold, elapsed_h


def schedule_report(registry) -> list[dict]:
    """输出所有任务的下次执行时间，供 APP 展示和人工核对。"""
    now = now_cst()
    rows = []
    for spec in registry.all():
        try:
            nxt = croniter(spec.cron, now).get_next(datetime)
            next_str = iso(nxt)
        except (ValueError, KeyError):
            next_str = "INVALID"
        rows.append({
            "id": spec.id,
            "name": spec.name,
            "enabled": spec.enabled,
            "cron": spec.cron,
            "next_run": next_str,
            "tags": spec.tags,
        })
    info("schedule_report", task_count=len(rows))
    return rows
