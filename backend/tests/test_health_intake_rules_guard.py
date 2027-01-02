import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
# -*- coding: utf-8 -*-
"""A378 P2 摄入精校/每日总账底层守卫。行为主证在 Kotlin 原生/JVM 与 Robolectric；
本守卫锁不可退回的诚实性契约、旧自动记账仍走原入口、新守卫挂 preflight。
注意：本守卫存在不代表P2已上线；UI接线/整包另需真相与真机证据。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEALTH = ROOT / "app/app/src/main/java/com/example/butler/health"
TESTS = ROOT / "app/app/src/test/java/com/example/butler/health"


def _s(p: Path) -> str:
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def test_p2_pure_rules_keep_precision_identity_and_unknown_honesty():
    rules = _s(HEALTH / "HealthIntakeRules.kt")
    for token in (
        "enum class NutrientBand { BELOW, WITHIN, ABOVE, NO_TARGET, DISABLED, UNKNOWN }",
        "fun calibrate(existing: MealEntry, draft: FoodDraft, now: Long): DraftValidation<MealEntry>",
        "draft.copy(name = existing.name.trim())",
        "precision = NutritionPrecision.CALIBRATED, calibratedAt = now",
        "val isComplete: Boolean get() = validEntries.isNotEmpty() && excludedCount == 0 && totals != null",
        "aggregate == null || excluded > 0 -> nutrientKeys.associateWith { NutrientBand.UNKNOWN }",
        "!targets.enabled -> nutrientKeys.associateWith { NutrientBand.DISABLED }",
        "if (key in invalidTargets) NutrientBand.UNKNOWN",
        "else if (lo == 0.0 && hi == 0.0) NutrientBand.NO_TARGET",
        "hi > 0.0 && value > hi -> NutrientBand.ABOVE",
        "lo > 0.0 && value < lo -> NutrientBand.BELOW",
        "if (exactTotals.any { it > maxRepresentable })",
        "valid.isEmpty()) null else NutritionFacts(",
    ):
        assert token in rules, f"总账/精校纯规则缺契约：{token}"
    # 空日、坏行、超界不可给出正常总量或达标/吃多吃少判断；不得引入网络/存储/系统权限。
    assert "NutrientBand.UNKNOWN" in rules and "NutrientBand.WITHIN" in rules
    for forbidden in ("SharedPreferences", "android.", "java.net.", "Http", "AlarmManager", "Notification", "CloudSync"):
        assert forbidden not in rules, f"P2纯规则越界依赖：{forbidden}"


def test_p2_store_only_edits_existing_rows_with_checked_commit_and_old_autobook_entry_intact():
    store = _s(HEALTH / "HealthStore.kt")
    method = store[store.index("fun saveCalibratedMeal("):store.index("fun createCalibratedMeal(")]
    for token in (
        "HealthIntakeRules.isCalibrated(v) || !HealthIntakeRules.isUsable(v)",
        "calibratedAt == null || calibratedAt <= 0L",
        "if (matches.size != 1) return@synchronized HealthWriteResult.FAILED",
        "val (index, old) = matches.single()",
        "old.ts != v.ts || old.txnId != v.txnId || old.dishKey != v.dishKey || old.name.trim() != v.name.trim()",
        "old.calibratedAt != null && calibratedAt <= old.calibratedAt!!",
        "rows[index] = row",
        "commitRows(ctx, KEY_MEAL_ENTRIES, rows)",
    ):
        assert token in method, f"P2检查式精校缺契约：{token}"
    for forbidden in ("rows.add(", "removeAt(", "saveRows(", ".apply()", "takeLast("):
        assert forbidden not in method, f"精校不得新增/淘汰/乱序/绕过检查式提交：{forbidden}"
    old_add = store[store.index("fun addMeal(ctx: Context, v: MealEntry)"):store.index("P2 精校检查式写入")]
    assert "saveRows(ctx, KEY_MEAL_ENTRIES, rows)" in old_add and "HealthIntakeRules" not in old_add, "旧自动记账/兼容 addMeal 不应被新精校规则改写"
    assert "commitText(ctx, KEY_NUTRITION_TARGETS, payload)" in store, "既有目标线写入保持"


def test_p2_jvm_and_robolectric_tests_cover_matrix_and_guard_is_wired():
    pure = _s(TESTS / "HealthIntakeRulesTest.kt")
    for name in ("calibrationRequiresAllFourNonNegativeFiniteAndNotAllZero", "calibrationProducesCalibratedSameMealIdentityWithRawTextPrecision",
                 "calibrationDraftRoundTripsExistingCalibratedValues", "estimatesAreNeverPresentedAsCalibratedMeasurements",
                 "ledgerSumsEveryMealAndKeepsPerEntryValues", "boundsAreInclusiveAndZeroMeansNoLimitOnThatSide",
                 "disabledTargetsNeverEmitAchievementOrMedicalJudgement", "emptyDayIsUnknownNotZeroConsumption",
                 "malformedOrAllZeroRowsAreExcludedAndFlagPartialSoNoFalseOverUnderVerdict", "legacyReversedBoundsAreNotEvaluatedAsAchievement",
                 "extremesOverflowingFiniteInputsBecomeUnknownRatherThanInfinityTotals"):
        assert name in pure, f"P2纯规则行为测试缺：{name}"
    st = _s(TESTS / "HealthIntakeStoreTest.kt")
    for name in ("checkedCalibrationPersistsSameIdentityAndPositionAndDoesNotOverwriteOtherMeals", "unknownIdOrInvalidCalibrationNeverCreatesOrChangesRows",
                 "cannotRepointIdentityViaCalibratedMeal", "commitFailureRestoresPreCalibrationDataAndLaterWriteDoesNotLeakFailedValue",
                 "editingAtLimitKeepsExistingAndDoesNotEvictOthers"):
        assert name in st, f"P2持久化行为测试缺：{name}"
    assert "private class FailingWriteContext" in st and "real.commit(); return false" in st, "故障注入必须commit先改内存再返回false"
    for name in ("removeCalibratedMealOnlyRemovesThatFactKeepsFinanceSourceAndAllowsCleanRecalibration", "removeCalibratedMealNeverDeletesUnknownEstimateOrUnknownId",
                 "removeCalibratedCommitFailureRestoresFactAndLaterWriteDoesNotLeakDeletion", "storedMissingColumnOrBlankMacroBecomesExcludedUnknownNeverZero",
                 "leadingShortRowWithSameIdCannotRedirectSaveOrDeleteToWrongRawIndex", "duplicateValidRowsSameIdRejectSaveAndDeleteWithoutPartialMutation"):
        assert name in st, f"P2撤销精校存储行为测试缺：{name}"
    store = _s(HEALTH / "HealthStore.kt")
    for token in ("private fun parseMealRow(", "num(f.getOrNull(5).orEmpty()) ?: Double.NaN", "private fun mealRowsWithIndex(", "rows.mapIndexed { index, row -> index to parseMealRow(row) }"):
        assert token in store, f"餐次读取必须保留坏行不补0/同源索引：{token}"
    parser = store[store.index("private fun parseMealRow("):store.index("fun mealEntries(")]
    assert "?: 0.0" not in parser and "f.size < 10" not in parser, "不得静默丢短行/补0或仍崩十列"
    undo = store[store.index("fun removeCalibratedMeal("):store.index("// ---- meal_portions")]
    for token in ("if (!HealthIntakeRules.isUsable(old) || !HealthIntakeRules.isCalibrated(old))", "rows.removeAt(index)", "commitRows(ctx, KEY_MEAL_ENTRIES, rows)"):
        assert token in undo, f"P2撤销精校缺检查式契约：{token}"
    for forbidden in ("rows.clear(", "removeAt(0)", "saveRows(", ".apply()", "AutoBookStore", "AssetStore"):
        assert forbidden not in undo, f"撤销精校不得误删/绕过回滚/改财务：{forbidden}"
    pre = _s(ROOT / "tools/preflight_ci.py")
    assert "tests/test_health_intake_rules_guard.py" in pre, "P2新守卫未挂preflight"
def test_p2_real_orders_are_readonly_filtered_and_creation_is_checked_unique():
    src = _s(HEALTH / "HealthMealSources.kt")
    for token in (
        'it.kind == TxKind.EXPENSE && !it.revoked && it.category == "餐饮外卖"',
        "it.id.isNotBlank() && it.amount.isFinite() && it.amount != 0.0",
        "portions.filter { it.txnId == txn.id && it.portion.name.isNotBlank() }",
        "val knownSingleDish = distinctNames.size == 1",
        'HealthKeys.dishKey(shop, "订单合计") + "#txn:" + txn.id',
        "facts = NutritionFacts(0.0, 0.0, 0.0, 0.0), precision = NutritionPrecision.ESTIMATED, calibratedAt = null",
        "if (HealthIntakeRules.isCalibrated(it)) 1 else 0",
    ):
        assert token in src, f"真实餐饮只读适配缺诚实性契约：{token}"
    for forbidden in ("AutoBookStore.", "AssetStore.", ".commit(", ".apply()", "Http", "Notification", "AlarmManager"):
        assert forbidden not in src, f"财务只读适配越界：{forbidden}"
    store = _s(HEALTH / "HealthStore.kt")
    method = store[store.index("fun createCalibratedMeal("):store.index("fun removeCalibratedMeal(")]
    for token in (
        "if (txnId.isBlank() || txnId != txnId.trim() || v.id != HealthIntakeRules.mealIdForTxn(txnId))",
        "if (rows.any { it.firstOrNull() == v.id || it.getOrNull(2) == txnId })",
        "if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED",
        "rows.add(listOf(v.id",
        "commitRows(ctx, KEY_MEAL_ENTRIES, rows)",
    ):
        assert token in method, f"P2首次精校检查式新增缺契约：{token}"
    for forbidden in ("saveRows(", ".apply()", "removeAt(", "takeLast(", "rows.clear("):
        assert forbidden not in method, f"首次精校不得绕过检查式提交/淘汰：{forbidden}"
    sources_t = _s(TESTS / "HealthMealSourcesTest.kt")
    for name in ("onlyActiveRealDiningExpensesBecomeCalibrationCandidates", "duplicateTxnIdsAndDuplicateInputsAreCollapsedNewestFirst",
                 "singleKnownDishGetsReusableStoreAndDishKeyOtherwisePerOrderUnknownKey", "orphanPortionCannotNameAnotherTxnAndBlankMerchantFallsBackHonestly",
                 "pendingIdentityIsStablePerTxnAndNeverPretendsNutritionExists", "bindingPrefersLinkedCalibratedFactAndNeverBorrowsAnotherOrdersEntry",
                 "reuseOnlyOffersNewestCalibratedSingleKnownDishAndNeverMultiOrderTotal"):
        assert name in sources_t, f"真实餐饮来源行为测试缺：{name}"
    store_t = _s(TESTS / "HealthIntakeStoreTest.kt")
    for name in ("createCalibratedMealAddsOneRealTxnRowAndPreservesOthersButNeverDuplicatesTxn", "createRejectsForgedIdentityInvalidNutritionAndMissingCalibrationTime",
                 "createCommitFailureRollsBackAndCapacityLimitDoesNotEvictOldEntries"):
        assert name in store_t, f"P2首次精校存储测试缺：{name}"


def test_p2_real_ui_behavior_tests_exist_and_only_p2_entry_is_enabled():
    ui = (_s(ROOT / "app/app/src/main/java/com/example/butler/ui/HealthIntakeScreen.kt") + _s(ROOT / "app/app/src/main/java/com/example/butler/presentation/health/HealthIntakeController.kt") + _s(ROOT / "app/app/src/main/java/com/example/butler/presentation/health/HealthIntakeEditorController.kt") + _s(ROOT / "app/app/src/main/java/com/example/butler/presentation/health/HealthBalancePresenter.kt"))
    for token in (
        "AutoBookStore.loadTxns(ctx)", "HealthMealSources.fromOrders(", "HealthMealSources.bind(", "HealthStore.mealEntries(ctx)",
        "HealthIntakeRules.calibrate(base, draft, System.currentTimeMillis())",
        "HealthStore.createCalibratedMeal(ctx, value)", "HealthStore.saveCalibratedMeal(ctx, value)",
        "countableEntries = dayEntries.filter { it.txnId == null || it.txnId in activeIds }",
        "HealthIntakeRules.summarize(selectedDay, countableEntries, targets)",
        "来源已撤销或不在当前账本的营养记录", "财务账是否退款/撤销由财务侧为准",
        "暂无有效营养记录：摄入未知，不按 0 计算，也不判断吃多或吃少。",
        "尚未填写的单不算 0 摄入", "不是医疗诊断", "Text(\"撤销这次\" + deleteWord + \"？\"",
        "HealthStore.removeCalibratedMeal(ctx, entry.id)", "原财务支出保留，不会删除或退款",
        "HealthMealSources.reusableCalibration(target.order, entries)", "已带入上次同款精校值供参考", "也不会计入",
    ):
        assert token in ui, f"P2真实UI缺接线/诚实展示：{token}"
    for forbidden in ("AutoBookStore.commit", "AutoBookStore.revoke", "AssetStore.save", "HealthStore.addMeal(", "Dialog("):
        assert forbidden not in ui, f"P2 UI越界写财务/绕过检查式新增/回退独立Dialog：{forbidden}"
    assert ui.count("HealthBottomSheet(onDismiss = { editor.dismiss() })") == 2 and ui.count("HealthBottomSheet(onDismiss = { controller.closeQuickFood() })") == 1 and "if (confirmDelete && canDelete)" in ui
    assert "BackHandler" in _s(HEALTH.parent / "ui/HealthNutritionScreen.kt")
    ui_t = _s(ROOT / "app/app/src/test/java/com/example/butler/ui/HealthIntakeUiTest.kt")
    for name in ("emptyLedgerSaysUnknownNotZeroAndDayNavigationKeepsMissingDayHonest", "pendingDiningExpenseCalibrateEditInPlaceAndNeverTouchAutobook",
                 "summaryComparesToUserConfiguredTargetsAndShowsGapWithoutDiagnosis", "diskFailureKeepsSheetOpenAndShowsHonestErrorWithoutAddingFact",
                 "undoCalibrationNeedsConfirmationKeepsFinanceAndAllowsCleanReentry", "sameKnownDishOffersPreviousCalibrationAsReferenceButStillSavesSeparateConfirmedMeal",
                 "financiallyRevokedExpenseMakesNutritionOrphanVisibleExcludedAndUndoable"):
        assert name in ui_t, f"P2真实Compose行为测试缺：{name}"
    hub = _s(HEALTH.parent / "ui/ScreensCategory.kt")
    row = next(line for line in hub.splitlines() if '"摄入总账与精校"' in line and line.strip().startswith("HubItem("))
    assert 'badge = "可用", onClick = onOpenIntake' in row and 'enabled = false' not in row
    for label in ('"骑行自动接入 · 手环"',):
        planned = next(line for line in hub.splitlines() if label in line and line.strip().startswith("HubItem("))
        assert 'badge = "规划中", enabled = false' in planned, f"未完成项不得提前点亮：{label}"

