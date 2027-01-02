# -*- coding: utf-8 -*-
"""P3补剂打卡/撤销底层守卫；行为主证SupplementIntakeRulesTest/StoreTest。尚未接提醒/UI，不代表已上线。"""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
HEALTH=ROOT/"app/app/src/main/java/com/example/butler/health"
TESTS=ROOT/"app/app/src/test/java/com/example/butler/health"
def _s(p): return p.read_text(encoding="utf-8")

def test_supplement_checkin_rules_and_store_stay_honest_and_checked():
    rules=_s(HEALTH/"SupplementIntakeRules.kt"); store=_s(HEALTH/"HealthStore.kt")
    for token in (
                  "data class SupplementComponentTotal(val component: SupplementComponent, val total: Double, val state: SupplementCheckState)",
                  "fun componentsOf(item: SupplementItem): List<SupplementComponent> = item.components.ifEmpty",
                  "c.targetAmount == 0.0 -> SupplementCheckState.TAKEN_NO_TARGET",
                  "total < c.targetAmount -> SupplementCheckState.BELOW", "else -> SupplementCheckState.ACHIEVED",
                  "mine.any { !validLog(item, it) } -> SupplementDayRow(item, SupplementCheckState.UNKNOWN, null, 0)",
                  "val overflow = totals.any { !it.total.isFinite() }", "if (multi || overflow) null else totals.first().total",
                  "componentsOf(item).map", "if (multi) BigDecimal.valueOf(c.dosage).multiply(BigDecimal.valueOf(mine.size.toLong())) else mine.fold",
                  "dayLogs.count { it.supplementId !in knownIds }", "已删除补剂的旧打卡"):
        assert token in rules, f"补剂规则契约缺：{token}"
    for forbidden in ("SharedPreferences", "AlarmManager", "Notification", "HealthHooks", "Http"):
        assert forbidden not in rules, f"纯规则越界依赖：{forbidden}"
    log=store[store.index("fun logSupplementTaken("):store.index("fun removeSupplementTaken(")]
    for token in ("val item = supplementLibrary(ctx).firstOrNull { it.id == supplementId }", "if (indexes.size > 1) return@synchronized HealthWriteResult.FAILED",
                  "if (indexes.size == 1) rows[indexes.single()] = row", "if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED",
                  "rows.add(row)", "commitRows(ctx, KEY_SUPPLEMENT_LOGS, rows)"):
        assert token in log, f"检查式打卡缺：{token}"
    for forbidden in ("saveRows(", ".apply()", "takeLast("):
        assert forbidden not in log, f"打卡不得绕过回滚/淘汰旧记录：{forbidden}"
    undo=store[store.index("fun removeSupplementTaken("):store.index("// ---- workout_plans ----")]
    for token in ("if (indexes.size != 1) return@synchronized HealthWriteResult.FAILED", "rows.removeAt(indexes.single())", "commitRows(ctx, KEY_SUPPLEMENT_LOGS, rows)"):
        assert token in undo, f"撤销打卡缺检查式契约：{token}"
    for forbidden in ("rows.clear(", "removeAt(0)", "saveRows(", ".apply()", "removeSupplement("):
        assert forbidden not in undo, f"撤销打卡不得误删资料/绕回滚：{forbidden}"

def test_supplement_behavior_tests_exist_and_ui_remains_planned():
    r=_s(TESTS/"SupplementIntakeRulesTest.kt"); st=_s(TESTS/"SupplementIntakeStoreTest.kt")
    for name in ("checkInUsesOwnDosageAndValidDateFinitePositiveTimeNeverInventsRecommendedDose", "sameSupplementProgressOnlyComparesSameUnitDoseToOptionalTarget",
                 "notTakenMissingOtherDayAndUnknownSupplementAreDistinctNoFalseAchievement", "corruptedLogsOrInvalidItemsOrTargetsBecomeUnknownNotAchieved",
                 "overflowedDoseSumBecomesUnknownAndZeroTargetIsNeverAchieved"):
        assert name in r, f"补剂纯规则测试缺：{name}"
    for name in ("checkedInFromLibraryOwnDoseSameDaySingleRowOtherDaySeparate", "invalidUnknownOrBadDateNeverWritesAndRemoveOnlyTarget",
                 "itemWithBadDoseCannotCreateLogAndAmbiguousExistingRowsReject", "commitFailureRollsBackLogAndUndoWithoutLeakAndCapacityNeverEvicts"):
        assert name in st, f"补剂存储测试缺：{name}"
    pre=_s(ROOT/"tools/preflight_ci.py"); assert "tests/test_health_supplement_intake_guard.py" in pre
    hub=(_s(ROOT/"app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt") + _s(ROOT/"app/app/src/main/java/com/example/butler/presentation/health/HealthBodyController.kt"))
    row=next(l for l in hub.splitlines() if '"补剂打卡与提醒"' in l and l.strip().startswith("HubItem("))
    assert 'badge = "可用", onClick = onOpenSupplements' in row and 'enabled = false' not in row, "补剂打卡与提醒真实接线后应可用"
    assert '"补剂打卡" -> SupplementIntakeScreen(onBack = subBack)' in hub and 'onOpenSupplements = { subRoute = "补剂打卡" }' in hub
    ui = (_s(ROOT / "app/app/src/main/java/com/example/butler/ui/SupplementIntakeScreen.kt") + _s(ROOT / "app/app/src/main/java/com/example/butler/presentation/health/SupplementIntakeController.kt"))
    for token in ("HealthStore.supplementLibrary(ctx)", "HealthStore.supplementLogs(ctx)", "HealthStore.logSupplementTaken(ctx, itemId, day, System.currentTimeMillis())",
                  "HealthStore.removeSupplementTaken(ctx, day, itemId)", "SupplementIntakeRules.dailySummary(day, items, logs)",
                  "未设目标不算达标", "不推荐剂量", "送达提醒尚未接入", "supp_summary_text"):
        assert token in ui, f"补剂真实UI缺契约：{token}"
    for forbidden in ("AlarmManager", "Notification", "HealthHooks", "CloudSync", "performGlobalAction", "FoodItem("):
        assert forbidden not in ui, f"补剂UI越界：{forbidden}"
    ui_t = _s(ROOT / "app/app/src/test/java/com/example/butler/ui/SupplementIntakeUiTest.kt")
    for name in ("emptyLibraryShowsNoSeedAndNoCheckIn", "checkInUsesOwnDoseUndoRemovesOnlyThatLogAndSameDayCannotDouble",
                 "reachingSelfSetTargetAchievesAndDaySwitchKeepsOtherDayUntaken", "failedCheckedLogKeepsHonestNoticeAndNoLog"):
        assert name in ui_t, f"补剂真实Compose测试缺：{name}"
