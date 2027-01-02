# -*- coding: utf-8 -*-
"""A375 P1-B 饮食资料库（食物/补剂/每日达标线）真实接线、隐私与失败诚实性守卫。

行为主证在 Kotlin：HealthDraftRulesTest（校验矩阵）、HealthLibraryStoreTest（Robolectric 持久/容量/故障注入）、
HealthNutritionUiTest（真实 Compose 点击）。本守卫锁源码连接点、禁止预置/云端/提醒越界，并确认门禁携带新守卫。
"""
from pathlib import Path
import re
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "app/app/src/main/java/com/example/butler"
UI = MAIN / "ui"
HEALTH = MAIN / "health"
TESTS = ROOT / "app/app/src/test/java/com/example/butler"


def _s(p: Path) -> str:
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def test_hub_activates_only_completed_nutrition_and_intake_entries_with_local_subroutes():
    hub = (_s(UI / "ScreensCategory.kt") + _s(MAIN / "presentation/health/HealthBodyController.kt"))
    assert 'HubItem("补", "食物 · 补剂 · 达标线", "自定三项 · 仅存本机", badge = "可用", highlight = true, onClick = onOpenNutrition)' in hub
    assert '"饮食资料库" -> HealthNutritionScreen(onBack = subBack)' in hub
    assert 'onOpenNutrition = { subRoute = "饮食资料库" }' in hub
    assert 'val subBack = { subRoute = null }' in hub
    # A378 P2 总账/精校已真实接线并行为验收，可以启用；提醒/训练还没落地仍须灰显。
    assert 'HubItem("食", "摄入总账与精校", "每日碳蛋脂 · 同款复用", badge = "可用", onClick = onOpenIntake)' in hub
    assert '"摄入总账" -> HealthIntakeScreen(onBack = subBack)' in hub
    assert 'onOpenIntake = { subRoute = "摄入总账" }' in hub
    assert 'HubItem("打", "补剂打卡与提醒", "送达 +30 分钟", badge = "可用", onClick = onOpenSupplements)' in hub
    for label in ('"骑行自动接入 · 手环"',):
        row = next(line for line in hub.splitlines() if label in line and line.strip().startswith("HubItem("))
        assert 'badge = "规划中", enabled = false' in row, label
    assert '"身体数据" -> HealthBodyScreen(onBack = subBack)' in hub
    assert 'badge = "规划中", enabled = false' in hub


def test_ui_uses_checked_existing_store_and_never_prepopulates_or_calls_network():
    screen = (_s(UI / "HealthNutritionScreen.kt") + _s(MAIN / "presentation/health/HealthNutritionControllers.kt"))
    rules = _s(HEALTH / "HealthDraftRules.kt")
    tokens = _s(UI / "HealthNutritionTokens.kt")
    for call in (
        "HealthStore.foodLibrary(ctx)", "HealthStore.saveFood(ctx, item)", "HealthStore.removeFood(ctx, item.id)",
        "HealthStore.supplementLibrary(ctx)", "HealthStore.saveSupplement(ctx, item)", "HealthStore.removeSupplement(ctx, item.id)",
        "HealthStore.dailyTargets(ctx)", "HealthStore.saveNutritionTargets(ctx, value)"
    ):
        assert call in screen, f"UI 未接既有本机 HealthStore：{call}"
    # 真实首进来自本机空库；不写死示例 FoodItem/SupplementItem/DailyTargets。
    assert re.search(r"(?<![A-Za-z])FoodItem\(", screen) is None and re.search(r"(?<![A-Za-z])SupplementItem\(", screen) is None and "DailyTargets(" not in screen
    assert "mutableStateOf(HealthStore.foodLibrary(ctx))" in screen
    assert "mutableStateOf(HealthStore.supplementLibrary(ctx))" in screen
    assert "HealthDraftRules.targetsDraft(HealthStore.dailyTargets(ctx))" in screen
    # 三页签 + 两个编辑弹层 + 删除二次确认 + 写盘失败不关闭表单 + 键盘可滚动。
    for token in ('"食物库 $foodCount"', '"补剂库 $supplementCount"', '"达标线"', "每日达标线",
                  "删除这个食物？", "删除这个补剂？", "确认删除", "删除后无法恢复",
                  "HealthWriteResult.OK", "healthWriteMessage(result", "verticalScroll(rememberScrollState())",
                  # A375真机三轮实证：独立Dialog窗口的PAN/两种RESIZE均被Sogou盖住；改用同Activity覆盖层。
                  "BackHandler(enabled = true, onBack = onDismiss)", "Modifier.fillMaxSize().background(Color(0xAA040709)).imePadding()",
                  # 最终真机实证：同一Activity窗口打开弹层时切ADJUST_RESIZE、关闭还原原始mode；不得只靠PAN/独立窗。
                  "WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE", "window?.setSoftInputMode(", "onDispose { if (window != null && oldMode != null) window.setSoftInputMode(oldMode) }"):
        assert token in screen, f"UI 缺已批准结构/诚实反馈：{token}"
    assert "Dialog(" not in screen, "编辑表单禁止回退到不接收可用IME避让的独立Dialog窗口"
    assert "object HealthDraftRules" in rules
    assert "val item = validation.value" in screen and "if (item != null)" in screen
    for forbidden in ("CloudSync", "CloudData", "OkHttp", "HttpURLConnection", "URL(", "Socket(",
                      "NotificationListener", "AlarmManager", "WorkManager", "HealthHooks", "onMealDetected", "performGlobalAction"):
        assert forbidden not in screen and forbidden not in rules, f"P1-B 设置页越界依赖：{forbidden}"
    assert "Notification" not in rules
    # 健康主动作已有暗/浅色令牌，不使用紫色。
    assert "HealthNutritionPalette" in tokens and "accent = Color(0xFF2FB89A)" in tokens and "accent = Color(0xFF0B7F6D)" in tokens
    assert "Purple" not in tokens


def test_checked_writes_are_atomic_detectable_and_never_evict_oldest_silently():
    store = _s(HEALTH / "HealthStore.kt")
    for token in (
        "enum class HealthWriteResult { OK, LIMIT_REACHED, FAILED }",
        "fun saveFood(ctx: Context, v: FoodItem): HealthWriteResult",
        "fun removeFood(ctx: Context, id: String): HealthWriteResult",
        "fun saveSupplement(ctx: Context, v: SupplementItem): HealthWriteResult",
        "fun removeSupplement(ctx: Context, id: String): HealthWriteResult",
        "fun saveNutritionTargets(ctx: Context, v: DailyTargets): HealthWriteResult",
        "if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED",
        "private fun commitRows(ctx: Context, key: String, rows: List<List<String>>): HealthWriteResult =",
        "commitText(ctx, key, encodeRows(rows))",
        "private fun commitText(ctx: Context, key: String, payload: String): HealthWriteResult",
        "val old = p.getString(key, null)",
        "if (p.edit().putString(key, payload).commit()) return HealthWriteResult.OK",
        "if (old == null) rollback.remove(key) else rollback.putString(key, old)",
        "rollback.apply()",
        "return HealthWriteResult.FAILED",
        "commitText(ctx, KEY_NUTRITION_TARGETS, payload)",
        "val index = rows.indexOfFirst { it.firstOrNull() == v.id }",
        "private fun encodeRows(rows: List<List<String>>): String =",
        "fun upsertFood(ctx: Context, v: FoodItem) { saveFood(ctx, v) }",
        "fun deleteFood(ctx: Context, id: String) { removeFood(ctx, id) }",
        "fun upsertSupplement(ctx: Context, v: SupplementItem) { saveSupplement(ctx, v) }",
        "fun deleteSupplement(ctx: Context, id: String) { removeSupplement(ctx, id) }",
        "fun saveDailyTargets(ctx: Context, v: DailyTargets) { saveNutritionTargets(ctx, v) }",
    ):
        assert token in store, f"HealthStore 缺检查式写入契约：{token}"
    # 真实 AOSP commit 失败不会回滚 mMap：检查式三条写入（含目标线直写）必须自己恢复旧串并回写。
    commit = store[store.index("private fun commitText("):store.index("private fun loadRows(")]
    assert "if (old == null) rollback.remove(key) else rollback.putString(key, old)" in commit
    assert "rollback.apply()" in commit and "return HealthWriteResult.FAILED" in commit
    # 编辑食品/补剂原位替换（最多两处），不再删掉旧项追加末尾导致列表跳序；新增仍受容量约束。
    checked = store[store.index("fun saveFood"):store.index("// ---- meal_entries ----")]
    assert checked.count("if (index >= 0) rows[index] = row") == 2
    assert ".filter { it.firstOrNull() != v.id }.toMutableList()" not in checked
    assert checked.count("commitRows(ctx, KEY_FOOD_LIBRARY,") == 2  # 新增/编辑与删除共用
    assert checked.count("commitRows(ctx, KEY_SUPPLEMENT_LIBRARY,") == 2
    # takeLast 只许旧 saveRows 通用路径使用；检查式 encodeRows 本身绝不能淘汰最旧项。
    enc = store[store.index("private fun encodeRows("):store.index("private fun commitText(")]
    assert "takeLast" not in enc
    join = store[store.index("private fun joinRows("):store.index("private fun encodeRows(")]
    assert "takeLast(MAX_ITEMS)" in join
    raw_save = store[store.index("private fun saveRows("):store.index("fun dayKey(")]
    assert "joinRows(rows)" in raw_save
    for token in ('PREF = "butler_health_v1"', "fun recordDetectedMeal(", "fun linkPendingMealPortions(", "fun mealPortions("):
        assert token in store
    assert "import com.example.butler.CloudSync" not in store and "import com.example.butler.data.CloudData" not in store


def test_rules_and_regression_tests_exist_and_are_wired_to_preflight():
    rules_t = _s(TESTS / "health/HealthDraftRulesTest.kt")
    store_t = _s(TESTS / "health/HealthLibraryStoreTest.kt")
    ui_t = _s(TESTS / "ui/HealthNutritionUiTest.kt")
    for name in ("foodRejectsEveryBlankOrNonNumericFieldWithoutInventingZero", "foodRejectsNegativeNonFiniteAndAllZero",
                 "supplementValidWithAndWithoutDailyTarget", "supplementEditingKeepsIdAndRejectsInvalidDoseUnitOrTarget",
                 "targetsBlankOrZeroMeanUnsetAndDefaultShapeIsDisabled", "targetsEnableOnlyWhenAtLeastOnePositiveBoundAndOneSidedRangeAllowed",
                 "targetsRejectReversedPairsOnTheirOwnRowEvenWhenDisabled", "targetsRejectInvalidAndNonFiniteValuesPerInputWithoutSaving"):
        assert name in rules_t, f"规则测试缺 {name}"
    for name in ("checkedFoodCrudReturnsOkAndPersistsWithoutTouchingAutobookPreferences", "checkedSupplementCrudPreservesOptionalTargetAsZeroAndUniqueIds",
                 "checkedTargetsRoundTripAllEightBoundsAndEnabledFlag", "atCapacityNewFoodIsRejectedWithoutEvictingOldestButEditingExistingStillWorks",
                 "atCapacityNewSupplementIsRejectedWithoutEvictingOldest", "commitFailureReturnsFailedAndLeavesAllPreviouslyStoredDataIntact", "editingExistingItemsKeepsTheirListPosition"):
        assert name in store_t, f"存储行为测试缺 {name}"
    for name in ("emptyLibraryShowsNoSeedAndThreeTabsSwitch", "foodAddValidateEditDeleteCancelAndConfirmThroughRealUi",
                 "supplementOptionalTargetValidationEditAndDeleteThroughRealUi", "targetsUiRejectsReversedBoundsThenPersistsManualEnabledValues",
                 "failedDiskWriteKeepsSheetOpenAndShowsHonestErrorWithoutChangingStore", "shortViewportKeepsSheetScrollableToSaveButton", "editorOverlayUsesActivityWindowAndBackHandlerInsteadOfImeIgnoringDialog"):
        assert name in ui_t, f"真实Compose行为测试缺 {name}"
    pre = _s(ROOT / "tools/preflight_ci.py")
    assert "tests/test_health_nutrition_library_guard.py" in pre, "新健康守卫未挂 preflight"
