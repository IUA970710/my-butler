# -*- coding: utf-8 -*-
"""守卫：首页「云端任务」卡片点击直达云端任务页（2026-11-27 用户拍板）。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
SCREENS = (APP / "ui" / "Screens.kt").read_text(encoding="utf-8")
MAIN = (APP / "MainActivity.kt").read_text(encoding="utf-8")


def _home_segment():
    return SCREENS[SCREENS.index("fun HomeScreen("):SCREENS.index("fun TaskEditScreen(")]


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
    assert "if (initialTab >= 0) initialTab else if (initialReportTab >= 0) 1 else 0" in seg, \
        "初始 tab 必须优先用 initialTab，同时保留通知的报告 tab 跳转"


def test_main_wires_cloud_jump_and_reset():
    assert "var jumpTab by remember { mutableStateOf(-1) }" in MAIN, "MainActivity 缺 jumpTab 状态"
    assert "onOpenCloudTasks = { showResults = true; jumpTab = 2; jumpReport = -1 }" in MAIN, \
        "首页卡片未把 jumpTab 设为 2"
    assert "initialTab = jumpTab" in MAIN, "ResultsScreen 未接收 jumpTab"
    assert "onBack = { showResults = false; jumpReport = -1; jumpTab = -1 }" in MAIN, \
        "返回时必须重置 jumpTab，否则下次进结果页仍停在云端任务"
    assert "jumpTab = -1                  // 通知跳转" in MAIN, \
        "通知跳转必须清掉 jumpTab，避免和被点击的卡片跳转串味"
