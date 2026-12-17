"""调度决策：判断任务是否到期、是否漏跑，生成决策ID。

设计原则：Smart Scheduler, Dumb Executor。
调度器负责所有判断（cron、漏跑、超时窗口、幂等），执行器只管跑命令。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from croniter import croniter

from .models import CST, TaskSpec, iso, now_cst
from .observability import info, warn


def due_tasks_with_slot(
    registry, now: datetime | None = None, window_min: int = 15,
    catch_up_min: int = 0, lead_min: int = 0,
) -> list[tuple[TaskSpec, datetime]]:
    """返回当前窗口内到期任务及其对应的 cron 时间槽。

    时间槽用于幂等判定：相邻两次 Actions 触发落在同一时间槽时只执行一次。

    catch_up_min（2026-11-29 漏跑补执行）：
      GitHub Actions cron 实测延迟可达 80 分钟，旧逻辑只认 window_min=6
      分钟内的槽，延迟后 delta=80>6 → due_count=0 整天空跑，APP 断更。
      设置 catch_up_min>0 时，把接受范围放宽到 [0, catch_up_min]，
      迟到触发仍能识别并补跑它本该执行的那个槽。
      上限取 config 的 grace_min=150：足够覆盖 80 分钟延迟，
      又不会把 14:00→20:00 这类跨时段任务误抓成到期。
      默认 0 保持旧行为，既有测试与调用不受影响。

    lead_min（2026-11-29 提前补偿）：
      GitHub cron 延迟不可控，光靠 catch_up 只能"迟到补跑"，通知仍晚 56 分钟。
      把 workflow 触发时刻提前 lead_min（=60 分钟）后，触发落在目标槽之前，
      此时需要识别"未来的槽"并提前执行，才能让通知回到设定时间附近。
      幂等键仍用目标槽本身（不是 now），配合 _slot_done 的提前容忍，
      保证提前执行与后续同槽触发只跑一次。默认 0 不改旧行为。
    """
    now = (now or now_cst()).astimezone(CST)
    limit = max(window_min, catch_up_min)
    due: list[tuple[TaskSpec, datetime]] = []
    # croniter 的 get_prev 是严格小于：now 恰好落在整点（如 20:00:00）时会把
    # 昨天同一时刻当前 prev、把明天当 next，导致 window/lead 都判不到。
    # 统一加 1 秒基准，让恰好整点也能命中当天的槽（+1s 后 prev=当天槽）。
    probe = now + timedelta(seconds=1)
    for spec in registry.enabled():
        try:
            itr = croniter(spec.cron, probe)
            prev = itr.get_prev(datetime)
        except (ValueError, KeyError) as exc:
            warn("invalid_cron", task_id=spec.id, cron=spec.cron, error=str(exc))
            continue
        delta = (now - prev).total_seconds() / 60.0
        if -1 / 60 <= delta <= limit:  # 容忍 1 秒基准带来的微小负值（整点命中）
            if delta > window_min:
                info("catch_up_slot", task_id=spec.id, slot=prev.isoformat(),
                     late_min=round(delta, 1), limit_min=limit)
            due.append((spec, prev))
            continue
        # 提前补偿：now 落在目标槽之前 lead_min 分钟内 → 提前执行该槽
        if lead_min > 0:
            try:
                nxt = croniter(spec.cron, probe).get_next(datetime)
            except (ValueError, KeyError):
                continue
            ahead = (nxt - now).total_seconds() / 60.0
            if 0 < ahead <= lead_min:
                info("lead_slot", task_id=spec.id, slot=nxt.isoformat(),
                     ahead_min=round(ahead, 1), limit_min=lead_min)
                due.append((spec, nxt))
    return due


def due_tasks(registry, now: datetime | None = None, window_min: int = 15) -> list[TaskSpec]:
    """兼容旧调用：只返回任务列表。"""
    return [spec for spec, _ in due_tasks_with_slot(registry, now, window_min)]


def missed_slots(registry, now: datetime, sweep_min: int,
                 per_task: bool = True) -> list[tuple[TaskSpec, datetime]]:
    """扫描过去 sweep_min 分钟内"应跑但整槽未触发"的任务槽。

    与 due_tasks_with_slot 的 catch_up 区别：
      - catch_up 只补"触发了但迟到"——必须有一次 Actions run 落在目标槽附近；
      - missed_slots 补"整槽从未触发"——GitHub cron 直接丢弃该次调度，
        下一次触发（可能几小时后）时从这里兜底扫回。

    幂等：只返回候选槽，由 runner 的 _slot_done 挡住已成功执行过的槽，
    因此本函数可放心在每次触发都全量扫描，不会重复跑。

    per_task=True（默认）：同一任务在窗口内若有多个 cron 槽，只返回最近一个，
    避免一次性补跑同一任务多次（如小时级任务窗口内可能落 2 个槽）。
    """
    if sweep_min <= 0:
        return []
    now = now.astimezone(CST)
    probe = now + timedelta(seconds=1)
    start = now - timedelta(minutes=sweep_min)
    out: list[tuple[TaskSpec, datetime]] = []
    for spec in registry.enabled():
        try:
            itr = croniter(spec.cron, probe)
            slots = []
            cur = itr.get_prev(datetime)
            while cur >= start:
                slots.append(cur)
                cur = itr.get_prev(datetime)
        except (ValueError, KeyError):
            continue
        if not slots:
            continue
        # 最近一个槽优先；已执行过的由 _slot_done 过滤
        chosen = [max(slots)] if per_task else sorted(slots, reverse=True)
        for slot in chosen:
            out.append((spec, slot))
            info("missed_slot_candidate", task_id=spec.id, slot=slot.isoformat(),
                 sweep_min=sweep_min)
    return out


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
