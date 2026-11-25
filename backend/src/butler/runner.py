"""统一入口：把调度、执行、通知串成一次完整流水线。"""
from __future__ import annotations

from datetime import datetime

from .executor import execute
from .models import RunResult, TaskSpec, new_decision_id, now_cst
from .observability import info, warn
from .registry import Registry
from .scheduler import due_tasks, is_missed
from .storage import Storage


def run_due(registry: Registry, storage: Storage, now: datetime | None = None,
            window_min: int = 15, dry_run: bool = False) -> list[RunResult]:
    """执行一次调度周期：找出到期任务 -> 逐个执行 -> 落盘 + 通知。"""
    now = now or now_cst()
    decisions = due_tasks(registry, now=now, window_min=window_min)
    info("pipeline_start", due_count=len(decisions), window_min=window_min, dry_run=dry_run)
    results: list[RunResult] = []
    for spec in decisions:
        last = _last_success(storage, spec.id)
        missed, hours = is_missed(spec, last, now=now)
        result = execute(spec, storage, missed=missed, dry_run=dry_run)
        results.append(result)
    info("pipeline_done", executed=len(results))
    return results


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
            try:
                return datetime.fromisoformat(row.finished_at or row.started_at)
            except ValueError:
                continue
    return None
