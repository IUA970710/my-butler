# -*- coding: utf-8 -*-
"""A378 P4训练计划规则与检查式存储底层守卫；行为主证WorkoutPlanRulesTest/StoreTest。尚无训练UI/消耗公式/设备接入，不代表已上线。"""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HEALTH = ROOT / "app/app/src/main/java/com/example/butler/health"
TESTS = ROOT / "app/app/src/test/java/com/example/butler/health"
def _s(p): return p.read_text(encoding="utf-8")

def test_plan_rules_are_pure_user_selected_and_do_not_invent_calories_or_prescriptions():
    r = _s(HEALTH / "WorkoutPlanRules.kt")
    for token in ("raw.split(',')", 'Regex("[1-7]")', "days.toSet().size != days.size", "LocalDate.parse(date", "atStartOfDay(java.time.ZoneId.systemDefault())", "if (v.type == WorkoutType.WEIGHTED)", "if (v.type !in listOf(WorkoutType.BODYWEIGHT, WorkoutType.WEIGHTED))", "if (v.type == WorkoutType.WEIGHTED) v.weightKg else null", 'source = "PLAN"', "kcal = null", "const val WEIGHT_KG_MIN = 0.01", "fun storedLocalDate(log: WorkoutLog): String", 'if (log.source == "PLAN" || log.source == "PLAN_ESTIMATED")', 'if (log.source == "MANUAL" && log.id.startsWith("manual-"))'):
        assert token in r, f"训练计划纯规则缺边界：{token}"
    for forbidden in ("Http", "SharedPreferences", "AlarmManager", "Notification", "HealthHooks", "BMR", "kcal = draft", "开处方"):
        assert forbidden not in r, f"纯规则越界或编造：{forbidden}"
    store = _s(HEALTH / "HealthStore.kt")
    save = store[store.index("fun saveWorkoutPlanChecked("):store.index("fun deleteWorkoutPlanChecked(")]
    delete = store[store.index("fun deleteWorkoutPlanChecked("):store.index("fun completeWorkoutPlanChecked(")]
    complete = store[store.index("fun completeWorkoutPlanChecked("):store.index("fun undoWorkoutPlanChecked(")]
    undo = store[store.index("fun undoWorkoutPlanChecked("):store.index("// ---- device_vitals ----")]
    for name, seg in (("save", save), ("delete", delete), ("complete", complete), ("undo", undo)):
        for token in ("commitRows(ctx, KEY_WORKOUT_",):
            assert token in seg, f"{name}绕过检查式提交：{token}"
        for forbidden in ("saveRows(", "rows.clear("):
            assert forbidden not in seg, f"{name}不得绕过提交/清空：{forbidden}"
    for token in ("WorkoutPlanRules.normalize(v)", "if (matches.size > 1)", "if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED", "commitRows(ctx, KEY_WORKOUT_PLANS, rows)"):
        assert token in save, f"计划保存缺：{token}"
    assert "rows.removeAt(matches.single().index)" in delete and "commitRows(ctx, KEY_WORKOUT_PLANS, rows)" in delete
    for token in ("if (now <= 0L || date > dayKey(now))", "val plans = workoutPlans(ctx).filter { it.id == planId }", "if (plans.size != 1)", "WorkoutPlanRules.snapshot(plans.single(), date)", "rows.any { it.firstOrNull() == log.id }", "return@synchronized HealthWriteResult.OK", "rows.add(workoutLogRow(log))", "commitRows(ctx, KEY_WORKOUT_LOGS, rows)"):
        assert token in complete, f"按日打钩缺：{token}"
    for token in ("WorkoutPlanRules.logId(planId, date)", "if (matches.size != 1)", 'old.getOrNull(9) !in listOf("PLAN", "PLAN_ESTIMATED")', "old.getOrNull(2) == WorkoutType.CYCLING.name", "rows.removeAt(index)", "commitRows(ctx, KEY_WORKOUT_LOGS, rows)"):
        assert token in undo, f"撤销打钩缺：{token}"
    assert "fun upsertWorkoutPlan(ctx: Context, v: WorkoutPlan)" in store and "fun addWorkoutLog(ctx: Context, v: WorkoutLog)" in store, "旧兼容写入接口不能被删除"

def test_plan_behavior_tests_exist_and_training_entry_stays_planned_until_ui_ready():
    for fname, names in (("WorkoutPlanRulesTest.kt", ("weekdaysAreCanonicalAndUserChosenOnly", "validationDoesNotTruncateOrInventIncompatibleLoads", "completionSnapshotIsStableAndDoesNotPretendCaloriesEstimated")), ("WorkoutPlanStoreTest.kt", ("checkedPlanCreateEditKeepsIdentityAndDoesNotAcceptInvalidOrDuplicateRows", "completionIsIdempotentScheduledOnlySnapshotsPlanAndUndoLeavesOthers", "deletingPlanDoesNotEraseCompletedHistoryAndRepeatDeleteFails"))):
        src = _s(TESTS / fname)
        for name in names:
            assert name in src, f"缺少P4行为测试：{name}"
    hub = _s(ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt")
    row = next(l for l in hub.splitlines() if '"骑行自动接入 · 手环"' in l and l.strip().startswith("HubItem("))
    assert 'badge = "规划中", enabled = false' in row, "训练真实UI/估算/设备未完成前不得点亮"

def test_plan_ui_is_real_compose_checked_and_not_prematurely_claimed_as_estimated():
    ui = (_s(ROOT / "app/app/src/main/java/com/example/butler/ui/WorkoutPlanScreen.kt") + _s(ROOT / "app/app/src/main/java/com/example/butler/presentation/health/WorkoutPlanControllers.kt"))
    for token in (
        "HealthStore.workoutPlans(ctx)", "HealthStore.workoutLogs(ctx)", "WorkoutPlanRules.normalize(it) != null",
        "HealthStore.completeWorkoutPlanChecked(ctx, clean.id, selectedDay, System.currentTimeMillis())",
        "HealthStore.undoWorkoutPlanChecked(ctx, clean.id, selectedDay)", "HealthStore.saveWorkoutPlanChecked(ctx, plan)",
        "HealthStore.deleteWorkoutPlanChecked(ctx, plan.id)", "WorkoutPlanRules.validate(draft)", "if (confirmDelete && existing != null)",
        "不会删除过去已发生的打卡历史", "不根据它们开处方", "不在计划日的日期不能打卡",
        "没有时长时就不显示热量", "消耗未估算", "粗略估算，不是实测", "if (scheduled(clean) && selectedDay <= today)", "WorkoutPlanRules.storedLocalDate(it) == selectedDay", "未来日期 · 不可打卡", "workout_edit_", "workout_toggle_",
    ):
        assert token in ui, f"P4真实UI缺检查式接线/诚实说明：{token}"
    for forbidden in ("HealthHooks.", "WorkoutCalorieEstimator", "AlarmManager", "Http", "AutoBookStore", "AssetStore", "HealthStore.upsertWorkoutPlan(", "HealthStore.addWorkoutLog(", "saveRows(", "Dialog("):
        assert forbidden not in ui, f"P4训练UI越界/绕过检查式写入：{forbidden}"
    ui_t = _s(ROOT / "app/app/src/test/java/com/example/butler/ui/WorkoutPlanUiTest.kt")
    for name in ("userCreatesAdjustsWeightedPlanChecksAndUndoesTodayThenDeletesPreservingHistory", "invalidWeightedZeroAndOutOfRangeInputsNeverOverwriteExistingPlan", "optionalEnergyEstimateNeedsActualDurationShowsMetSourceAndSavesOnlyWhenConfirmed", "manualCyclingFallbackIsExplicitlyUserReportedAllowsUnknownValuesAndUndoLeavesPlans", "manualCyclingWithUnknownDistanceAndCaloriesSavesNullNotInventedZero"):
        assert name in ui_t, f"缺少P4真实Compose行为测试：{name}"
    for token in ("listOf(\"PLAN\", \"PLAN_ESTIMATED\")", "WorkoutCalorieRules.estimate(WorkoutDraft(plan.type, plan.sets, plan.reps, plan.weightKg, duration), weight)", "估算消耗", "粗略估算，不是实测", "填写实际时长，估算消耗", "体重默认取身体数据", "不会默认体重、用组数猜时长", "WorkoutCalorieRules.FORMULA", "HealthStore.estimateCompletedWorkoutChecked(ctx, plan.id, selectedDay, weight, duration)", "HealthStore.createManualCyclingLogChecked(ctx, ride)", "HealthStore.removeManualCyclingLogChecked(ctx, ride.id)", "手动上报 · 骑行", "非设备自动读取", "热量未填（不当作0）", "撤销这条手动骑行？", "ManualWorkoutRules.validateCycling(draft)", "workout_manual_summary_"):
        assert token in ui, f"P4真实UI可选MET估算缺透明/受控保存：{token}"
    hub = _s(ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt")
    assert 'HubItem("练", "训练计划与消耗", "徒手/负重 · 按日打钩 · 可选MET估算 · 手动骑行", badge = "可用", onClick = onOpenWorkout)' in hub
    assert '"训练计划" -> WorkoutPlanScreen(onBack = subBack)' in hub and 'onOpenWorkout = { subRoute = "训练计划" }' in hub
    assert 'HubItem("骑", "骑行自动接入 · 手环", "iGPSPORT仍为只读探底 · 手环到货实测，未入账", badge = "规划中", enabled = false)' in hub, "仅探底未接/未验的设备项不得点亮"

def test_manual_cycling_fallback_is_user_reported_not_device_or_formula_and_is_checked_unique():
    r=_s(HEALTH/"ManualWorkoutRules.kt")
    for token in ('v.source != "MANUAL"','v.type != WorkoutType.CYCLING','"只记录已发生的骑行，请填写有效且不晚于当前时间的发生日期与时间"','validRange(v.durationMin, 0.1, 1440.0)','validRange(v.distanceKm, 0.001, 1000.0)','validRange(v.kcal, 1.0, 100000.0)','source = "MANUAL"'):
        assert token in r, f"手动骑行降级缺来源/边界/实际时间：{token}"
    code="\n".join(l for l in r.splitlines() if not l.lstrip().startswith(("//","/*","*","*/")))
    for forbidden in ("IGPSPORT","HealthStore","Context","Http","SharedPreferences","WorkoutCalorieRules","70.0"):
        assert forbidden not in code, f"手动规则不得伪装设备读取或猜值：{forbidden}"
    store=_s(HEALTH/"HealthStore.kt")
    seg=store[store.index("fun createManualCyclingLogChecked("):store.index("// ---- device_vitals ----")]
    for token in ("ManualWorkoutRules.normalizeCycling(v, System.currentTimeMillis())","rows.any { it.firstOrNull() == clean.id }","if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED","commitRows(ctx, KEY_WORKOUT_LOGS, rows)",'id.startsWith("manual-")','raw.getOrNull(9) != "MANUAL"','raw.getOrNull(2) != WorkoutType.CYCLING.name',"commitRows(ctx, KEY_WORKOUT_LOGS, rows)"):
        assert token in seg, f"手动骑行检查式新增/撤销缺：{token}"
    for forbidden in ("saveRows(","rows.clear("):
        assert forbidden not in seg
    t=_s(TESTS/"ManualCyclingLogTest.kt")
    for name in ("manualRideRulesAcceptUnknownKcalAndRejectFakeSourcesOrImpossibleBounds","checkedManualRideNeverOverwritesOtherLogsAndOnlyRemovesItself"):
        assert name in t
    energy=_s(HEALTH/"DailyEnergyRules.kt")
    assert '"MANUAL", "USER_REPORTED" -> WorkoutEnergySourceKind.USER_REPORTED' in energy


def test_workout_met_estimate_is_pure_sourced_conservative_and_never_auto_written():
    r = _s(HEALTH / "WorkoutCalorieRules.kt")
    for token in (
        "WorkoutPlanRules.WEIGHT_KG_MIN", "WorkoutPlanRules.WEIGHT_KG_MAX", "MET_CALISTHENICS_MODERATE = 3.8", "MET_RESISTANCE_TRAINING = 3.5", "SOURCE_CALISTHENICS = \"COMPENDIUM_2024:02022\"", "SOURCE_RESISTANCE = \"COMPENDIUM_2024:02054\"",
        "BigDecimal.valueOf(met).multiply(BigDecimal(\"3.5\"))", ".setScale(1, RoundingMode.HALF_UP)", "WorkoutEnergyBasis.REPORTED", "WorkoutEnergyBasis.ESTIMATED", "不默认体重", "不用组数猜时长", "不会把负重当0或按徒手计算", "外功估算", "行程0.5m、肌肉效率25%", "ASSUMED_ROM_M = 0.5", "ASSUMED_EFFICIENCY = 0.25", "volumeLoad.multiply", "不是实测消耗或医疗/运动处方",
    ):
        assert token in r, f"MET估算缺依据/边界/诚实披露：{token}"
    for forbidden in ("Http", "Context", "SharedPreferences", "AlarmManager", "HealthHooks", "WorkoutCalorieRules" + ".estimate" + "(draft, bodyWeightKg) = "):
        assert forbidden not in r, f"估算纯规则越界：{forbidden}"
    assert "70.0" not in r, "不得内置默认体重"
    t = _s(TESTS / "WorkoutCalorieRulesTest.kt")
    for name in ("reportedValueIsPassedThroughAndNeverMislabeledAsFormulaEstimate", "bodyweightAndWeightedUseDocumentedMetWeightAndActualDurationOnly", "missingOrInvalidWeightSetsRepsLoadDurationReportedNeverDefaultOrInvent", "cyclingWithoutReportedOrPlanNeverPretendsMetEstimate"):
        assert name in t, f"缺MET规则行为测试：{name}"
    store = _s(HEALTH / "HealthStore.kt")
    seg = store[store.index("fun estimateCompletedWorkoutChecked("):store.index("fun undoWorkoutPlanChecked(")]
    for token in ("rows.withIndex().filter { it.value.firstOrNull() == id }", "if (matches.size != 1)", 'raw.getOrNull(9) != "PLAN" && raw.getOrNull(9) != "PLAN_ESTIMATED"', "WorkoutDraft(old.type, old.sets, old.reps, old.weightKg, durationMin)", "WorkoutCalorieRules.estimate(draft, bodyWeightKg)", "if (r.basis != WorkoutEnergyBasis.ESTIMATED || kcal == null)", 'rows[index] = workoutLogRow(old.copy(durationMin = durationMin, kcal = kcal, source = "PLAN_ESTIMATED"))', "commitRows(ctx, KEY_WORKOUT_LOGS, rows)"):
        assert token in seg, f"估算更新缺检查式/身份/降级契约：{token}"
    for forbidden in ("saveRows(", "rows.clear(", "WorkoutCalorieRules.estimate(draft, " + "70.0", '"MANUAL"', '"IGPSPORT"'):
        assert forbidden not in seg, f"估算更新不得越权/默认体重：{forbidden}"
    assert "estimateCompletedWorkoutChecked" in _s(TESTS / "WorkoutPlanStoreTest.kt") or "estimateAttachesOnlyToOwnedPlanCheckinAndMissingInputsOrUndoNeverLeaveBogusCalories" in _s(TESTS / "WorkoutPlanStoreTest.kt")

