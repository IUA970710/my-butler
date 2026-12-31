# -*- coding: utf-8 -*-
"""A378 P5可调提醒设置/决策纯规则与本机存储底层守卫。行为主证HealthReminderRulesTest/SettingsStoreTest。
尚无提醒生产接线/设置UI，不代表已上线或会实际发通知。"""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
HEALTH=ROOT/"app/app/src/main/java/com/example/butler/health"
TESTS=ROOT/"app/app/src/test/java/com/example/butler/health"
def _s(p): return p.read_text(encoding="utf-8")

def test_p5_reminder_config_and_rules_are_user_tunable_pure_and_never_diagnose():
    src=_s(HEALTH/"HealthReminderRules.kt")
    for token in ("data class HealthReminderConfig(", "val overeatEnabled: Boolean = false", "val undereatEnabled: Boolean = false", "val inactivityEnabled: Boolean = false", "val recoveryEnabled: Boolean = false", "val undereatAfterMinute: Int = 21 * 60", "val inactivityDays: Int = 7", "val recoveryLoadDays: Int = 3", "val recoveryFatigueThreshold: Int = 7", "val quietStartMinute: Int = 22 * 60", "val quietEndMinute: Int = 7 * 60", "val cooldownMinutes: Int = 180", "val maxPerTypePerDay: Int = 2", "可恢复默认", "不诊断疾病", "不是医疗诊断", "默认全部关闭"):
        assert token in src, f"P5提醒用户可调/默认全关/非诊断契约缺：{token}"
    for token in ("fun validate(c: HealthReminderConfig): List<String>", "if (c.inactivityDays !in 1..60)", "if (c.recoveryLoadDays !in 2..14)", "if (c.recoveryFatigueThreshold !in 1..10)", "if (c.cooldownMinutes !in 0..1440)", "if (c.maxPerTypePerDay !in 1..24)", "else minute >= c.quietStartMinute || minute < c.quietEndMinute", "if (!enabled) return ReminderDecision(type, ReminderDecisionStatus.SKIP_DISABLED", "if (inQuietHours(c, input.nowMinute)) return ReminderDecision(type, ReminderDecisionStatus.SKIP_QUIET", "if (delta < c.cooldownMinutes * 60_000L)", ">= c.maxPerTypePerDay", "input.intake == null || !input.intake.kcal.isFinite()", "input.nowMinute < c.undereatAfterMinute", "input.lastWorkoutAtMs == null -> ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA", "input.consecutiveTrainingDays == null || input.fatigueScore == null -> ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA", "input.consecutiveTrainingDays >= c.recoveryLoadDays && input.fatigueScore >= c.recoveryFatigueThreshold"):
        assert token in src, f"P5提醒决策边界缺：{token}"
    for forbidden in ("Context", "SharedPreferences", "Http", "AlarmManager", "NotificationManager", "HealthHooks", "setExact", "BMI", "诊断结果"):
        assert forbidden not in src, f"P5提醒纯规则越界/做诊断：{forbidden}"

def test_p5_settings_storage_is_checked_and_behaviour_tests_exist_but_not_wired():
    store=_s(HEALTH/"HealthStore.kt")
    seg=store[store.index("fun healthReminderConfig("):store.index("fun resetHealthReminderConfig(")]
    for token in ("if (f.size != 13)", "return@synchronized HealthReminderConfig()", "HealthReminderRules.validate(c).isNotEmpty()", "fun saveHealthReminderConfig(ctx: Context, c: HealthReminderConfig): HealthWriteResult", "commitText(ctx, KEY_HEALTH_REMINDER_CONFIG, payload)", "KEY_HEALTH_REMINDER_CONFIG"):
        assert token in seg or token in store, f"提醒设置存储缺安全读/检查式写：{token}"
    for forbidden in ("saveRows(","commitRows(",".apply()", "AlarmManager", "Notification"):
        assert forbidden not in seg, f"提醒设置存储越界：{forbidden}"
    for fname,names in (("HealthReminderRulesTest.kt",("defaultsAreAllOffAndInvalidSettingsNeverSend","overeatingUsesOnlyKnownIntakeAndUsersUpperLimitStrictBoundary","undereatingWaitsForUserCheckTimeAndNeverJudgesUnknownOrZeroTarget","cooldownAndDailyCapArePerTypeAndBoundaryAware","inactivityNeedsARealLastWorkoutAndUsesUserDayThreshold","recoveryRequiresBothConsecutiveLoadAndSubjectiveFatigueAtUserThresholds")),("HealthReminderSettingsStoreTest.kt",("missingOrCorruptSettingsReadSafeAllOffDefaultsAndNeverTouchOtherData","userSavedAdjustmentsRoundTripAndResetOnlyWhenRequested","failedCommitRollsBackPreviousUserSettings"))):
        src=_s(TESTS/fname)
        for name in names: assert name in src, f"缺P5行为验证：{name}"
    pre=_s(ROOT/"tools/preflight_ci.py")
    assert "tests/test_health_p5_reminder_rules_guard.py" in pre
    hub=_s(ROOT/"app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt")
    assert "HealthReminderSettingsScreen(" not in hub and "WorkoutPlanScreen(" not in hub, "P5设置/提醒生产接线未完成时不得提前点亮占位"

def test_p5_settings_real_compose_is_user_tunable_honest_and_not_yet_wired_to_notifications():
    ui=_s(ROOT/"app/app/src/main/java/com/example/butler/ui/HealthReminderSettingsScreen.kt")
    for token in ("HealthStore.healthReminderConfig(ctx)","HealthStore.saveHealthReminderConfig(ctx, candidate)","HealthStore.resetHealthReminderConfig(ctx)","HealthStore.dailyTargets(ctx)","HealthReminderRules.validate(candidate)","if (ua == null || qs == null || qe == null)","HH:mm（00:00–23:59）","必须是完整整数","rem_enable_overeat","rem_enable_undereat","rem_enable_inactivity","rem_enable_recovery","rem_enable_quiet","rem_undereat_after","rem_inactivity_days","rem_recovery_days","rem_fatigue_threshold","rem_quiet_start","rem_quiet_end","rem_cooldown","rem_daily_cap","confirmReset","不会改你的热量/营养目标、身体数据、训练或消费记录，也不会删除已保存的提醒证据","保存设置不会立即产生系统提醒","恢复默认提醒设置？","不是医疗诊断"):
        assert token in ui, f"P5设置真实UI缺可调/校验/恢复/诚实说明：{token}"
    for forbidden in ("saveNutritionTargets","saveDailyTargets","HealthStore.saveBodyProfile","HealthStore.addWorkoutLog","AutoBookStore","AssetStore","AlarmManager","NotificationManager","requestPermission","Http","HealthHooks."):
        assert forbidden not in ui, f"P5设置UI越界：{forbidden}"
    t=_s(ROOT/"app/app/src/test/java/com/example/butler/ui/HealthReminderSettingsUiTest.kt")
    for name in ("userAdjustsAllThresholdsSavesOnlySettingsAndHonestlySaysNotificationNotWired","invalidClockOrNonIntegerNeverOverwritesPreviouslySavedRules","resetRequiresConfirmationAndRestoresDefaultsWithoutTouchingTargetsOrEvidence"):
        assert name in t, f"缺P5设置真实Compose行为测试：{name}"
    hub=_s(ROOT/"app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt")
    assert "HealthReminderSettingsScreen(" not in hub, "P5生产通知/证据录入/总账未完成前不提前点亮设置入口"

