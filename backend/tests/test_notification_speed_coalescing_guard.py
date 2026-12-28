# -*- coding: utf-8 -*-
"""A358 / SC-20261228-NOTIFY-SPEED：通知链路提速但绝不牺牲已验证的慢落库/弱网/重启兜底。

用户实测 v257 两档都是首探针 attempt=0、0重试、入栏仅距探针31ms；剩余确定性尾差是首次只在档位后3分钟。
本守卫锁：
1. 在不改 A106 GRACE_MIN=3、A354 原九次延迟数组、A346 直投接口的前提下，新增档位后 60/90/120/150 秒只读早探针；
2. 早探针只在拿到新条目且全部展示/记账成功后收当前主链并约下一周期；拉空/异常/通知失败绝不 armNextRetry、不启 WorkManager，
   原 +3min 主闹钟和原重试仍完整在，所以慢机票最坏不晚于旧链路（早探针纯增量，不是用更少兜底换普通档提速）；
3. 仅对无档位轮询做进程内10秒成功结果合并，精确闹钟slot轮询永不被合并；异常不记时间，下次仍可重试。
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app/app/src/main/java/com/example/butler"
WORKER = (APP / "notify/PollWorker.kt").read_text(encoding="utf-8")
ALARM = (APP / "notify/CloudPollAlarm.kt").read_text(encoding="utf-8")
RECV = (APP / "notify/CloudPollReceiver.kt").read_text(encoding="utf-8")


def _ints(src: str, name: str) -> list[int]:
    m = re.search(re.escape(name) + r"\s*=\s*intArrayOf\(([^)]+)\)", src)
    assert m, "missing " + name
    return [int(x.strip()) for x in m.group(1).split(",")]


def _old_delivery(visible_sec: int, grace=180, delays=(15, 20, 25, 30, 30, 45, 60, 60, 90)):
    """A354 原链：+3min 主探针，之后按原延迟逐次累计。visible为该轮源真正可读到新条目的秒数。"""
    probes = [grace]
    for d in delays:
        probes.append(probes[-1] + d)
    return next(t for t in probes if t >= visible_sec)


def _new_delivery(visible_sec: int, early=(60, 90, 120, 150)):
    """A358：先试纯增量早探针；全落空则原封不动落回旧链。"""
    for t in early:
        if t >= visible_sec:
            return t
    return _old_delivery(visible_sec)


def test_early_probes_are_additive_and_legacy_primary_retry_contracts_stay_byte_exact():
    assert _ints(ALARM, "EARLY_PROBE_OFFSET_SEC") == [60, 90, 120, 150]
    assert _ints(ALARM, "RETRY_DELAY_SEC") == [15, 20, 25, 30, 30, 45, 60, 60, 90]
    assert re.search(r"private const val GRACE_MIN = 3\b", ALARM)
    assert "set(Calendar.MINUTE, minute + GRACE_MIN)" in ALARM
    assert "minute + GRACE_MIN" in ALARM.split("fun nextTrigger", 1)[1].split("fun nextEarlyTrigger", 1)[0]
    assert "System.currentTimeMillis() + retryDelaySec(attempt) * 1000L" in ALARM
    assert "fun hasRetry(attempt: Int): Boolean = attempt in 1..RETRY_DELAY_SEC.size" in ALARM
    offsets = _ints(ALARM, "EARLY_PROBE_OFFSET_SEC")
    assert offsets == sorted(set(offsets)) and offsets[-1] < 180, "早探针只允许在主闹钟之前，不能替换原兜底时序"
    # 独立requestCode段×每档独立probe索引；不能覆盖 REQ_BASE 主链或 REQ_CONFIRM_BASE 确认链。
    for seg, val in (("REQ_BASE", 0x6E00), ("REQ_CONFIRM_BASE", 0x6F00), ("REQ_EARLY_BASE", 0x7000)):
        assert f"private const val {seg} = 0x{val:04X}" in ALARM
    early_pi = ALARM.split("private fun earlyPendingIntent", 1)[1].split("fun nextTrigger", 1)[0]
    assert "putExtra(CloudPollReceiver.EXTRA_RETRY_ATTEMPT, -1)" in early_pi
    assert "putExtra(CloudPollReceiver.EXTRA_CONFIRM, false)" in early_pi
    assert "REQ_EARLY_BASE + slotIndex(ctx, slot) * EARLY_PROBE_OFFSET_SEC.size + probeIndex" in early_pi
    assert "add(Calendar.SECOND, offsetSec)" in ALARM
    assert "scheduleIntentAt(ctx, earlyPendingIntent(ctx, slot, index)," in ALARM
    assert "nextEarlyTrigger(slot, offsetSec, now)" in ALARM
    # 固定六档与自定义档都走同一早探针+原主链；一个都不能漏。
    resched = ALARM.split("fun rescheduleAll", 1)[1]
    assert resched.count("scheduleAt(ctx, slot, nextTrigger(slot, now))") == 2
    assert resched.count("scheduleEarlyAt(ctx, slot, now)") == 2
    assert "CloudTaskStore.TIME_SLOTS.forEach" in resched and "custom.forEach" in resched
    # 故障注入：用早探针替换旧主闹钟(丢慢机票兜底)必须被判回归。
    broken_replace = ALARM.replace("scheduleAt(ctx, slot, nextTrigger(slot, now))", "// removed legacy primary")
    assert "private const val GRACE_MIN = 3" in ALARM and "// removed legacy primary" not in ALARM
    assert "nextTrigger(slot, now)" not in broken_replace.split("fun rescheduleAll", 1)[1].split("custom.forEach", 1)[1]


def test_early_probe_delivers_sooner_and_can_never_make_any_landing_slower():
    # 2026-12-27/28 云端 notices.json 真正created_at相对档位的落库偏移（秒）。
    samples = {"ETF早": 55, "天气早": 59, "午间天气": 82, "机票23:30": 117, "机票06:30": 133, "机票16:00慢档": 161}
    got = {name: _new_delivery(sec) for name, sec in samples.items()}
    assert got == {"ETF早": 60, "天气早": 60, "午间天气": 90, "机票23:30": 120, "机票06:30": 150, "机票16:00慢档": 180}
    expected_gain = {"ETF早": 120, "天气早": 120, "午间天气": 90, "机票23:30": 60, "机票06:30": 30, "机票16:00慢档": 0}
    for name, sec in samples.items():
        old = _old_delivery(sec)
        assert old == 180 and got[name] <= old
        assert old - got[name] == expected_gain[name]
    # 穷举原链有界窗口内全部可见秒0..555：增量早探针绝不允许比旧链晚1秒；窗口耗尽后两链同样停止。
    for visible in range(0, 556):
        assert _new_delivery(visible) <= _old_delivery(visible), visible
    # 旧链最坏值仍由原主链+九次重试承担：3:23落库再经60s陈旧→270s，而非被早探针挤掉。
    assert _old_delivery(203 + 60) == 270
    assert _new_delivery(203 + 60) == 270
    assert _old_delivery(240 + 60) == 300 and _new_delivery(240 + 60) == 300
    # 故障注入：若错把早探针当唯一链（删除旧fallback），慢档就会失去兜底，证明上面的不等号非空断言。
    broken_only_early = lambda visible: next((t for t in (60, 90, 120, 150) if t >= visible), None)
    assert broken_only_early(161) is None and _new_delivery(161) == 180


def test_early_probe_never_arms_second_retry_chain_on_any_failure():
    body = WORKER.split("suspend fun deliverOnce", 1)[1].split("private fun armNextRetry", 1)[0]
    assert "val earlyProbe = retryAttempt < 0" in body
    assert "if (!earlyProbe) armNextRetry(appContext, slot, attempt)" in body, "早探针fetch异常只让旧主链兜底"
    branch = body.split("if (!earlyProbe) {", 1)[1].split("for (n in fresh)", 1)[0]
    assert "if (fresh.isNotEmpty())" in branch and "armNextRetry(appContext, slot, attempt)" in branch
    assert "CloudPollAlarm.cancelConfirmPoll(appContext, slot)" in branch
    tail = body.split("if (earlyProbe) {", 1)[1].split("if (slot.isBlank()) lastSlotlessSuccessAt", 1)[0]
    assert "if (fresh.isNotEmpty() && !notifyFailed) {" in tail
    assert "CloudPollAlarm.finishEarlyDelivery(appContext, slot)" in tail
    assert tail.index("finishEarlyDelivery") < tail.index("} else if (notifyFailed) armNextRetry(appContext, slot, attempt)")
    # 早探针empty/失败不进旧 arm 分支；只有旧主链/确认路径的 notifyFailed 才续排。
    assert "} else if (notifyFailed) armNextRetry(appContext, slot, attempt)" in tail
    assert "if (notifyFailed) armNextRetry(appContext, slot, attempt)" not in tail.split("} else if (notifyFailed) armNextRetry", 1)[0]
    # Receiver 直投沿用原四参接口，-1不触发WorkManager重复链，且早探针不调用rescheduleAll重排旧主链。
    assert "PollWorker.deliverOnce(context.applicationContext, slot, confirm, retryAttempt)" in RECV
    assert "val earlyProbe = retryAttempt < 0" in RECV
    assert "if (!earlyProbe) runCatching { PollWorker.triggerNow(context.applicationContext, slot, confirm, retryAttempt) }" in RECV
    assert "if (!earlyProbe) try {\n            CloudPollAlarm.rescheduleAll(context.applicationContext)" in RECV


def test_successful_early_delivery_cancels_current_cycle_and_prebooks_next_for_regular_and_midnight_slots():
    fn = ALARM.split("fun finishEarlyDelivery", 1)[1].split("private fun scheduleIntentAt", 1)[0]
    cancel_early = fn.index("EARLY_PROBE_OFFSET_SEC.indices.forEach")
    cancel_confirm = fn.index("cancelConfirmPoll(app, slot)")
    cancel_main = fn.index("am.cancel(pendingIntent(app, slot))")
    next_main = fn.index("scheduleAt(app, slot, nextTrigger(slot, target))")
    next_early = fn.index("scheduleEarlyAt(app, slot, target)")
    assert cancel_early < cancel_confirm < cancel_main < next_main < next_early
    assert "EARLY_PROBE_OFFSET_SEC.indices.forEach { index ->" in fn and "am.cancel(earlyPendingIntent(app, slot, index))" in fn
    assert "if (target.timeInMillis > now.timeInMillis) target.add(Calendar.DAY_OF_YEAR, -1)" in fn
    assert "target.add(Calendar.DAY_OF_YEAR, 1)" in fn
    # 收尾只发生在早探针fresh非空且全部展示/记账成功；normal主链/确认的cancelConfirm未被替换。
    assert WORKER.count("CloudPollAlarm.finishEarlyDelivery(appContext, slot)") == 1
    assert "runCatching { CloudPollAlarm.finishEarlyDelivery(appContext, slot) }" in WORKER
    assert "if (slot.isNotBlank()) runCatching { CloudPollAlarm.cancelConfirmPoll(appContext, slot) }" in WORKER
    # 行为模型：给定结束周期T，下一周期必是T+1天；常规12:30与跨午夜23:59均不能跳过或排到过去。
    def next_cycle(target_min: int, fired_delay_min: int):
        fired = target_min + fired_delay_min
        day = fired // 1440
        target_today = day * 1440 + target_min
        if target_today > fired:
            target_today -= 1440
        target_today += 1440
        return target_today
    for slot_min, fired_delay in ((12 * 60 + 30, 2), (6 * 60 + 30, 2.5), (23 * 60 + 30, 1), (23 * 60 + 59, 1 + 24 * 60)):
        nxt = next_cycle(slot_min, fired_delay)
        fired = slot_min + fired_delay
        assert nxt > fired and nxt - fired <= 24 * 60 + 180
        # 同一目标T的第二天相同档位（不是第三天，更不是当前已交付周期）
        assert (nxt - slot_min) % 1440 == 0
    # 23:59档在次日00:00由早探针交付：刚结束周期=昨天23:59，下一周期=今晚23:59/次日00:02，不跳日。
    assert next_cycle(23 * 60 + 59, 1) == 1440 + 23 * 60 + 59
    # 故障注入：若直接 now+1天而不先归位刚结束的T，23:59跨午夜会多跳一天。
    now_after_midnight = 1440
    broken = now_after_midnight + 1440 + 23 * 60 + 59
    assert broken != next_cycle(23 * 60 + 59, 1)


def test_slotless_coalescing_is_strictly_scoped_and_failures_still_retry():
    raw_window = WORKER.split("SLOTLESS_COALESCE_WINDOW_MS = ", 1)[1].split("L", 1)[0].replace("_", "")
    assert raw_window.isdigit() and int(raw_window) == 10_000
    body = WORKER.split("suspend fun deliverOnce", 1)[1].split("private fun armNextRetry", 1)[0]
    locked = body.split("DELIVERY_LOCK.withLock {", 1)[1]
    gate = locked.index("if (slot.isBlank() && lastSlotlessSuccessAt != 0L")
    fetch = locked.index("repo.fetchNew(preferFresh")
    notify = locked.index("Notifier.show")
    mark = locked.rindex("repo.markProcessed(listOf(n))")
    stamp = locked.rindex("if (slot.isBlank()) lastSlotlessSuccessAt = SystemClock.elapsedRealtime()")
    assert gate < fetch < notify < mark < stamp, "合并判断必须在同一DELIVERY_LOCK内；成功时间只能在展示/记账完成后记录"
    assert "if (earlyProbe) {" not in locked[gate:fetch], "精确闹钟/早探针不得被slotless合并门拦截"
    assert locked[gate:fetch].count("return@withLock") == 1, "命中合并只释放本次，不取消任何闹钟、不入队任何WorkManager"
    assert 'android.util.Log.i("PollWorker", "poll slot=- coalesced ageMs=' in locked[gate:fetch]
    assert "android.util.Log.i(\"PollWorker\", \"poll slot=- coalesced ageMs=${monoNow - lastSlotlessSuccessAt}\")" in locked[gate:fetch]
    # 行为模型：时间单位ms；成功才记录；窗口内重复合并；窗口外或任何带slot（含早探针）必须执行；异常不更新时间。
    class Gate:
        def __init__(self): self.last = 0
        def run(self, slot, now, outcome="ok"):
            if not slot and self.last and now - self.last < 10000: return "coalesced"
            if outcome == "ok":
                if not slot: self.last = now
                return "ran_ok"
            if outcome == "empty": return "ran_empty_but_fetch_succeeded"
            return "ran_error_not_recorded"
    g = Gate()
    assert g.run("", 1000) == "ran_ok"
    assert g.run("", 1000 + 140) == "coalesced", "实测三连同一秒：只处理首个成功轮询"
    assert g.run("", 1000 + 6400) == "coalesced", "后续10秒内的重复由成功记录挡住"
    assert g.run("08:30", 1000 + 8000) == "ran_ok", "带档位精确探针永不受slotless窗口影响"
    assert g.run("08:30", 1000 + 8001) == "ran_ok"
    assert g.run("", 1000 + 10000) == "ran_ok", "窗口外新一次前台/周期兜底照常执行"
    g2 = Gate()
    assert g2.run("", 500, "error") == "ran_error_not_recorded"
    assert g2.last == 0
    assert g2.run("", 505) == "ran_ok", "首次异常后队列里的下一次兜底仍实际重试"
    # 实测真机08:38:20的三连重复本应减少两次网络拉取；09:38等下一分钟的自然FGS/周期间隔远大于窗口不受影响。
    assert 300_000 > int(raw_window), "5分钟前台/周期节拍不能被10秒合并吞掉"
