# -*- coding: utf-8 -*-
"""P3补剂提醒计划/去重纯规则守卫。行为主证SupplementReminderRulesTest。仅计划状态机，未实现AlarmManager/通知/接收器，不能当作提醒已上线。"""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
HEALTH=ROOT/"app/app/src/main/java/com/example/butler/health"
TESTS=ROOT/"app/app/src/test/java/com/example/butler/health"
def _s(p): return p.read_text(encoding="utf-8")

def test_reminder_rules_are_pure_idempotent_and_do_not_claim_real_delivery():
    src=_s(HEALTH/"SupplementReminderRules.kt")
    for token in ("const val DELAY_MS = 30 * 60_000L", "const val MAX_LATE_MS = 2 * 60 * 60_000L",
                  "if (etaAtMs <= 0L || etaAtMs > Long.MAX_VALUE - DELAY_MS) return null",
                  "if (old.any { !pending(it) }) return ReminderTransition(emptyList(), emptySet(), false)",
                  "if (at <= nowMs) return ReminderTransition(emptyList(), remove, false)",
                  "filter(::pending).map { it.dedupKey }.toSet()",
                  "if (current == null || current.type != ReminderType.SUPPLEMENT || current.dedupKey != expectedDedupKey) return ReminderFireDecision.SKIP_CANCELLED",
                  "if (current.firedAt != null || current.ackedAt != null) return ReminderFireDecision.SKIP_DUPLICATE",
                  "if (nowMs - current.scheduledAt > MAX_LATE_MS) return ReminderFireDecision.SKIP_STALE",
                  "if (shouldFire(current, expectedDedupKey, nowMs) == ReminderFireDecision.DELIVER) current!!.copy(firedAt = nowMs) else null",
                  "if (current.firedAt == null || current.ackedAt != null || nowMs < current.firedAt) return null",
                  "实际AlarmManager/通知接线必须另验，不代表提醒已启用"):
        assert token in src, f"补剂提醒纯规则缺契约：{token}"
    for forbidden in ("import android.", "PendingIntent", "AlarmManager.", "Notification", "WorkManager", "SharedPreferences", "Http"):
        assert forbidden not in src, f"纯计划规则不得偷接系统/网络：{forbidden}"

def test_reminder_edge_tests_exist_and_real_reminder_is_not_yet_wired():
    t=_s(TESTS/"SupplementReminderRulesTest.kt")
    for name in ("etaPlusThirtyMinutesMatchesExistingHookAndRejectsInvalidOrOverflow", "detectionSchedulesExactlyOneAndRepeatedSameFrameIsIdempotent",
                 "etaChangeReplacesOnlyOwnStalePendingWithNewKeyAndSchedulesNewTime", "pastOrOverflowEtaCancelsOldPendingButNeverSchedulesNew",
                 "cancellationOnlyWithdrawsPendingAndNeverErasesFiredOrAckedEvidence", "fireDecisionHandlesEarlyCancelledDuplicateStaleAndHonestMarkFired",
                 "acknowledgementRequiresActuallyFiredAndCannotBeRepeatedOrBackdated"):
        assert name in t, f"补剂提醒纯规则测试缺：{name}"
    st=_s(TESTS/"SupplementReminderStoreTest.kt")
    for name in ("detectedTransitionPersistsExactlyOnePendingAndSameFrameDoesNotDuplicate", "etaChangeAtomicallyRemovesOwnStaleAndUpsertsNewWhileOtherTypesSurvive",
                 "invalidStatesRejectedBeforeAnyCommitAndFailedCommitRestoresWholeOldList", "maxCapacityRejectsNewButEditingExistingStillWorks"):
        assert name in st, f"提醒持久化行为测试缺：{name}"
    store=_s(HEALTH/"HealthStore.kt"); apply=store[store.index("fun applyReminderChanges("):store.index("private fun workType(")]
    for token in ("s.type != ReminderType.SUPPLEMENT || !s.dedupKey.startsWith(\"supplement:\") || s.scheduledAt <= 0L", "s.ackedAt < s.firedAt",
                  "rows.removeAll { row -> row.size >= 5 && row[4] in transition.removeKeys }", "if (rows.size > MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED", "commitRows(ctx, KEY_REMINDER_STATE, rows)"):
        assert token in apply, f"提醒事务缺契约：{token}"
    for forbidden in ("saveRows(", ".apply()", "rows.clear(", "takeLast("):
        assert forbidden not in apply, f"提醒事务不得绕过回滚/淘汰/清整表：{forbidden}"
    android=_s(HEALTH/"SupplementReminderScheduler.kt")
    for token in ("fun canScheduleExact(ctx: Context)", "if (!canScheduleExact(ctx)) return false", "setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, state.scheduledAt", "catch (_: SecurityException) { false }", "class SupplementReminderReceiver : BroadcastReceiver()", "class SupplementReminderBootReceiver : BroadcastReceiver()", "Intent.ACTION_BOOT_COMPLETED", "if (!notificationsAllowed(ctx)) return false", "if (SupplementReminderRules.shouldFire(state, key, nowMs) != ReminderFireDecision.DELIVER) return false", "if (HealthStore.applyReminderChanges(ctx, ReminderTransition(listOf(fired), emptySet(), false)) != HealthWriteResult.OK) return false", "setSmallIcon(R.drawable.ic_stat_hengxu)", "但默认关闭，只有用户明确开启且授权后才注册"):
        assert token in android, f"提醒实际组件缺边界/诚实契约：{token}"
    assert "HealthHooks." not in android and "AutoBookService" not in android and "setRepeating(" not in android, "不得偷启用/改用重复不精确闹钟"
    assert "Intent(ctx, SupplementIntakeActivity::class.java)" in android and "MainActivity" not in android, "补剂通知应直达自己的打卡页，不得回首页或占本地任务跳转"
    manifest=_s(ROOT/"app/app/src/main/AndroidManifest.xml")
    assert '.ui.SupplementIntakeActivity' in manifest, "补剂打卡Activity须注册"
    at_st=_s(TESTS/"SupplementReminderAndroidTest.kt")
    assert "SupplementIntakeActivity::class.java.name, shadowOf(posted.contentIntent).savedIntent.component?.className" in at_st
    activity=_s(ROOT/"app/app/src/main/java/com/example/butler/ui/SupplementIntakeActivity.kt")
    assert "SupplementIntakeScreen(onBack = { finish() })" in activity and "Http" not in activity and "AutoBookStore" not in activity
    assert "HealthStore.supplementReminderEnabled(ctx)" in android and "fun onMealDetected(ctx: Context, shop: String, dish: String, pkg: String, etaAtMs: Long, nowMs: Long, stableOrderKey: String? = null)" in android
    svc=_s(ROOT/"app/app/src/main/java/com/example/butler/autobook/AutoBookService.kt")
    assert "com.example.butler.health.SupplementReminderCoordinator.onMealDetected(this, eta.shop, eta.dish, pkg, eta.etaAtMs, now, eta.orderKey)" in svc, "送达hook应传同单稳定orderKey，不能ETA变即重复提醒"
    assert "coordinatorDefaultOffDoesNothingAndEnabledEtaChangeReplacesSameStableOrderPlan" in at_st
    assert "explicitCanceledOrderWithdrawsOnlyOwnPendingAndNeverDeletesOtherOrderOrFiredEvidence" in at_st
    assert "if (ended.phase == DeliveryPhase.CANCELED) try { com.example.butler.health.SupplementReminderCoordinator.cancelOrder(this, ended.orderKey) } catch (_: Exception) { }" in svc, "只有明确CANCELED终态才可撤本单pending"
    assert "fun cancelOrder(ctx: Context, stableOrderKey: String): Boolean" in android and "if (tr.removeKeys.isEmpty()) return false" in android
    assert '.health.SupplementReminderReceiver' in manifest and '.health.SupplementReminderBootReceiver' in manifest
    at=_s(TESTS/"SupplementReminderAndroidTest.kt")
    for name in ("duePendingDeliversOnceMarksFiredAndRepeatedAlarmDoesNotNotifyAgain", "earlyOrCancelledKeyNeverFiresOrForksUnknownNotification", "missingPostNotificationPermissionNeverMarksFiredOrPosts"):
        assert name in at, f"提醒实际通道测试缺：{name}"
    pre=_s(ROOT/"tools/preflight_ci.py"); assert "tests/test_health_supplement_reminder_guard.py" in pre
    hook=_s(HEALTH/"HealthContracts.kt")
    assert "object NoOpReminderSink : ReminderSink" in hook and "var reminderSink: ReminderSink = NoOpReminderSink" in hook, "提醒未接实际通道不得默认改生产钩子"
    hub=_s(ROOT/"app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt")
    row=next(l for l in hub.splitlines() if '"补剂打卡与提醒"' in l and l.strip().startswith("HubItem("))
    assert 'badge = "可用", onClick = onOpenSupplements' in row and 'enabled = false' not in row, "仅补剂真实闭环可点亮；训练等其它未完成入口仍灰显"
