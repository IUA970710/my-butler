# -*- coding: utf-8 -*-
"""守卫：首页「云端任务」卡片点击直达云端任务页（2026-11-27 用户拍板）。"""
from _screens_src import screens_src
from pathlib import Path
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
SCREENS = screens_src()
MAIN = _app_src_mod.read("MainActivity.kt")


def _home_segment():
    """A94：HomeScreen 拆到 ScreensHome.kt，从单文件读取保证切片精确。"""
    p = APP / "ui" / "ScreensHome.kt"
    return p.read_text(encoding="utf-8")


def _results_segment():
    return SCREENS[SCREENS.index("fun ResultsScreen("):SCREENS.index("fun NoticeList(")]


def test_home_cloud_stat_is_clickable():
    seg = _home_segment()
    assert "onOpenCloudTasks: () -> Unit" in seg, "HomeScreen 缺 onOpenCloudTasks 回调"
    assert 'StatBlock("云端任务 ›"' in seg, "云端任务卡片应有可点击提示"
    assert "Modifier.clickable { onOpenCloudTasks() }" in seg, "云端任务卡片未接点击"


def test_results_accepts_initial_tab():
    seg = _results_segment()
    assert "initialTab: Int = -1" in seg, "ResultsScreen 缺 initialTab 参数"
    # A79（2026-12-01）单层 5 页 Pager（返程取消独立 tab）：initialTab=2→页4，
    # 通知报告跳转→页1+reportTab（3 份报告，返程与去程共用机票页 index2）。
    assert "initialTab == 2 -> 4" in seg, "云端任务直达(initialTab=2)未映射到第 5 页（A79 5 页）"
    assert "initialReportTab >= 0 -> 1 + initialReportTab.coerceIn(0, 2)" in seg, \
        "通知的报告 tab 跳转未映射到 5 页 Pager"
    assert "initialPage = startPage" in seg, "Pager 未用 startPage 作为初始页"


def test_main_wires_cloud_jump_and_reset():
    ctrl = _app_src_mod.read("presentation/app/AppRootController.kt")
    assert "var jumpTab by mutableStateOf(-1)" in ctrl, "AppRootController 缺 jumpTab 状态"
    assert "fun openCloudTasks() { showResults = true; jumpTab = 2; jumpReport = -1; jumpToken++ }" in ctrl, \
        "首页卡片未把 jumpTab 设为 2（含 jumpToken 强制切页）"
    assert "onOpenCloudTasks = { c.openCloudTasks() }" in MAIN, "首页卡片未接 openCloudTasks"
    assert "initialTab = c.jumpTab" in MAIN, "ResultsScreen 未接收 jumpTab"
    assert "fun backResults() { showResults = false; jumpReport = -1; jumpTab = -1 }" in ctrl, \
        "返回时必须重置 jumpTab，否则下次进结果页仍停在云端任务"
    assert "onBack = { c.backResults() }" in MAIN, "返回时必须接 backResults 重置 jumpTab"
    assert "jumpTab = -1" in _app_src_mod.approuter_effect(), \
        "通知跳转必须清掉 jumpTab，避免和被点击的卡片跳转串味"
