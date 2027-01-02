import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
# -*- coding: utf-8 -*-
"""A378 剩余健康愿景待办的代码层守卫（本轮新增，不替代既有守卫）。

覆盖：代谢/净平衡口径、久坐取消不留半成品、体脂趋势缺端为未知、FIT逐点速度边界、
整单白名单分解的残余拒绝、手环不得自动推断恢复/消耗结论，以及本轮UI接线入口。
行为主证：HealthMetabolismRulesTest / BodyFatTrendRulesTest / FitCyclingImporterTest 等纯JVM测试。
本守卫只做源码层契约检查，不代表已上线或已真机验收。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEALTH = ROOT / "app/app/src/main/java/com/example/butler/health"
UI = ROOT / "app/app/src/main/java/com/example/butler/ui"
TESTS = ROOT / "app/app/src/test/java/com/example/butler/health"
DOCS = ROOT / "docs"


def _s(p):
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def _code_only(src: str) -> str:
    """去掉整行注释与块注释，只留可执行代码，避免把「说明不引入某依赖」误判为越界。"""
    out = []
    in_block = False
    for line in src.splitlines():
        s = line.strip()
        if in_block:
            if "*/" in s:
                in_block = False
            continue
        if s.startswith("/*"):
            if "*/" not in s:
                in_block = True
            continue
        if s.startswith("//"):
            continue
        out.append(line)
    return "\n".join(out)


def test_metabolism_rules_keep_unknown_when_inputs_missing_and_never_prescribe():
    src = _s(HEALTH / "HealthMetabolismRules.kt")
    for token in (
        "enum class BiologicalSex { MALE, FEMALE, UNKNOWN }",
        "enum class ActivityLevel(val factor: Double, val label: String)",
        "SEDENTARY(1.2,", "LIGHT(1.375,", "MODERATE(1.55,", "ACTIVE(1.725,",
        "const val FORMULA_MIFFLIN", "const val FORMULA_KATCH",
        "data class BmrInput(", "enum class BmrStatus { KNOWN, INSUFFICIENT_DATA, INVALID_INPUT }",
        "data class BalanceInput(", "enum class BalanceStatus { KNOWN, INSUFFICIENT_DATA, INVALID_INPUT }",
        "fun basalMetabolicRate(input: BmrInput): BmrResult",
        "fun tdeeKcal(bmrKcal: Double?, level: ActivityLevel): Double?",
        "RoundingMode.HALF_UP",
        "缺数据保持未知", "不按 0 计算",
    ):
        assert token in src, f"代谢/净平衡规则缺未知口径或公式来源：{token}"
    for forbidden in ("Context", "SharedPreferences", "Http", "AlarmManager", "NotificationManager", "HealthHooks"):
        assert forbidden not in src, f"代谢纯规则越界：{forbidden}"
    t = _s(TESTS / "HealthMetabolismRulesTest.kt")
    for name in (
        "usableBodyFatUsesKatchMcArdleAndIgnoresSex",
        "missingSexAndBodyFatKeepsUnknownNotZero",
        "missingWeightHeightOrAgeKeepsUnknownWithoutValue",
        "illegalInputYieldsInvalidInputWithoutValue",
        "tdeeScalesByActivityFactorAndUnknownBmrStaysNull",
        "dailyBalanceNeedsBothIntakeAndBmrAndComputesIntakeMinusTdee",
        "recordedActivityKcalIsNotAddedIntoNetBalance",
    ):
        assert name in t, f"缺代谢行为验证：{name}"


def test_sedentary_module_is_fully_removed_and_documented_as_cancelled():
    # 用户2027-01-01决定「取消久坐，这个模块不要了」：不得留半成品入口/存储键/后台任务。
    for name in ("SedentaryRules.kt", "SedentaryContextBuilder.kt", "SedentaryReminderDelivery.kt", "SedentaryReminderWorker.kt", "SedentaryRulesTest.kt"):
        assert not (HEALTH / name).exists(), f"久坐模块应整体移除，仍存在：{name}"
    assert not (UI / "HealthSedentarySettingsScreen.kt").exists(), "久坐设置界面应整体移除"
    store = _s(HEALTH / "HealthStore.kt")
    for forbidden in ("Sedentary", "sedentary", "KEY_SEDENTARY"):
        assert forbidden not in store, f"健康存储不应残留久坐键与方法：{forbidden}"
    models = _s(HEALTH / "HealthModels.kt")
    assert "SedentaryConfig" not in models, "健康模型不应残留久坐配置"
    doc = _s(DOCS / "A378-健康愿景未完成与偏差待办.md")
    assert "久坐提醒部分已按用户指示取消" in doc, "待办文档必须如实记录久坐取消决定"


def test_body_fat_trend_keeps_missing_ends_unknown_and_never_prescribes():
    src = _s(HEALTH / "BodyFatTrendRules.kt")
    for token in ("data class BodyFatSample(", "fun validDate(date: String): Boolean", "fun validate(sample: BodyFatSample)", "fun normalize(sample: BodyFatSample)", "fun trend(samples: List<BodyFatSample>): Trend", "MIN_PCT = 3.0", "MAX_PCT = 60.0", "MIN_WEIGHT_KG = 20.0", "MAX_WEIGHT_KG = 300.0"):
        assert token in src, f"体脂趋势规则缺边界/未知口径：{token}"
    for forbidden in ("Context", "SharedPreferences", "Http", "AlarmManager", "Notification", "HealthHooks", "?: 0", "70.0"):
        assert forbidden not in src, f"体脂趋势纯规则越界/补0/内置默认体重：{forbidden}"
    t = _s(TESTS / "BodyFatTrendRulesTest.kt")
    for name in ("missingEitherEndKeepsChangeUnknownInsteadOfZero", "trendSortsByDateAndKeepsLastSampleOfSameDate", "invalidDatesAreRejected", "outOfRangeValuesAreRejectedAndEmptySampleNeedsAtLeastOne"):
        assert name in t, f"缺体脂趋势行为验证：{name}"


def test_fit_ride_sample_keeps_speed_column_and_validates_bounds():
    store = _s(HEALTH / "HealthStore.kt")
    assert "p.size != 5 && p.size != 6" in store, "旧5列逐点记录必须仍可读，新记录为6列"
    assert "speedKmh" in store, "逐点记录应含速度字段（第6列）"
    imp = _s(HEALTH / "FitCyclingImporter.kt")
    assert "speedKmh" in imp, "FIT 解析应读取速度字段"
    t = _s(TESTS / "FitCyclingImporterTest.kt")
    assert any("peed" in line for line in t.splitlines()), "缺速度字段相关行为验证"


def test_whole_meal_decomposition_rejects_residual_and_never_guesses_brand():
    src = _s(HEALTH / "WholeMealDecomposer.kt")
    for token in ("object WholeMealDecomposer", "残余", "拒绝", "不是商家实测", "置信度低"):
        assert token in src, f"整单分解缺残余拒绝/诚实披露：{token}"
    for forbidden in ("Context", "SharedPreferences", "Http", "AlarmManager", "NotificationManager", "HealthHooks"):
        assert forbidden not in src, f"整单分解纯规则越界：{forbidden}"
    t = _s(TESTS / "WholeMealDecompositionLookupTest.kt")
    assert t, "缺整单分解行为验证文件"


def test_supplement_delivered_confirm_reads_local_evidence_only():
    rules = _s(HEALTH / "SupplementDeliveryRules.kt")
    for token in ("object SupplementDeliveryRules", "DeliveryEvidencePhase", "DELIVERED", "COMPLETED", "CANCELED", "SKIP_NO_EVIDENCE", "SKIP_NOT_RECEIVED", "SKIP_ALREADY_HANDLED"):
        assert token in rules, f"补剂实际到手规则缺终态判定/幂等/缺证据不判断：{token}"
    for forbidden in ("Context", "SharedPreferences", "Http", "AlarmManager", "NotificationManager", "HealthHooks"):
        assert forbidden not in _code_only(rules), f"补剂到手纯规则越界：{forbidden}"
    confirm = _s(HEALTH / "SupplementDeliveryConfirm.kt")
    assert "AutoBookStore.loadEta(ctx)" in confirm, "实际到手证据只能来自本机已落盘的订单记录"
    for forbidden in ("AutoBookStore.commit", "AutoBookStore.save", "AutoBookStore.revoke", "Http"):
        assert forbidden not in confirm, f"补剂到手确认不得写上游订单/财务：{forbidden}"
    t = _s(TESTS / "SupplementDeliveryRulesTest.kt")
    assert t, "缺补剂实际到手行为验证文件"


def test_band_data_never_drives_recovery_or_energy_conclusions():
    # P5 契约：恢复/消耗结论只能来自真实记录与用户自述，手环数据不得自动推断。
    ui = (_s(UI / "WorkoutPlanScreen.kt") + _s(UI.parent / "presentation/health/WorkoutPlanControllers.kt"))
    for token in ("不自动读取训练/手环", "缺失不会补0，也不会单独据此发恢复提醒"):
        assert token in ui, f"训练页恢复自述缺「不由手环推断」诚实边界：{token}"
    rules = _s(HEALTH / "RecoveryCheckInRules.kt")
    for forbidden in ("MiHealth", "band", "Band", "HealthHooks", "Http", "AlarmManager"):
        assert forbidden not in rules, f"恢复纯规则不得引用手环数据：{forbidden}"


def test_new_capabilities_are_reachable_in_real_ui():
    intake = (_s(UI / "HealthIntakeScreen.kt") + _s(UI.parent / "presentation/health/HealthIntakeController.kt") + _s(UI.parent / "presentation/health/HealthIntakeEditorController.kt") + _s(UI.parent / "presentation/health/HealthBalancePresenter.kt"))
    for token in ("intake_balance_card", "intake_balance_bmr", "intake_balance_tdee", "intake_balance_net", "intake_balance_formula", "intake_balance_disclaimer"):
        assert token in intake, f"摄入总账缺每日净平衡卡入口：{token}"
    assert "WholeMealDecomposer.match(existing.order.dishNames) != null" in intake, "整单自动估算应含白名单分解回退入口"
    workout = (_s(UI / "WorkoutPlanScreen.kt") + _s(UI.parent / "presentation/health/WorkoutPlanControllers.kt"))
    for token in ("workout_file_samples_summary_", "workout_file_samples_page_info_", "workout_file_samples_page_prev_", "workout_file_samples_page_next_", "workout_file_samples_row_"):
        assert token in workout, f"训练页缺逐点曲线分页/速度摘要入口：{token}"
    for token in ("workout_band_reference_card", "仅作参考"):
        assert token in workout, f"训练页缺手环只作参考展示：{token}"


def test_quick_food_sheet_never_nests_a_second_vertical_scroll_inside_shared_bottom_sheet():
    """真机 v277–v280 崩溃根治守卫：点「＋ 记录一份自有食物」闪退。

    根因：共享 HealthBottomSheet 的外层 Column 已自带 verticalScroll；弹层内容里的自有食物列表
    又套了一层 Modifier.verticalScroll，内层在被测量时拿到无限最大高度约束，Compose 直接抛
    IllegalStateException（只有食物库非空时才组合那层列表，所以空库时不崩）。
    这里锁两件事：共享弹层本体保持唯一滚动容器；自有食物弹层内容区不得再出现任何垂直滚动容器。
    """
    shared = (_s(UI / "HealthNutritionScreen.kt") + _s(UI.parent / "presentation/health/HealthNutritionControllers.kt"))
    seg = shared[shared.index("internal fun HealthBottomSheet("):]
    seg = seg[:seg.index("private tailrec fun Context.findActivity")]
    assert ".verticalScroll(rememberScrollState())" in _code_only(seg), "共享弹层自身应是唯一垂直滚动容器"
    intake = (_s(UI / "HealthIntakeScreen.kt") + _s(UI.parent / "presentation/health/HealthIntakeController.kt") + _s(UI.parent / "presentation/health/HealthIntakeEditorController.kt") + _s(UI.parent / "presentation/health/HealthBalancePresenter.kt"))
    start = intake.index("if (quickOpen) {")
    end = intake.index("return", start)
    body = _code_only(intake[start:end])
    for forbidden in ("verticalScroll", "LazyColumn", "LazyRow", "horizontalScroll"):
        assert forbidden not in body, f"自有食物弹层内容不得再嵌套滚动容器（会拿到无限高度约束而崩）：{forbidden}"
    assert "Column(verticalArrangement = Arrangement.spacedBy(7.dp))" in body, "自有食物列表应随共享弹层滚动"
    t = _s(ROOT / "app/app/src/test/java/com/example/butler/ui/HealthIntakeUiTest.kt")
    assert "quickLogFoodSheetWithNonEmptyLibraryOpensWithoutNestedScrollCrashAndLogsOneServing" in t, "缺非空食物库打开弹层的真Compose回归测试"
