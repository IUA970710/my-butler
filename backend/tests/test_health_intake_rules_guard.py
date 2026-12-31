# -*- coding: utf-8 -*-
"""A378 P2 摄入精校/每日总账底层守卫。行为主证在 Kotlin 原生/JVM 与 Robolectric；
本守卫锁不可退回的诚实性契约、旧自动记账仍走原入口、新守卫挂 preflight。
注意：本守卫存在不代表P2已上线；UI接线/整包另需真相与真机证据。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEALTH = ROOT / "app/app/src/main/java/com/example/butler/health"
TESTS = ROOT / "app/app/src/test/java/com/example/butler/health"


def _s(p: Path) -> str:
    return p.read_text(encoding="utf-8")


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
    method = store[store.index("fun saveCalibratedMeal("):store.index("// ---- meal_portions")]
    for token in (
        "HealthIntakeRules.isCalibrated(v) || !HealthIntakeRules.isUsable(v)",
        "calibratedAt == null || calibratedAt <= 0L",
        "if (index < 0) return@synchronized HealthWriteResult.FAILED",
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
    pre = _s(ROOT / "tools/preflight_ci.py")
    assert "tests/test_health_intake_rules_guard.py" in pre, "P2新守卫未挂preflight"
    # 还没到上线关口：总账入口保持规划中，不假称已上线。
    hub = _s(ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt")
    row = next(line for line in hub.splitlines() if '"摄入总账与精校"' in line and line.strip().startswith("HubItem("))
    assert 'badge = "规划中", enabled = false' in row
