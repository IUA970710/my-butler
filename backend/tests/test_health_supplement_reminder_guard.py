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
    pre=_s(ROOT/"tools/preflight_ci.py"); assert "tests/test_health_supplement_reminder_guard.py" in pre
    hook=_s(HEALTH/"HealthContracts.kt")
    assert "object NoOpReminderSink : ReminderSink" in hook and "var reminderSink: ReminderSink = NoOpReminderSink" in hook, "提醒未接实际通道不得默认改生产钩子"
    hub=_s(ROOT/"app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt")
    row=next(l for l in hub.splitlines() if '"补剂打卡与提醒"' in l and l.strip().startswith("HubItem("))
    assert 'badge = "规划中", enabled = false' in row
