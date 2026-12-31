# -*- coding: utf-8 -*-
"""A378 P4训练计划规则与检查式存储底层守卫；行为主证WorkoutPlanRulesTest/StoreTest。尚无训练UI/消耗公式/设备接入，不代表已上线。"""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HEALTH = ROOT / "app/app/src/main/java/com/example/butler/health"
TESTS = ROOT / "app/app/src/test/java/com/example/butler/health"
def _s(p): return p.read_text(encoding="utf-8")

def test_plan_rules_are_pure_user_selected_and_do_not_invent_calories_or_prescriptions():
    r = _s(HEALTH / "WorkoutPlanRules.kt")
    for token in ("raw.split(',')", 'Regex("[1-7]")', "days.toSet().size != days.size", "LocalDate.parse(date", "atStartOfDay(java.time.ZoneId.systemDefault())", "if (v.type == WorkoutType.WEIGHTED)", "if (v.type !in listOf(WorkoutType.BODYWEIGHT, WorkoutType.WEIGHTED))", "if (v.type == WorkoutType.WEIGHTED) v.weightKg else null", 'source = "PLAN"', "kcal = null"):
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
    for token in ("if (now <= 0L)", "val plans = workoutPlans(ctx).filter { it.id == planId }", "if (plans.size != 1)", "WorkoutPlanRules.snapshot(plans.single(), date)", "rows.any { it.firstOrNull() == log.id }", "return@synchronized HealthWriteResult.OK", "rows.add(workoutLogRow(log))", "commitRows(ctx, KEY_WORKOUT_LOGS, rows)"):
        assert token in complete, f"按日打钩缺：{token}"
    for token in ("WorkoutPlanRules.logId(planId, date)", "if (matches.size != 1)", 'old.getOrNull(9) != "PLAN"', "old.getOrNull(2) == WorkoutType.CYCLING.name", "rows.removeAt(index)", "commitRows(ctx, KEY_WORKOUT_LOGS, rows)"):
        assert token in undo, f"撤销打钩缺：{token}"
    assert "fun upsertWorkoutPlan(ctx: Context, v: WorkoutPlan)" in store and "fun addWorkoutLog(ctx: Context, v: WorkoutLog)" in store, "旧兼容写入接口不能被删除"

def test_plan_behavior_tests_exist_and_training_entry_stays_planned_until_ui_ready():
    for fname, names in (("WorkoutPlanRulesTest.kt", ("weekdaysAreCanonicalAndUserChosenOnly", "validationDoesNotTruncateOrInventIncompatibleLoads", "completionSnapshotIsStableAndDoesNotPretendCaloriesEstimated")), ("WorkoutPlanStoreTest.kt", ("checkedPlanCreateEditKeepsIdentityAndDoesNotAcceptInvalidOrDuplicateRows", "completionIsIdempotentScheduledOnlySnapshotsPlanAndUndoLeavesOthers", "deletingPlanDoesNotEraseCompletedHistoryAndRepeatDeleteFails"))):
        src = _s(TESTS / fname)
        for name in names:
            assert name in src, f"缺少P4行为测试：{name}"
    hub = _s(ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt")
    row = next(l for l in hub.splitlines() if '"训练 · 骑行 · 手环"' in l and l.strip().startswith("HubItem("))
    assert 'badge = "规划中", enabled = false' in row, "训练真实UI/估算/设备未完成前不得点亮"
