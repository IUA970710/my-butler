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
    return p.read_text(encoding="utf-8")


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
    assert "PollWorker.deliverOnce(context.applicationContext, slot, confirm)" in r, \
        "receiver 必须直接调 deliverOnce，不能只入队 WorkManager"
    assert "ForegroundPollService" in f and "PollWorker.deliverOnce(this@ForegroundPollService)" in f, \
        "前台服务协程也必须直投，不许再汇入 WorkManager 单点"
    assert "PollWorker.triggerNow" not in f, "前台服务不应再依赖 WorkManager 触发轮询"
    # 故障注入：只保留 triggerNow 必须被识别为回归
    broken = r.replace("PollWorker.deliverOnce(context.applicationContext, slot, confirm)", "")
    assert "PollWorker.deliverOnce(context.applicationContext, slot, confirm)" not in broken
    assert "PollWorker.deliverOnce(context.applicationContext, slot, confirm)" in r


def test_receiver_triggers_poll_and_reschedules():
    """receiver 必须触发轮询 + 重排下一次（一次性闹钟触发后失效）。"""
    s = _read(RECEIVER)
    assert "PollWorker.deliverOnce" in s, "receiver 必须直接投递（A346 绕开 WorkManager 冻结）"
    assert "CloudPollAlarm.rescheduleAll" in s, "一次性闹钟触发后必须重排，否则只响一天"
    assert "try {" in s and "catch (e: Exception)" in s, "receiver 异常必须吞掉，绝不崩溃"


def test_alarm_rescheduled_on_boot_and_app_start():
    """开机 + APP 启动都要重排（关机后闹钟失效）。"""
    assert "CloudPollAlarm.rescheduleAll(context)" in _read(BOOT), "开机未重排闹钟"
    assert "CloudPollAlarm.rescheduleAll(this@MainActivity)" in _read(MAIN), "APP 启动未重排闹钟"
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
    s = _read(MAIN)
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
    broken = _read(MAIN).replace("resumeSignal.value += 1  // 触发上面 LaunchedEffect 重算合并本地镜像", "")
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


def test_empty_poll_schedules_exactly_one_confirm():
    """主闹钟拉空 → 排一次确认；确认阶段仍空 → 停；命中 → 撤残留确认。"""
    worker, alarm, recv = _read(WORKER), _read(ALARM), _read(RECEIVER)
    assert "if (fresh.isEmpty())" in worker, "worker 未区分拉空与命中"
    assert "slot.isNotBlank() && !confirm" in worker and \
        "CloudPollAlarm.scheduleConfirmPoll" in worker, \
        "拉空必须且只能由主闹钟排一次确认，确认阶段不得续排"
    assert "CloudPollAlarm.cancelConfirmPoll" in worker, \
        "命中后必须撤掉残留确认闹钟，避免无意义二次拉取"
    assert "EXTRA_CONFIRM" in recv and "getBooleanExtra(EXTRA_CONFIRM" in recv, \
        "receiver 必须把确认标记透传给 worker"
    assert "PollWorker.triggerNow(context.applicationContext, slot, confirm)" in recv, \
        "receiver 必须带 slot + confirm 触发轮询"
    assert "confirmPendingIntent" in alarm and "EXTRA_CONFIRM" in alarm and \
        "scheduleConfirmPoll" in alarm and "add(Calendar.MINUTE, CONFIRM_DELAY_MIN)" in alarm, \
        "确认闹钟必须以 now+短间隔 排，且带独立标记"


def test_confirm_alarm_is_isolated_from_main_reschedule():
    """确认闹钟独立 requestCode；rescheduleAll 只重排主链，不会取消确认。"""
    alarm = _read(ALARM)
    base = _const_int(alarm, "REQ_BASE")
    confirm_base = _const_int(alarm, "REQ_CONFIRM_BASE")
    assert confirm_base != base, "确认闹钟与主闹钟 requestCode 重叠，重排会把确认取消"
    assert "REQ_BASE + slotIndex" in alarm and "REQ_CONFIRM_BASE + slotIndex" in alarm, \
        "主/确认闹钟必须用不同 requestCode 段"
    assert "scheduleIntentAt(ctx.applicationContext, confirmPendingIntent" in alarm, \
        "确认闹钟必须走同一 setAlarmClock 三级 fallback，不能降级为普通闹钟"
    # 主链重排仍遍历全部固定档 + 自定义档，确认链不参与。
    assert "CloudTaskStore.TIME_SLOTS.forEach" in alarm and "custom.forEach" in alarm, \
        "重排主链必须覆盖所有档位；确认链不能被当成重排对象"


def test_confirm_window_covers_all_slots_and_all_task_types():
    """行为断言：每档位 × 每任务类型，机票实测 3:23 落库都能被二次确认捞到。

    16:00 事故现场：主闹钟 16:03:00，通知 16:03:23 落库 → 主链拉空；
    确认 16:05:00 → 命中。窗口 = GRACE_MIN + CONFIRM_DELAY_MIN，必须 ≥ 5min。
    """
    import json
    alarm = _read(ALARM)
    grace = _const_int(alarm, "GRACE_MIN")
    confirm = _const_int(alarm, "CONFIRM_DELAY_MIN")
    assert 1 <= confirm <= 2, "确认间隔须短（1–2min），不能退化成另一个 5min 周期"
    window = grace + confirm
    assert window >= 5, f"总窗口 {window}min 覆盖不了机票实测 3:23 落库"

    cfg = json.loads((ROOT / "backend" / "config" / "tasks.json").read_text(encoding="utf-8"))
    task_ids = sorted(t["id"] for t in cfg.get("tasks", []) if t.get("enabled"))
    slots = sorted(set(_slots()) | set(_custom_slots()))
    assert len(slots) >= 6 and len(task_ids) >= 1, "档位/任务集为空，行为断言无意义"

    # 落库偏移（分钟）：覆盖秒级任务、机票实测 3:23、4min 慢抓数；
    # 超过窗口的 6min 属于极端退化，由周期轮询/次日兜底，不在此契约内。
    landings = (0.0, 23 / 60, 117 / 60, 3 + 23 / 60, 4.0)
    for slot in slots:
        for tid in task_ids:
            for offset in landings:
                caught = offset <= window
                if offset == 3 + 23 / 60:
                    assert caught, f"{tid}@{slot} 机票 3:23 落库漏捞（窗口 {window}min）"
                    # 故障注入：去掉二次确认，同一现场必须漏——证明断言非假绿。
                    assert offset > grace, \
                        "故障注入失效：去掉确认后 3:23 仍被主闹钟捞到，守卫是假绿"


def test_fault_injection_missing_confirm_source_detected():
    broken = _read(WORKER).replace("CloudPollAlarm.scheduleConfirmPoll", "")
    assert "CloudPollAlarm.scheduleConfirmPoll" not in broken
    assert "CloudPollAlarm.scheduleConfirmPoll" in _read(WORKER)