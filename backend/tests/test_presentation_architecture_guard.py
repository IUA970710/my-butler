# -*- coding: utf-8 -*-
"""第一阶段 UI/功能解耦架构守卫：界面只渲染与转发，业务/持久化/状态在 presentation 层。

白名单只含非界面基础设施（无障碍守卫、WebView JS 注入桥）与数据模型类型引用；
MainActivity 仅保留 Activity 生命周期/系统排程胶水，AppRoot 编排必须走 AppRootController。
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KT = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
UI = KT / "ui"
PRES = KT / "presentation"
MAIN = KT / "MainActivity.kt"

# 冻结范围：Activity 生命周期壳（主题/凭据/系统入口）、无障碍守卫、WebView JS 注入桥、黄金图表手势页。
ACTIVITY_SHELLS = {p.name for p in UI.glob("*Activity.kt")}
FROZEN_INFRA = ACTIVITY_SHELLS | {"AutoBookA11yGuard.kt", "HabitInject.kt", "ScreensGold.kt"}
SCREEN_FILES = sorted(p for p in UI.glob("*.kt") if p.name not in FROZEN_INFRA)

BUSINESS = (
    "HealthStore", "AutoBookStore", "AssetStore", "CloudTaskStore", "LocalTaskStore",
    "CloudData", "UpdateRepository", "ApkDownloader", "NoticeRepository", "LocalNoticeStore",
    "LiveWeatherConfig", "Preferences", "Notifier", "LocalReminder", "PollWorker",
    "WeatherRefresh", "ReportRefresh", "HealthMetabolismRules", "BodyFatTrendRules",
    "WorkoutCalorieRules", "WorkoutPlanRules", "ManualWorkoutRules", "HealthReminderRules",
    "HealthIntakeRules", "RecoveryCheckInRules", "SupplementIntakeRules", "HealthDraftRules",
    "BodyMetrics", "PublicEstimateCacheService", "PublicFoodCatalog", "PublicNutritionLookup",
    "AutoBookService", "AutoBookKeepAlive", "AutoBookRules", "AutoBookMealCapture",
    "MiHealthUiReadCapture", "HabitTracker", "NoticeEventBus", "CloudSync",
)
CALL_RE = re.compile(r"\b(?:" + "|".join(BUSINESS) + r")(?=\.[A-Za-z_])")

CONTROLLERS = [
    "presentation/app/AppRootController.kt",
    "presentation/autobook/AutoBookSettingsController.kt",
    "presentation/cloud/CloudTaskEditorController.kt",
    "presentation/config/LocalConfigController.kt",
    "presentation/finance/FinanceController.kt",
    "presentation/finance/FinanceReportController.kt",
    "presentation/health/HealthBalancePresenter.kt",
    "presentation/health/HealthBodyController.kt",
    "presentation/health/HealthIntakeController.kt",
    "presentation/health/HealthIntakeEditorController.kt",
    "presentation/health/HealthNutritionControllers.kt",
    "presentation/health/HealthReminderSettingsController.kt",
    "presentation/health/SupplementIntakeController.kt",
    "presentation/health/WorkoutPlanControllers.kt",
    "presentation/report/ReportStatusPresenter.kt",
    "presentation/update/UpdateController.kt",
]


def _code(s: str) -> str:
    """只保留可执行代码：去注释与字符串字面量，避免文案/文档名误报。"""
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    s = re.sub(r"//[^\n]*", "", s)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', s)


def _business_hits(s: str):
    code = _code(s)
    # 纯数据模型类型引用允许（AmountEditorDialog(item: AssetStore.Item)）；禁止构造器调用。
    assert "AssetStore.Item(" not in code, "UI 不得直接构造 AssetStore.Item"
    code = code.replace("AssetStore.Item", "")
    return CALL_RE.findall(code)


def test_all_migrated_controllers_exist():
    for rel in CONTROLLERS:
        p = KT / rel
        assert p.is_file(), f"缺 presentation 控制器：{rel}"
        assert p.stat().st_size > 200, f"控制器不得是空壳：{rel}"


def test_ui_screens_have_no_direct_business_or_persistence_calls():
    assert len(SCREEN_FILES) >= 20, "扫描口径意外收窄"
    for p in SCREEN_FILES:
        hits = _business_hits(p.read_text(encoding="utf-8"))
        assert not hits, f"界面仍直接调用业务/持久化对象：{p.name} -> {sorted(set(hits))}"


def test_frozen_infra_files_are_declared_and_bounded():
    """非 Compose 桥只能出现在显式冻结清单，且不得扩散到新文件。"""
    assert {"MainActivity.kt"} <= {p.name for p in KT.glob("*Activity.kt")}
    assert len(ACTIVITY_SHELLS) >= 2, "Activity 壳扫描口径意外收窄"
    assert "AutoBookSettingsActivity.kt" in ACTIVITY_SHELLS
    for p in UI.glob("*.kt"):
        if p.name in ACTIVITY_SHELLS:
            assert ": ComponentActivity()" in p.read_text(encoding="utf-8"), f"冻结壳并非 Activity：{p.name}"
    assert FROZEN_INFRA - ACTIVITY_SHELLS == {"AutoBookA11yGuard.kt", "HabitInject.kt", "ScreensGold.kt"}


def test_presentation_has_no_composable_or_ui_imports():
    for p in PRES.rglob("*.kt"):
        s = p.read_text(encoding="utf-8")
        assert "@Composable" not in s, f"presentation 控制器不得声明 Composable：{p.name}"
        assert "import com.example.butler.ui." not in s, f"presentation 不得反向依赖 ui：{p.name}"
        assert len(s.splitlines()) < 800, f"presentation 文件超过 800 行：{p.name}"


def test_main_activity_approuter_delegates_to_controller():
    s = MAIN.read_text(encoding="utf-8")
    assert "AppRootController(" in s and "c.handleIncomingNotice()" in s
    assert "sync.loadCloudData(" not in s and "CloudTaskStore.save(" not in s
    assert "LocalTaskStore.upsert(" not in s and "NoticeRepository(" not in s
    root = s[s.index("private fun AppRoot("):]
    # Activity 启动期系统排程胶水保留在 onCreate/onResume；AppRoot 编排内零业务直调。
    hits = _business_hits(root)
    assert not hits, f"AppRoot 仍直接调用业务/持久化对象：{sorted(set(hits))}"


def test_guard_catches_injected_direct_call():
    """故障注入（仅在内存字符串中）：守卫口径必须能拦住界面新增业务直调。"""
    injected = "val x = HealthStore.workoutPlans(ctx)\n// HealthStore.workoutPlans(ctx)"
    assert _business_hits(injected) == ["HealthStore"]
    assert _business_hits("val x: AssetStore.Item = item") == []
