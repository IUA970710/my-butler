"""统一入口：把调度、执行、通知串成一次完整流水线。"""
from __future__ import annotations

from datetime import datetime, timedelta

from croniter import croniter

from .executor import execute
from .models import RunResult, TaskSpec, now_cst
from .timeutil import parse_iso
from .observability import info, warn
from .registry import Registry
from .scheduler import due_tasks_with_slot, is_missed, missed_slots
from .storage import Storage


def run_due(registry: Registry, storage: Storage, now: datetime | None = None,
            window_min: int = 15, dry_run: bool = False,
            catch_up_min: int = 0, lead_min: int = 0,
            sweep_min: int = 0, punctual_wait_min: int = 0) -> list[RunResult]:
    """执行一次调度周期：找出到期任务 -> 去重 -> 逐个执行 -> 落盘 + 通知。

    catch_up_min>0 时放宽到期窗口，让 GitHub Actions 延迟触发仍能补跑
    本该执行的槽；lead_min>0 时识别未来槽提前执行，让通知回到设定时间附近；
    sweep_min>0 时额外扫过去 N 分钟"整槽漏跑"的槽（GitHub cron 丢弃整次调度时
    唯一的兜底）。三种情况下幂等都由 _slot_done 保证，不重复执行同一槽。

    punctual_wait_min>0（A114 准点让路）：原生 GitHub cron 本身也有 40–80 分钟
    延迟，排程提前 60 分钟后，若实际只延迟 50 分钟，就会在目标前约 10 分钟
    被 lead_min 判成"提前执行"而抢跑写通知，占住槽幂等 → 真正准点的外部通道
    （cron-job.org）到达时被跳过，用户反而提前收到。设此参数后，距槽 >
    punctual_wait_min 分钟的提前执行一律跳过（记 punctual_yield 日志），把
    通知权让给准点通道；距槽 <=N 分钟视为临近准点，照常执行保证不漏。
    只对"提前"分支生效，catch_up（迟到）与 sweep（整槽漏跑）不受影响。
    """
    now = now or now_cst()
    decisions = due_tasks_with_slot(registry, now=now, window_min=window_min,
                                    catch_up_min=catch_up_min, lead_min=lead_min)
    if sweep_min > 0:
        decisions = decisions + missed_slots(registry, now, sweep_min)
        # 同一 (task, slot) 可能因 catch_up 与 sweep 同时命中，去重
        seen: set[tuple[str, str]] = set()
        uniq = []
        for spec, slot in decisions:
            key = (spec.id, slot.isoformat())
            if key not in seen:
                seen.add(key)
                uniq.append((spec, slot))
        decisions = uniq
    info("pipeline_start", due_count=len(decisions), window_min=window_min,
         catch_up_min=catch_up_min, lead_min=lead_min, sweep_min=sweep_min,
         dry_run=dry_run)
    results: list[RunResult] = []
    for spec, slot in decisions:
        # A114 准点让路：原生兜底通道在目标前 >N 分钟触发时，主动跳过，
        # 把通知写入权留给准点通道（cron-job.org）。不写 result、不占幂等，
        # 准点通道到达时能正常执行。catch_up/sweep 的 slot<=now 不受影响。
        if punctual_wait_min > 0 and slot > now:
            ahead_min = (slot - now).total_seconds() / 60.0
            if ahead_min > punctual_wait_min:
                info("punctual_yield", task_id=spec.id, slot=slot.isoformat(),
                     ahead_min=round(ahead_min, 1), limit_min=punctual_wait_min)
                continue
        # 提前执行时 started_at 早于 slot，_slot_done 需按 lead_min 放宽下界，
        # 否则提前跑过一次后，后续同槽触发会因下界不匹配而重复执行。
        # A242：幂等上界从 slot+2h 改为「下一个 cron 槽前一秒」。
        # 旧上界只覆盖 slot+2h，而 30min 兜底 sweep 的迟到补跑常落在 slot+4h~+10h
        #（实测 06:30 槽在 10:31/12:25/14:11/14:30/16:35 各跑一次），补跑记录
        # 落在上界外 → 被当成未执行 → 每 30min 重复弹通知。
        # 用 cron 推导下一槽作上界：既覆盖任意迟到补跑，又不会把下一次正常槽
        # 误判为本次已执行（下界仍是 slot-lead_min）。
        try:
            next_slot = croniter(spec.cron, slot).get_next(datetime)
            upper = next_slot - timedelta(seconds=1)
        except (ValueError, KeyError):
            # cron 非法时退回当日 23:59:59，保证日频任务当天不重复
            upper = slot.replace(hour=23, minute=59, second=59, microsecond=0)
        if _slot_done(storage, spec.id, slot, lead_min=lead_min, upper=upper):
            info("duplicate_slot_skipped", task_id=spec.id, slot=slot.isoformat())
            continue
        last = _last_success(storage, spec.id)
        missed, hours = is_missed(spec, last, now=now)
        result = execute(spec, storage, missed=missed, dry_run=dry_run, now=now)
        results.append(result)
    info("pipeline_done", executed=len(results))
    return results


def _slot_done(storage: Storage, task_id: str, slot: datetime,
               lead_min: int = 0, upper: datetime | None = None) -> bool:
    """同一 cron 时间槽已有成功记录则跳过，避免相邻触发窗口重复执行。

    lead_min>0 时下界放宽到 slot-lead_min：提前补偿执行时 started_at 会早于
    slot（如 13:56 跑 14:00 槽），不放宽会被当成"未执行"而重复跑。

    A242：upper 默认 slot+2h（旧行为，兼容既有调用）；run_due 传入「下一槽前
    一秒」覆盖迟到补跑。上界必须随 cron 间隔推导，不能写死小时数——日频任务
    的 sweep 补跑常落在 slot+4h~+10h，写死 2h 会让同一槽被反复重跑。
    """
    if slot is None:
        return False
    try:
        rows = storage.read_results(task_id, limit=100)
    except Exception:
        return False
    lower = slot - timedelta(minutes=lead_min)
    upper = upper or (slot + timedelta(hours=2))
    for row in rows:
        if row.status != "ok":
            continue
        started = parse_iso(row.started_at)
        if started is None:
            continue
        if started.tzinfo is None and slot.tzinfo is not None:
            started = started.replace(tzinfo=slot.tzinfo)
        if lower <= started <= upper:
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
