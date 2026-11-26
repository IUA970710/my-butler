"""统一入口：把调度、执行、通知串成一次完整流水线。"""
from __future__ import annotations

from datetime import datetime, timedelta

from .executor import execute
from .models import RunResult, TaskSpec, now_cst
from .timeutil import parse_iso
from .observability import info, warn
from .registry import Registry
from .scheduler import due_tasks_with_slot, is_missed
from .storage import Storage


def run_due(registry: Registry, storage: Storage, now: datetime | None = None,
            window_min: int = 15, dry_run: bool = False) -> list[RunResult]:
    """执行一次调度周期：找出到期任务 -> 去重 -> 逐个执行 -> 落盘 + 通知。"""
    now = now or now_cst()
    decisions = due_tasks_with_slot(registry, now=now, window_min=window_min)
    info("pipeline_start", due_count=len(decisions), window_min=window_min, dry_run=dry_run)
    results: list[RunResult] = []
    for spec, slot in decisions:
        if _slot_done(storage, spec.id, slot):
            info("duplicate_slot_skipped", task_id=spec.id, slot=slot.isoformat())
            continue
        last = _last_success(storage, spec.id)
        missed, hours = is_missed(spec, last, now=now)
        result = execute(spec, storage, missed=missed, dry_run=dry_run, now=now)
        results.append(result)
    info("pipeline_done", executed=len(results))
    return results


def _slot_done(storage: Storage, task_id: str, slot: datetime) -> bool:
    """同一 cron 时间槽已有成功记录则跳过，避免相邻触发窗口重复执行。"""
    if slot is None:
        return False
    try:
        rows = storage.read_results(task_id, limit=100)
    except Exception:
        return False
    for row in rows:
        if row.status != "ok":
            continue
        started = parse_iso(row.started_at)
        if started is None:
            continue
        if started.tzinfo is None and slot.tzinfo is not None:
            started = started.replace(tzinfo=slot.tzinfo)
        if slot <= started <= slot + timedelta(hours=2):
            return True
    return False


def run_one(registry: Registry, storage: Storage, task_id: str,
            dry_run: bool = False, force: bool = False) -> RunResult | None:
    """手动执行单个任务（调试用）。"""
    spec = registry.get(task_id)
    if spec is None:
        warn("task_not_found", task_id=task_id)
        return None
    if not spec.enabled and not force:
        warn("task_disabled", task_id=task_id)
        return None
    last = _last_success(storage, spec.id)
    missed, _ = is_missed(spec, last)
    return execute(spec, storage, missed=missed, dry_run=dry_run)


def _last_success(storage: Storage, task_id: str) -> datetime | None:
    rows = storage.read_results(task_id, limit=100)
    for row in rows:
        if row.status == "ok":
            parsed = parse_iso(row.finished_at or row.started_at)
            if parsed is not None:
                return parsed
    return None
