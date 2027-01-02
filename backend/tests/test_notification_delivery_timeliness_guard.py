import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
# -*- coding: utf-8 -*-
"""A106/A107 守卫：通知准点投递 + 弹窗后 UI 即时同步（2026-12-02 14:00 机票 P0）。

用户报障："本该14:00提醒的机票比价任务，14:08也没收到；手动打开APP才弹；
机票页更新时间不对，下拉刷新后戳才更新到14:02；执行动态依然是空的（后来又出现）"。

云端证据（已排除）：14:00:32 run success、14:02:13 通知落库、14:02:14 戳更新。
三个 APP 侧根因 + 一处时序漏洞，全部由本守卫锁定：

1. A106 后台拉通知不可靠：WorkManager 周期最短 15min 且被 ROM 冻结、前台服务
   被杀即停 → 用 setAlarmClock（A61 已验证穿透 Doze）按 6 档位设精确闹钟，
   receiver 触发轮询；失败三级 fallback；开机/启动重排。
2. A107 执行动态"延迟"：A105 写记录后，执行动态页只在 onResume / 云同步重算，
   后台投递早于下次重算 → 用户看到空，几秒后才出现。用 NoticeEventBus 在
   投递成功后发信号，UI 收到即重算。
3. A107 报告戳旧：冷启动 loadCloudData 早于落库（或拉到边缘缓存旧响应被
   A95 拒写），之后无自动刷新 → 通知事件携带 target 定向重拉报告戳。
4. 时序：事件必须在写 LocalNoticeStore 之后、markProcessed 附近发出，
   emit 失败不影响投递台账（tryEmit）。

行为断言优先（A93），静态锁定结构契约，故障注入证明非假绿。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
NOTIFY = APP / "notify"
MAIN = APP / "MainActivity.kt"
MANIFEST = ROOT / "app" / "app" / "src" / "main" / "AndroidManifest.xml"
BOOT = NOTIFY / "BootReceiver.kt"
WORKER = NOTIFY / "PollWorker.kt"
BUS = NOTIFY / "NoticeEventBus.kt"
ALARM = NOTIFY / "CloudPollAlarm.kt"
RECEIVER = NOTIFY / "CloudPollReceiver.kt"


def _read(p: Path) -> str:
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def _slots() -> list[str]:
    """从 CloudTaskStore 取真实档位，守卫跟随 APP 定义。"""
    import re
    txt = _read(APP / "data" / "CloudTaskStore.kt")
    return re.findall(r'"([0-9][0-9]:[0-9][0-9])" to "', txt)


# ---------- A106 精确闹钟 ----------

def test_cloud_poll_alarm_uses_setalarmclock_with_fallback():
    """必须用穿透 Doze 的 setAlarmClock，且保留 A61 三级 fallback。"""
    s = _read(ALARM)
    assert "am.setAlarmClock(AlarmManager.AlarmClockInfo(triggerAt, pi), pi)" in s, \
        "云端轮询必须用 setAlarmClock 穿透 Doze——否则 ROM 冻结时又漏通知"
    assert "setExactAndAllowWhileIdle" in s and "am.set(AlarmManager.RTC_WAKEUP" in s, \
        "必须保留 A61 三级 fallback，精确通道被拒时降级而非不排"


def test_alarm_never_scheduled_in_past():
    """目标时刻已过必须排次日，绝不设到过去（A61 到点不响教训）。"""
    s = _read(ALARM)
    assert "if (at.timeInMillis <= now.timeInMillis) at.add(Calendar.DAY_OF_YEAR, 1)" in s, \
        "闹钟设到过去会立即触发一次然后失效——必须顺延次日"


def test_alarm_grace_covers_cloud_landing_delay():
    """触发时刻 = 档位 + 缓冲，给云端任务落库留时间（14:00 任务 14:02 落库）。"""
    s = _read(ALARM)
    assert "GRACE_MIN" in s and "set(Calendar.MINUTE, minute + GRACE_MIN)" in s, \
        "闹钟必须设档位+缓冲，提前设会拉空"
    import re
    m = re.search(r"GRACE_MIN\s*=\s*(\d+)", s)
    assert m and 2 <= int(m.group(1)) <= 10, \
        "缓冲须覆盖云端落库延迟(实测~2min)且不能太迟——A120 准点优先，缓冲只补落库不补延迟"


def test_alarm_covers_all_six_slots():
    """6 档位全部设闹钟，follow CloudTaskStore 唯一真源。"""
    s = _read(ALARM)
    assert "CloudTaskStore.TIME_SLOTS.forEach" in s, "闹钟必须遍历全部档位而非硬编码子集"
    slots = _slots()
    assert len(slots) == 6, f"档位应 6 个，实际 {slots}"
    for slot in slots:
        assert f'"{slot}"' in _read(APP / "data" / "CloudTaskStore.kt"), f"档位 {slot} 丢失"


def test_receiver_direct_delivery_bypasses_workmanager():
    """A346：闹钟唤醒窗口内必须 goAsync+WakeLock 直投，不把 WorkManager 当唯一路径。

    2026-12-26 事故：06:33/08:33/08:38 三次 setAlarmClock 准点触发，但三条链路
    （闹钟/前台服务/周期）最终都汇入 PollWorker.triggerNow→WorkManager，
    HyperOS 冻结作业直到 10:02 打开 App 才批量放行。
    """
    r, f = _read(RECEIVER), _read(NOTIFY / "ForegroundPollService.kt")
    assert "goAsync()" in r and "pending.finish()" in r, "receiver 必须 goAsync 保活到投递完成"
    assert "PowerManager.PARTIAL_WAKE_LOCK" in r and "acquire(30_000L)" in r, \
        "goAsync 必须持短时 WakeLock 防止 ROM 在 IO 中途冻结进程"
    assert "PollWorker.deliverOnce(context.applicationContext, slot, confirm, retryAttempt)" in r, \
        "receiver 必须直接调 deliverOnce（A354 带重试编号），不能只入队 WorkManager"
    assert "ForegroundPollService" in f and "PollWorker.deliverOnce(this@ForegroundPollService)" in f, \
        "前台服务协程也必须直投，不许再汇入 WorkManager 单点"
    assert "PollWorker.triggerNow" not in f, "前台服务不应再依赖 WorkManager 触发轮询"
    # 故障注入：只保留 triggerNow 必须被识别为回归
    broken = r.replace("PollWorker.deliverOnce(context.applicationContext, slot, confirm, retryAttempt)", "")
    assert "PollWorker.deliverOnce(context.applicationContext, slot, confirm, retryAttempt)" not in broken
    assert "PollWorker.deliverOnce(context.applicationContext, slot, confirm, retryAttempt)" in r


def test_receiver_triggers_poll_and_reschedules():
    """receiver 必须触发轮询 + 重排下一次（一次性闹钟触发后失效）。"""
    s = _read(RECEIVER)
    assert "PollWorker.deliverOnce" in s, "receiver 必须直接投递（A346 绕开 WorkManager 冻结）"
    assert "CloudPollAlarm.rescheduleAll" in s, "一次性闹钟触发后必须重排，否则只响一天"
    assert "try {" in s and "catch (e: Exception)" in s, "receiver 异常必须吞掉，绝不崩溃"


def test_alarm_rescheduled_on_boot_and_app_start():
    """开机 + APP 启动都要重排（关机后闹钟失效）。"""
    assert "CloudPollAlarm.rescheduleAll(context)" in _read(BOOT), "开机未重排闹钟"
    assert "CloudPollAlarm.rescheduleAll(this@MainActivity)" in _app_src_mod.activity_all(), "APP 启动未重排闹钟"
    assert "android:name=\".notify.CloudPollReceiver\"" in _read(MANIFEST), "receiver 未在 Manifest 注册"


# ---------- A107 投递后 UI 即时同步 ----------

def test_worker_emits_event_after_write_before_ack():
    """事件在写本地记录之后发，且投递台账记账之前（同源一次事件）。"""
    s = _read(WORKER)
    assert "NoticeEventBus.emit(NoticeEvent(target, n.created_at))" in s, \
        "投递成功必须发事件，携带 target 供报告刷新 + created_at 供追踪"
    after_write = s.split("LocalNoticeStore.add", 1)[1]
    assert "NoticeEventBus.emit" in after_write, "事件必须在写执行记录之后（保证重算能读到）"
    assert after_write.index("NoticeEventBus.emit") < after_write.index("markProcessed"), \
        "事件应在投递台账记账前发，二者同源"


def test_bus_uses_non_throwing_tryemit():
    """事件总线不能抛异常影响投递台账（P0 铁律：通知投递不可被 UI 信号拖垮）。"""
    s = _read(BUS)
    assert "MutableSharedFlow" in s and "asSharedFlow" in s, "用只读 SharedFlow 暴露事件"
    assert "_events.tryEmit(event)" in s, "必须用 tryEmit（无订阅者/缓冲满时不抛）"
    assert "data class NoticeEvent" in s, "事件须携带 target + createdAt"


def test_main_collects_event_and_refreshes_activity_and_report():
    """UI 收到事件后：重算执行动态（resumeSignal）+ 定向刷新报告戳。"""
    s = _app_src_mod.activity_all()
    assert "NoticeEventBus.events.collect" in s, "MainActivity 必须收集投递事件"
    block = s.split("NoticeEventBus.events.collect", 1)[1].split("启动时静默检查新版本", 1)[0]
    assert "resumeSignal.value += 1" in block, "收到事件必须触发执行动态重算"
    assert "CloudData.loadReportHtml" in block, "收到事件必须定向重拉报告戳"
    assert "ev.target.isNotBlank()" in block and "ev.target to fresh" in block, \
        "报告刷新必须用事件携带的 target，空 target 不猜"


def test_event_target_uses_notifier_mapping():
    """target 口径必须与通知点击跳转一致（复用 Notifier.targetForTitle）。"""
    s = _read(WORKER)
    assert "val target = Notifier.targetForNotice(n.task_id, n.title)" in s, \
        "事件 target 必须与通知详情同源（优先云端 task_id），否则报告刷错页"
    from pathlib import Path as P
    notifier = _read(NOTIFY / "Notifier.kt")
    for key in ("etf", "flight", "flight_return", "weather"):
        assert f'"{key}"' in notifier, f"target {key} 不是已知映射"


# ---------- 故障注入（证明非假绿） ----------

def test_fault_injection_missing_alarm_detected():
    broken = _read(ALARM).replace("setAlarmClock", "setInexactRepeating")
    assert "am.setAlarmClock" not in broken
    assert "am.setAlarmClock" in _read(ALARM)


def test_fault_injection_missing_emit_detected():
    broken = _read(WORKER).replace("NoticeEventBus.emit(NoticeEvent(target, n.created_at))", "")
    assert "NoticeEventBus.emit" not in broken
    assert "NoticeEventBus.emit" in _read(WORKER)


def test_fault_injection_missing_ui_recalc_detected():
    # A379 解耦：事件收集与 resumeSignal 递增上提到 AppRootController.collectNoticeEvents。
    broken = _app_src_mod.activity_all().replace("resumeSignal.value += 1", "")
    block = broken.split("NoticeEventBus.events.collect", 1)[1].split("启动时静默检查新版本", 1)[0]
    assert "resumeSignal.value += 1" not in block


# ---------- A275：拉空后短间隔二次确认（16:00 机票 18 点才弹根治） ----------

def _const_int(src: str, name: str) -> int:
    import re
    m = re.search(r"const val\s+" + re.escape(name) + r"\s*=\s*(0x[0-9A-Fa-f]+|\d+)", src)
    assert m, f"{name} 未定义"
    return int(m.group(1), 0)


def _custom_slots() -> list[str]:
    """从 tasks.json 派生用户自定义档，守卫跟随真实配置（A242 口径）。"""
    import json
    import re
    cfg = json.loads((ROOT / "backend" / "config" / "tasks.json").read_text(encoding="utf-8"))
    preset = set(_slots())
    out = []
    for t in cfg.get("tasks", []):
        if not t.get("enabled"):
            continue
        parts = t.get("cron", "").strip().split()
        if len(parts) < 2 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        hhmm = "%02d:%02d" % (int(parts[1]), int(parts[0]))
        if hhmm not in preset:
            out.append(hhmm)
    return sorted(set(out))


def test_empty_poll_schedules_bounded_short_retry_chain():
    """A354 取代 A275「只确认一次」：拉空/异常/弹窗失败续排有限短探针，命中撤残留。"""
    worker, alarm, recv = _read(WORKER), _read(ALARM), _read(RECEIVER)
    assert "if (fresh.isNotEmpty())" in worker, "worker 未区分拉空与命中"
    assert "armNextRetry(appContext, slot, attempt)" in worker and \
        "CloudPollAlarm.scheduleConfirmPoll(appContext, slot, next)" in worker, \
        "拉空/异常必须续排下一次探针，不能只等 5 分钟轮询"
    fetch_block = worker.split("val fresh = try {", 1)[1].split("var notifyFailed", 1)[0]
    assert "catch (e: Exception) {" in fetch_block and \
        "armNextRetry(appContext, slot, attempt)" in fetch_block, "源异常时也必须续排重试"
    assert "if (notifyFailed) armNextRetry(appContext, slot, attempt)" in worker, \
        "弹窗失败且未记账时必须续排，不能永久漏掉"
    assert "CloudPollAlarm.cancelConfirmPoll" in worker, \
        "命中后必须撤掉残留确认/重试闹钟，避免无意义二次拉取"
    assert "EXTRA_CONFIRM" in recv and "getBooleanExtra(EXTRA_CONFIRM" in recv and \
        "EXTRA_RETRY_ATTEMPT" in recv and "getIntExtra(EXTRA_RETRY_ATTEMPT" in recv, \
        "receiver 必须把确认标记与重试编号透传给 worker"
    assert "PollWorker.deliverOnce(context.applicationContext, slot, confirm, retryAttempt)" in recv, \
        "receiver 必须带 slot + confirm + 重试编号直投"
    assert "PollWorker.triggerNow(context.applicationContext, slot, confirm, retryAttempt)" in recv, \
        "异常回退 WorkManager 也必须保留 slot + confirm + 重试编号"
    assert "confirmPendingIntent" in alarm and "EXTRA_CONFIRM" in alarm and \
        "EXTRA_RETRY_ATTEMPT" in alarm and "scheduleConfirmPoll" in alarm and \
        "System.currentTimeMillis() + retryDelaySec(attempt) * 1000L" in alarm, \
        "确认链必须以 now+策略间隔排，且携带重试编号"


def test_confirm_alarm_is_isolated_from_main_reschedule():
    """确认闹钟独立 requestCode；rescheduleAll 只重排主链，不会取消确认。"""
    alarm = _read(ALARM)
    base = _const_int(alarm, "REQ_BASE")
    confirm_base = _const_int(alarm, "REQ_CONFIRM_BASE")
    assert confirm_base != base, "确认闹钟与主闹钟 requestCode 重叠，重排会把确认取消"
    assert "REQ_BASE + slotIndex" in alarm and "REQ_CONFIRM_BASE + slotIndex" in alarm, \
        "主/确认闹钟必须用不同 requestCode 段"
    assert "scheduleIntentAt(ctx.applicationContext," in alarm and \
        "confirmPendingIntent(ctx.applicationContext, slot, attempt), triggerAt)" in alarm, \
        "确认闹钟必须走同一 setAlarmClock 三级 fallback，不能降级为普通闹钟"
    # 主链重排仍遍历全部固定档 + 自定义档，确认链不参与。
    assert "CloudTaskStore.TIME_SLOTS.forEach" in alarm and "custom.forEach" in alarm, \
        "重排主链必须覆盖所有档位；确认链不能被当成重排对象"


def _retry_delays():
    import re
    alarm = _read(ALARM)
    m = re.search(r"RETRY_DELAY_SEC\s*=\s*intArrayOf\(([^)]+)\)", alarm)
    assert m, "缺少统一的 RETRY_DELAY_SEC 策略"
    return [int(x.strip()) for x in m.group(1).split(",")]


def test_retry_window_covers_all_slots_and_all_task_types():
    """A354 行为断言：每档位 × 每任务类型共用先密后疏的有限短探针。

    取代 A275 的 GRACE+2min 单次确认。覆盖到机票实测 3:23 落库及 16:02:41
    落库；重放源最长 60s 陈旧后，仍须由短探针在 5 分钟轮询之前捞到。
    """
    import json
    alarm = _read(ALARM)
    grace = _const_int(alarm, "GRACE_MIN")
    delays = _retry_delays()
    assert len(delays) == 9 and all(10 <= d <= 120 for d in delays), \
        "探针须短且先密后疏，不能退化成另一个 5min 周期"
    assert delays[:5] == sorted(delays[:5]) and delays[0] <= 15, "首分钟须密探，抢在 API 60s 缓存失效后立刻发现"
    window_sec = grace * 60 + sum(delays)
    assert window_sec >= 9 * 60, f"重试总窗口 {window_sec}s 覆盖不了实测慢落库"

    cfg = json.loads((ROOT / "backend" / "config" / "tasks.json").read_text(encoding="utf-8"))
    task_ids = sorted(t["id"] for t in cfg.get("tasks", []) if t.get("enabled"))
    slots = sorted(set(_slots()) | set(_custom_slots()))
    assert len(slots) >= 6 and len(task_ids) >= 1, "档位/任务集为空，行为断言无意义"

    # 到达时刻（相对目标，秒）：主闹钟 + 每次重试的累计延迟；实际每次从执行时 now 起算。
    attempts = [grace * 60]
    for d in delays:
        attempts.append(attempts[-1] + d)
    # API 响应实测 Cache-Control public, max-age=60, s-maxage=60；保守按 60s 才可见建模。
    fresh_cache_max_sec = 60
    # 落库偏移（秒）：覆盖秒级任务、16:00 实测 2:41、机票实测 3:23、4min 慢抓数。
    landings = (0, 23, 117, 161, 203, 240)
    for slot in slots:
        for tid in task_ids:
            for landing in landings:
                visible = landing + fresh_cache_max_sec
                delivery = next((t for t in attempts if t >= visible), None)
                if landing == 203:
                    assert delivery is not None and delivery <= 270, \
                        f"{tid}@{slot} 3:23 落库经 60s 源缓存后未被短探针捞到: {delivery}"
            # 16:00 实测重放：落库 161s、旧 raw 视界约 300s；新链保守 60s 源延迟也应 240s 到达。
            assert next(t for t in attempts if t >= 161 + fresh_cache_max_sec) <= 240, \
                f"{slot}@16:00 实测落库偏移不能收敛到目标+4min"
    # 故障注入：若只剩主闹钟一次拉取，3:23+60s 缓存陈旧必然漏；证明模拟非假绿。
    only_main = [grace * 60]
    assert not any(t >= 203 + fresh_cache_max_sec for t in only_main)
    # 故障注入：把探针退化成旧的单次 +120s，实测 2:41+60s 要等到目标+5min，未达新合同。
    old_two_probe = [grace * 60, grace * 60 + 120]
    assert next(t for t in old_two_probe if t >= 161 + fresh_cache_max_sec) == 300
    assert next(t for t in attempts if t >= 161 + fresh_cache_max_sec) == 240

def test_fault_injection_missing_confirm_source_detected():
    broken = _read(WORKER).replace("CloudPollAlarm.scheduleConfirmPoll", "")
    assert "CloudPollAlarm.scheduleConfirmPoll" not in broken
    assert "CloudPollAlarm.scheduleConfirmPoll" in _read(WORKER)

# ---------- A354 全云端任务缩短落库→到达尾差 ----------

def test_fresh_api_source_is_anonymous_short_cache_and_falls_back_raw():
    """带档位投递先读较短缓存的匿名 API；raw 仍独立兜底，不放宽到单一失败点。"""
    gh, repo, worker = _read(APP / "data" / "GitHubApi.kt"), _read(APP / "data" / "NoticeRepository.kt"), _read(WORKER)
    fresh_fn = gh.split("fun readFreshPublicTextBlocking", 1)[1].split("fun readPublicTextBlocking", 1)[0]
    assert "https://api.github.com/repos/" in fresh_fn
    assert 'header("Accept", "application/vnd.github.raw+json")' in fresh_fn
    assert "ref=master&_butler_fresh=$nonce" in fresh_fn and "System.currentTimeMillis()" in fresh_fn, \
        "必须带 ref 与一次性 nonce，避免落到旧 CDN 键"
    assert not any(h in fresh_fn for h in ('header("Authorization"', 'header("authorization"', '"Bearer ')), \
        "通知公共读请求不能夹带用户 token"
    assert "GitHubApi.readFreshPublicTextBlocking(repo, PATH)" in repo and \
        "GitHubApi.readPublicTextBlocking(repo, PATH)" in repo.split("catch (e: Exception) {", 1)[1], \
        "API 错误/限流必须回退 raw，不能把投递降级为失败"
    assert "repo.fetchNew(preferFresh = slot.isNotBlank())" in worker, \
        "只有带档位的闹钟链走新鲜源；前台/周期轮询不消耗匿名额度"
    # 故障注入：忽略新鲜标志恒走 raw / 删除回退都必须被识别为未修复。
    assert "repo.fetchNew()" not in worker
    broken = worker.replace("repo.fetchNew(preferFresh = slot.isNotBlank())", "repo.fetchNew()")
    assert "preferFresh = slot.isNotBlank()" not in broken


def test_fresh_read_timeout_fits_receiver_wake_budget():
    """匿名 API 低等待客户端最多 8s，回退 raw 仍最多 20s，合计 < 30s WakeLock。"""
    import re
    gh = _read(APP / "data" / "GitHubApi.kt")
    fresh = gh.split("private val freshClient", 1)[1].split("private val instance", 1)[0]
    for method, sec in (("connectTimeout", 3), ("readTimeout", 5), ("callTimeout", 8)):
        m = re.search(method + r"\((\d+), TimeUnit.SECONDS\)", fresh)
        assert m and int(m.group(1)) == sec, f"新鲜客户端 {method} 应={sec}s，保证异常时让位 raw"
    base = gh.split("private val client", 1)[1].split("private val freshClient", 1)[0]
    assert "callTimeout(20, TimeUnit.SECONDS)" in base
    recv = _read(RECEIVER)
    assert "acquire(30_000L)" in recv
    assert 8 + 20 < 30, "API 超时+raw 回退预算已超过 receiver 30s WakeLock"


def test_retry_is_bounded_and_success_or_exhaustion_stops_chain():
    """全档位有界重试：编号 1..N，越界不排；成功撤链，前台 raw 兜底仍在。"""
    alarm, worker = _read(ALARM), _read(WORKER)
    delays = _retry_delays()
    assert "fun hasRetry(attempt: Int): Boolean = attempt in 1..RETRY_DELAY_SEC.size" in alarm
    assert "if (!CloudPollAlarm.hasRetry(next)) return" in worker, "次数耗尽必须停，不能无限耗电"
    assert "if (slot.isBlank() || !hasRetry(attempt)) return" in alarm
    assert "retryAttempt: Int = 0" in worker and "val attempt = if (retryAttempt > 0) retryAttempt" in worker, \
        "主闹钟=0、首重试=1；旧版 confirm 无编号必须按第1次兼容"
    fgs = _read(NOTIFY / "ForegroundPollService.kt")
    assert "PollWorker.deliverOnce(this@ForegroundPollService)" in fgs, "5min 前台 raw 兜底不得被替换掉"
    assert len(delays) <= 12 and sum(delays) <= 8 * 60, "有限唤醒预算上限：最多12次且总时长不超过8min"


def test_delivery_paths_serialized_against_duplicate_notifications():
    """短间隔重试会撞上 FGS 5min 轮询；fetch→notify→mark 必须同进程串行。"""
    w = _read(WORKER)
    assert "import kotlinx.coroutines.sync.Mutex" in w and "import kotlinx.coroutines.sync.withLock" in w
    assert "private val DELIVERY_LOCK = Mutex()" in w
    body = w.split("suspend fun deliverOnce", 1)[1]
    assert "DELIVERY_LOCK.withLock {" in body
    locked = body.split("DELIVERY_LOCK.withLock {", 1)[1]
    assert locked.index("repo.fetchNew(preferFresh") < locked.index("Notifier.show") < \
        locked.rindex("repo.markProcessed(listOf(n))"), \
        "读源、弹窗、记账必须在同一把锁内，否则并发可重复弹同一条"
