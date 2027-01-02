# -*- coding: utf-8 -*-
"""A378 P5可调提醒设置/决策纯规则与本机存储底层守卫。行为主证HealthReminderRulesTest/SettingsStoreTest。
尚无提醒生产接线/设置UI，不代表已上线或会实际发通知。"""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
HEALTH=ROOT/"app/app/src/main/java/com/example/butler/health"
TESTS=ROOT/"app/app/src/test/java/com/example/butler/health"
UI=ROOT/"app/app/src/main/java/com/example/butler/ui"
UI_TESTS=ROOT/"app/app/src/test/java/com/example/butler/ui"
def _s(p): return p.read_text(encoding="utf-8")

def test_p5_reminder_config_and_rules_are_user_tunable_pure_and_never_diagnose():
    src=_s(HEALTH/"HealthReminderRules.kt")
    for token in ("data class HealthReminderConfig(", "val overeatEnabled: Boolean = false", "val undereatEnabled: Boolean = false", "val inactivityEnabled: Boolean = false", "val recoveryEnabled: Boolean = false", "val undereatAfterMinute: Int = 21 * 60", "val inactivityDays: Int = 7", "val recoveryLoadDays: Int = 3", "val recoveryFatigueThreshold: Int = 7", "val quietStartMinute: Int = 22 * 60", "val quietEndMinute: Int = 7 * 60", "val cooldownMinutes: Int = 180", "val maxPerTypePerDay: Int = 2", "可恢复默认", "不诊断疾病", "不是医疗诊断", "默认全部关闭"):
        assert token in src, f"P5提醒用户可调/默认全关/非诊断契约缺：{token}"
    for token in ("fun validate(c: HealthReminderConfig): List<String>", "if (c.inactivityDays !in 1..60)", "if (c.recoveryLoadDays !in 2..14)", "if (c.recoveryFatigueThreshold !in 1..10)", "if (c.cooldownMinutes !in 0..1440)", "if (c.maxPerTypePerDay !in 1..24)", "else minute >= c.quietStartMinute || minute < c.quietEndMinute", "if (!enabled) return ReminderDecision(type, ReminderDecisionStatus.SKIP_DISABLED", "if (inQuietHours(c, input.nowMinute)) return ReminderDecision(type, ReminderDecisionStatus.SKIP_QUIET", "if (delta < c.cooldownMinutes * 60_000L)", ">= c.maxPerTypePerDay", "val validIntake = input.intake != null && listOf(input.intake.kcal, input.intake.carbG, input.intake.proteinG, input.intake.fatG).all { it.isFinite() && it >= 0.0 }", "input.nowMinute < c.undereatAfterMinute", "t.carbMax > 0.0 && input.intake!!.carbG > t.carbMax", "t.proteinMin > 0.0 && input.intake!!.proteinG < t.proteinMin", "!anyMax", "!anyMin", "input.lastWorkoutAtMs == null -> ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA", "input.consecutiveTrainingDays == null || input.fatigueScore == null -> ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA", "input.consecutiveTrainingDays >= c.recoveryLoadDays && input.fatigueScore >= c.recoveryFatigueThreshold"):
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
    assert "HealthReminderSettingsScreen(" not in hub, "P5设置/提醒生产接线未完成时不得提前点亮占位"

def test_p5_settings_real_compose_is_user_tunable_honest_and_not_yet_wired_to_notifications():
    ui=(_s(ROOT/"app/app/src/main/java/com/example/butler/ui/HealthReminderSettingsScreen.kt") + _s(ROOT/"app/app/src/main/java/com/example/butler/presentation/health/HealthReminderSettingsController.kt"))
    for token in ("HealthStore.healthReminderConfig(ctx)","HealthStore.saveHealthReminderConfig(ctx, candidate)","HealthStore.resetHealthReminderConfig(ctx)","HealthStore.dailyTargets(ctx)","HealthReminderRules.validate(candidate)","if (ua == null || qs == null || qe == null)","HH:mm（00:00–23:59）","必须是完整整数","rem_enable_overeat","rem_enable_undereat","rem_enable_inactivity","rem_enable_recovery","rem_enable_quiet","rem_undereat_after","rem_inactivity_days","rem_recovery_days","rem_fatigue_threshold","rem_quiet_start","rem_quiet_end","rem_cooldown","rem_daily_cap","confirmReset","不会改你的热量/营养目标、身体数据、训练或消费记录，也不会删除已保存的提醒证据","间隔至少15分钟","恢复默认提醒设置？","不是医疗诊断"):
        assert token in ui, f"P5设置真实UI缺可调/校验/恢复/诚实说明：{token}"
    for forbidden in ("saveNutritionTargets","saveDailyTargets","HealthStore.saveBodyProfile","HealthStore.addWorkoutLog","AutoBookStore","AssetStore","AlarmManager","NotificationManager","requestPermission","Http","HealthHooks."):
        assert forbidden not in ui, f"P5设置UI越界：{forbidden}"
    hub=_s(ROOT/"app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt")
    assert 'HubItem("练", "训练计划与消耗", "徒手/负重 · 按日打钩 · 可选MET估算 · 手动骑行", badge = "可用", onClick = onOpenWorkout)' in hub
    train=(_s(ROOT/"app/app/src/main/java/com/example/butler/ui/WorkoutPlanScreen.kt") + _s(ROOT/"app/app/src/main/java/com/example/butler/presentation/health/WorkoutPlanControllers.kt"))
    assert "HealthReminderSettingsScreen(onBack = { controller.closeReminderSettings() })" in train and "workout_open_reminder_settings" in train and "提醒规则与后台检查设置（周期检查，不保证准点）" in train, "已可用的训练入口应让用户真正到达规则设置，并诚实标注周期检查不保证准点"
    assert "reminderRulesAreReachableFromTrainingPageAndStatePeriodicBestEffortBoundary" in _s(ROOT/"app/app/src/test/java/com/example/butler/ui/WorkoutPlanUiTest.kt")
    t=_s(ROOT/"app/app/src/test/java/com/example/butler/ui/HealthReminderSettingsUiTest.kt")
    for name in ("userAdjustsAllThresholdsSavesAndArrangesPeriodicChecksWithHonestDeliveryBoundary","invalidClockOrNonIntegerNeverOverwritesPreviouslySavedRules","resetRequiresConfirmationAndRestoresDefaultsWithoutTouchingTargetsOrEvidence"):
        assert name in t, f"缺P5设置真实Compose行为测试：{name}"
    hub=_s(ROOT/"app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt")
    assert "HealthReminderSettingsScreen(" not in hub, "P5生产通知/证据录入/总账未完成前不提前点亮设置入口"

def test_recovery_self_report_inputs_stay_optional_honest_and_not_auto_filled():
    rules=_s(HEALTH/"RecoveryCheckInRules.kt")
    for token in ("data class RecoveryCheckIn(","val consecutiveTrainingDays: Int? = null","val fatigueScore: Int? = null",'v.consecutiveTrainingDays !in 0..365','v.fatigueScore !in 0..10','v.consecutiveTrainingDays == null && v.fatigueScore == null','if (v == null) (null to null)',"缺失保持null","任一项没填，就不判断恢复提醒"):
        assert token in rules, f"恢复自述缺可选/边界/诚实说明：{token}"
    for forbidden in ("Context","SharedPreferences","Http","AlarmManager","Notification","HealthHooks","?: 0"):
        assert forbidden not in rules, f"恢复纯规则越界/默认补值：{forbidden}"
    store=_s(HEALTH/"HealthStore.kt")
    seg=store[store.index("fun recoveryCheckIns("):store.index("fun reminderStates(")]
    for token in ("RecoveryCheckInRules.normalize(v)","if (matches.size > 1) return@synchronized HealthWriteResult.FAILED","if (matches.size == 1) rows[matches.single().index] = row",'if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED',"commitRows(ctx, KEY_RECOVERY_CHECKINS, rows)","rows.removeAt(matches.single().index)"):
        assert token in seg, f"恢复自述存储缺检查式/边界：{token}"
    for forbidden in ("saveRows(","rows.clear(",".apply()"):
        assert forbidden not in seg
    t=_s(TESTS/"RecoveryCheckInStoreTest.kt")
    for name in ("missingOrBadScoresNeverBecomeZeroAndPartialEntriesKeepMissingNull","savingSameDayUpdatesInPlaceAndDoesNotAlterConfigTargetsOrOtherDays","malformedStoredRowsAreIgnoredNotCoercedToZeroAndRulesActuallyGateInsufficientData"):
        assert name in t
    ui=(_s(ROOT/"app/app/src/main/java/com/example/butler/ui/WorkoutPlanScreen.kt") + _s(ROOT/"app/app/src/main/java/com/example/butler/presentation/health/WorkoutPlanControllers.kt"))
    for token in ("HealthStore.recoveryCheckInFor(ctx, selectedDay)", "RecoveryCheckInRules.EXPLANATION", "HealthStore.saveRecoveryCheckInChecked(ctx, v)", "HealthStore.removeRecoveryCheckInChecked(ctx, selectedDay)", "缺失不会补0，也不会单独据此发恢复提醒", "不自动读取训练/手环", "不会立即发系统提醒", "确认清除", "只移除 "):
        assert token in ui, f"真实恢复自述UI缺用户自填/缺失不推断/确认清除：{token}"
    for forbidden in ("HealthHooks.", "RecoveryCheckInRules.inputFor", "HealthReminderRules.evaluate", "Notification", "AlarmManager", "HealthStore.addWorkoutLog"):
        assert forbidden not in ui, f"恢复自述UI不得自动推断、改训练或擅自发通知：{forbidden}"
    assert "dailyRecoverySelfReportStaysUserEnteredPartialAndNeverChangesPlansOrSettings" in _s(ROOT/"app/app/src/test/java/com/example/butler/ui/WorkoutPlanUiTest.kt")

def test_p5_context_builder_reads_only_real_known_inputs_and_does_not_deliver_notifications():
    b=_s(HEALTH/"HealthReminderContextBuilder.kt")
    for token in ("HealthMealSources.fromOrders(AutoBookStore.loadTxns(ctx), HealthStore.mealPortions(ctx))","it.txnId == null || it.txnId in active","if (summary.isComplete) summary.totals else null","HealthStore.workoutLogs(ctx)","t > 0L && t <= nowMs","HealthStore.recoveryCheckInFor(ctx, day)","RecoveryCheckInRules.inputFor(recovery)","it.type != ReminderType.SUPPLEMENT","it.firedAt != null && it.firedAt!! > 0L","HealthStore.dayKey(it.firedAt!!) == day","HealthReminderInput(nowMs, minute, day, intake"):
        assert token in b, f"P5生产上下文缺只读已知/用户自述/冷却边界：{token}"
    for forbidden in ("Http","NotificationManager","AlarmManager","sendBroadcast","HealthHooks.","saveReminderState(","saveRecoveryCheckInChecked(","addMeal(","AutoBookStore.commit","addWorkoutLog(","update("):
        assert forbidden not in b, f"P5上下文组装越界写/发通知/联网：{forbidden}"
    t=_s(TESTS/"HealthReminderContextBuilderTest.kt")
    for name in ("missingMealsStayUnknownAndCompleteRealMealCanTriggerUserEnabledOvereatWithCooldownEvidence","workoutAndRecoveryComeOnlyFromRealLogsAndUserSelfReportNeverFootstepsOrMissingZero"):
        assert name in t

def test_p5_settings_preview_is_read_only_and_never_claims_notification_delivery():
    p=(_s(UI/"HealthReminderSettingsScreen.kt") + _s(ROOT/"app/app/src/main/java/com/example/butler/presentation/health/HealthReminderSettingsController.kt"))
    for token in ('按已保存规则和当前记录预览（不发通知）','本次预览仅判断是否建议提醒，不会发通知，也不写入已提醒记录。','HealthReminderRules.evaluate(saved, HealthReminderContextBuilder.build(ctx, System.currentTimeMillis(), saved))','reminder_preview_result','reminderDecisionLabel(d.status)'):
        assert token in p, f"设置预览缺只读上下文/明确不发通知边界：{token}"
    assert 'preview = null; previewError = "读取当前本机记录失败，本次不判断也不发提醒"' in p
    # 已交付的恢复自述入口不能被旧文案抹掉；已接周期检查但绝不能声称准点/已展示/自动由自述立即触发。
    assert "训练页的恢复自述中手动填写" in p and "填写自述不会立即触发通知" in p and "间隔至少15分钟" in p and "可能因省电/后台限制延迟" in p and "预览本身不发通知" in p
    assert "连续训练/自我疲劳的日常录入" not in p and "当前仍未接入自动发通知" not in p and "自动后台发通知仍未接通" not in p
    handler=UI/"WorkoutPlanScreen.kt"
    ws=_s(handler)
    assert "workout_recovery_card" in ws and "RecoverySelfReportSheet(" in ws and "当日恢复自述（由你自己填写）" in ws, "训练页应仍为恢复自述真实可达入口"
    t=_s(UI_TESTS/"HealthReminderSettingsUiTest.kt")
    assert 'savedRulesCanPreviewAgainstRealRecordsWithoutSendingOrRecordingDelivery' in t
    for token in ('assertTrue("预览不能写提醒证据或发通知",HealthStore.reminderStates(ctx).isEmpty())','HealthStore.healthReminderConfig(ctx)','HealthStore.mealEntries(ctx).single().facts.kcal'):
        assert token in t

def test_p5_periodic_worker_is_wired_but_only_commits_permitted_due_user_enabled_rules_at_most_once():
    ui=(_s(UI/"HealthReminderSettingsScreen.kt") + _s(ROOT/"app/app/src/main/java/com/example/butler/presentation/health/HealthReminderSettingsController.kt"))
    for token in ("HealthStore.saveHealthReminderConfig(ctx, candidate)","HealthReminderWorker.sync(ctx)","HealthReminderDelivery.progressText(ctx)","后台检查安排/取消失败","HealthStore.resetHealthReminderConfig(ctx)","四类均关闭，后台检查已取消","Settings.ACTION_APP_NOTIFICATION_SETTINGS","reminder_notification_settings"):
        assert token in ui, f"P5设置未真正接调度/取消/权限状态：{token}"
    w=_s(HEALTH/"HealthReminderWorker.kt")
    for token in ("class HealthReminderWorker(","HealthReminderDelivery.deliverDue(applicationContext, System.currentTimeMillis(), shouldContinue = { !isStopped })","Result.retry()",".result.get(8, TimeUnit.SECONDS) is Operation.State.SUCCESS","catch (_: InterruptedException) { Thread.currentThread().interrupt(); false }","const val WORK_NAME = \"butler_health_rule_checks_v1\"","PeriodicWorkRequestBuilder<HealthReminderWorker>(15, TimeUnit.MINUTES)","ExistingPeriodicWorkPolicy.UPDATE","wm.cancelUniqueWork(WORK_NAME)","catch (_: Exception) { false }"):
        assert token in w, f"P5后台检查缺独立周期/失败返回/取消防爆：{token}"
    for forbidden in ("setExact","PollWorker(","enqueueUniqueWork(","SupplementReminderScheduler.schedule","AutoBookService","sendBroadcast"):
        assert forbidden not in w, f"P5后台检查不得改旧精准补剂或云端链路：{forbidden}"
    d=_s(HEALTH/"HealthReminderDelivery.kt")
    for token in ("!enabledFor(initial, ReminderType.OVEREAT) && !enabledFor(initial, ReminderType.UNDEREAT) && !enabledFor(initial, ReminderType.EXERCISE_DUE) && !enabledFor(initial, ReminderType.REST_DUE)","if (!notificationsUsable(ctx)) return 0","HealthReminderRules.evaluate(initial, input)","if (planned.status != ReminderDecisionStatus.SEND) continue","if (!shouldContinue()) break","val latest = HealthStore.healthReminderConfig(ctx)","HealthReminderContextBuilder.build(ctx, nowMs, latest)", "HealthReminderRules.evaluate(latest, freshInput).firstOrNull","if (HealthStore.recordHealthRuleFired(ctx, decision.type, nowMs, verifyStillDue = true) != HealthWriteResult.OK) continue","if (!shouldContinue()) continue","poster(ctx, decision.type, key, msg, nowMs)","setVisibility(NotificationCompat.VISIBILITY_PRIVATE)","nm.getNotificationChannel(CHANNEL)?.importance != NotificationManager.IMPORTANCE_NONE","val id = 0x4830 + type.ordinal","不保证用户实际看见","不重试以免重复打扰","不是医疗诊断"):
        assert token in d, f"P5真实投递缺用户开启/权限/完整到期/先落意图后通知/隐私与不保证看见：{token}"
    assert d.index("HealthStore.recordHealthRuleFired(ctx, decision.type, nowMs, verifyStillDue = true)") < d.index("poster(ctx, decision.type, key, msg, nowMs)"), "必须先提交投递意图再通知"
    for forbidden in ("setExact","PeriodicWorkRequest","WorkManager","Http","URL(","AutoBookStore.commit","AssetStore","CloudSync","saveNutritionTargets","addWorkoutLog"):
        assert forbidden not in d, f"P5投递核心越界联网/写财务目标/抢旧调度：{forbidden}"
    store=_s(HEALTH/"HealthStore.kt")
    seg=store[store.index("fun recordHealthRuleFired("):store.index("private fun workType(")]
    for token in ("if (type == ReminderType.SUPPLEMENT || nowMs <= 0L) return@synchronized HealthWriteResult.FAILED","val cfg = healthReminderConfig(ctx)","if (!enabled) return@synchronized HealthWriteResult.FAILED","if (verifyStillDue) {","val fresh = HealthReminderContextBuilder.build(ctx, nowMs, cfg)","if (due?.status != ReminderDecisionStatus.SEND) return@synchronized HealthWriteResult.FAILED","if (rows.any {","row[4].startsWith(\"health-rule:\")","lng(row[2])?.let { it > 0L && dayKey(it) != today }","val keepPrior = rows.filter(::oldHealth)","rows.removeAll { oldHealth(it) && it[4] !in keepPrior }","if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED","commitRows(ctx, KEY_REMINDER_STATE, rows)"):
        assert token in seg, f"P5投递意图落库缺非补剂/幂等/满额/事务：{token}"
    tests=_s(TESTS/"HealthReminderDeliveryTest.kt")
    for name in ("onlyUserEnabledCompleteDueRuleCommitsIntentAndPostsPrivateGenericTextThenCooldownDailyCapApply","systemPosterPostsOneRealNotificationAndDeniedPermissionOrPostingFailureNeverLiesAboutRetries","storeCheckedRecordOnlyForHealthRulesAndDoesNotTouchSupplementEvidence","closedHealthChannelIsUnavailableAndDoesNotConsumeCooldownOrClearExistingSupplements","configClosedOrWorkerStoppedRetainsNoFalseNotification","healthEvidencePrunesOnlyOwnOldDaysToLatestForCooldownAndNeverHitsSharedLimitOrDropsSupplements","recoveryClearedBeforeSubmitIsRecheckedAndNeverPostsOnOldSelfReport"):
        assert name in tests
    ut=_s(UI_TESTS/"HealthReminderSettingsUiTest.kt")
    for token in ("WorkManagerTestInitHelper.initializeTestWorkManager(ctx)","assertEquals(\"真实保存后应入队一条周期检查\",1,infos.size)","assertTrue(\"恢复默认应取消后台检查，不继续周期请求\",cancelled.all{it.state.isFinished})"):
        assert token in ut, f"P5真实Compose未验证周期入队/取消：{token}"
    gradle=_s(ROOT/"app/app/build.gradle.kts")
    assert 'testImplementation("androidx.work:work-testing:2.9.1")' in gradle


def test_p5_daily_energy_record_is_honest_partial_and_wired_read_only_into_intake_ledger():
    src=_s(HEALTH/"DailyEnergyRules.kt")
    for token in ("enum class EnergyRecordStatus { KNOWN, NO_RECORDS, INCOMPLETE }","enum class WorkoutEnergySourceKind","sourceKind(log.source)","EnergyRecordStatus.NO_RECORDS","if (missing > 0 || unrecognized > 0) return WorkoutEnergyTotal(EnergyRecordStatus.INCOMPLETE, null","if (intakeKcal != null && activity.status == EnergyRecordStatus.KNOWN && activity.totalKcal != null)","setScale(1, RoundingMode.HALF_UP)","未计算基础代谢或全天总消耗","不是医学结论或热量缺口处方","it > 0.0 && it <= 100_000.0"):
        assert token in src, f"每日能量记录缺未知/不完整/来源/差值边界：{token}"
    for forbidden in ("Context","SharedPreferences","Http","AlarmManager","Notification","HealthHooks","Mifflin","Harris-Benedict","Katch"):
        assert forbidden not in src, f"每日能量纯规则越界或擅自猜基础代谢：{forbidden}"
    ui=(_s(ROOT/"app/app/src/main/java/com/example/butler/ui/HealthIntakeScreen.kt") + _s(ROOT/"app/app/src/main/java/com/example/butler/presentation/health/HealthIntakeController.kt") + _s(ROOT/"app/app/src/main/java/com/example/butler/presentation/health/HealthIntakeEditorController.kt") + _s(ROOT/"app/app/src/main/java/com/example/butler/presentation/health/HealthBalancePresenter.kt"))
    for token in ("DailyEnergyRules.summarize(selectedDay, summary, HealthStore.workoutLogs(ctx).filter { WorkoutPlanRules.storedLocalDate(it) == selectedDay })","RecordedEnergyCard(energyRecord, pal, cs)","没有有效餐次记录（未知，不当作 0 摄入）","不采用部分合计","不当作 0 消耗","其中公式估算","记录尚不完整，不计算摄入与活动差值。","仅来自已保存餐次"):
        assert token in ui, f"真实摄入总账未正确展示每日能量未知/来源/差值：{token}"
    for forbidden in ("AutoBookStore.commit","AutoBookStore.revoke","AssetStore.save","HealthStore.addWorkoutLog","HealthStore.addMeal"):
        assert forbidden not in ui, f"总账卡不得写财务或训练：{forbidden}"
    energy_tests=_s(TESTS/"DailyEnergyRulesTest.kt")
    for name in ("emptyIntakeOrActivityIsUnknownNotZeroAndMissingPartsNeverYieldBalance","knownRecordsSeparateReportedAndEstimatedAndDifferenceIsOnlyRecordedArithmetic","unknownActivitySourcesAndZeroValidRecordsStayIncomplete"):
        assert name in energy_tests, f"缺每日能量规则行为验证：{name}"
    energy_ui_tests=_s(ROOT/"app/app/src/test/java/com/example/butler/ui/HealthIntakeUiTest.kt")
    for name in ("dailyRecordedEnergyCardSeparatesEstimatedActivityAndShowsOnlyRecordedDifference","dailyEnergyCardNeverTreatsMissingMealOrActivityRecordsAsZero"):
        assert name in energy_ui_tests, f"缺每日能量真实总账UI验证：{name}"


