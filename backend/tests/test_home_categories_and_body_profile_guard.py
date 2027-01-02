import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
# -*- coding: utf-8 -*-
"""2026-12-23 首页 4 大类重构 + ＋双选 + 出生日期派生年龄 守卫。

锁定用户拍板口径：
  1) 首页只保留 4 大类入口，移除「检查更新 ›」「事项提醒」；
  2) ＋ 弹底部双选面板，分别进本地/云端任务新建；
  3) 身体数据只存出生日期，年龄实时派生，不手填、不缓存；
  4) 新页面与路由仍仅存本机，通知/灵动岛直达路由零改动。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui"
HEALTH = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "health"
MAIN = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "MainActivity.kt")


def _s(name: str) -> str:
    return (UI / name).read_text(encoding="utf-8")


def test_home_has_only_four_category_entries():
    home = _s("ScreensHome.kt")
    for label in ('"财务 · 投资"', '"健康 · 饮食训练"', '"情报 · 日程"', '"设置 · 本机"'):
        assert home.count(label) == 1, f"首页大类入口缺失或重复：{label}"
    assert 'Text("检查更新 ›"' not in home, "首页不得再显示检查更新"
    assert 'SectionTitle("事项提醒（本机到点提醒）")' not in home, "首页不得再显示事项提醒"
    assert 'HomeEntryRow(0, "数据看板"' not in home, "首页不得残留旧业务入口"
    assert 'onOpenCategory: (String) -> Unit = {}' in home, "首页缺大类入口回调"


def test_plus_choice_sheet_routes_to_both_task_editors():
    home = _s("ScreensHome.kt")
    assert "AddTaskChoiceSheet(" in home, "＋ 未弹双选底部面板"
    assert '"本地任务", "仅存本机 · 到点本机提醒"' in home
    assert '"云端任务", "云端定时执行 · 上报结果"' in home
    assert 'Text("取消"' in home, "底部面板缺独立取消按钮"
    main = _app_src_mod.activity_all()
    assert "fun openAddLocal() { editing = null; showEdit = true }" in main, "本地任务新建未接 TaskEditScreen"
    assert "onAddLocal = { c.openAddLocal() }" in main, "本地任务新建未接控制器"
    assert "fun openAddCloud() { cloudEditing = null; showCloudEdit = true }" in main, "云端任务新建未接 CloudTaskEditScreen"
    assert "onAddCloud = { c.openAddCloud() }" in main, "云端任务新建未接控制器"


def test_category_hub_is_table_driven_and_direct_routes_preserved():
    hub = _s("ScreensCategory.kt")
    main = _app_src_mod.activity_all()
    assert "private data class HubItem(" in hub and "private data class HubGroup(" in hub, \
        "大类页必须由表驱动，不得写 4 份重复代码"
    for label in ('"资产总览"', '"投资净值"', '"ETF 看板"', '"黄金行情"', '"自动记账设置"',
                  '"身体数据"', '"天气日报"', '"机票监控"', '"云端任务"', '"本地任务"',
                  '"数据导入与配置"', '"检查更新"'):
        assert label in hub, f"大类页缺子项：{label}"
    assert 'badge = "规划中", enabled = false' in hub, "未落地功能须标规划中且不可点"
    assert "categoryRoute != null -> CategoryRouteScreen(" in main, "MainActivity 未接大类路由"
    assert "notifier" not in hub.lower() and "CloudSync" not in hub, "大类页不得引入云端/通知写入"
    # 通知直达路由保留
    effect = _app_src_mod.approuter_effect()
    assert "val d = incomingNotice.value ?: return" in effect, "通知直达链路被破坏"
    assert "if (showResults) requestResultsPage(" in effect, \
        "通知直达页定位被破坏（A332：仅结果页已打开时显式切页，首次走 startPage+jumpToken）"
    assert "resultsPagerState.requestScrollToPage(page)" in main, "通知直达页定位回调未接 Pager"


def test_birth_date_derived_age_and_local_only():
    models = (HEALTH / "HealthModels.kt").read_text(encoding="utf-8")
    store = (HEALTH / "HealthStore.kt").read_text(encoding="utf-8")
    metrics = (HEALTH / "BodyMetrics.kt").read_text(encoding="utf-8")
    hub = _s("ScreensCategory.kt")
    body = _app_src_mod.read("presentation/health/HealthBodyController.kt")
    assert "val birthDate: String? = null" in models, "BodyProfile 缺出生日期字段"
    assert "f.getOrNull(5)?.ifBlank { null }" in store, "HealthStore 未兼容旧 5 字段记录"
    assert "opt(v.birthDate)" in store, "saveBodyProfile 未持久化出生日期"
    assert "fun ageAt(birthDate: String?, today: Calendar" in metrics, "缺周岁实时派生纯函数"
    assert "fun isValidBirthDate(" in metrics, "缺出生日期合法性校验"
    assert 'controller.openEditor("birthDate")' in hub and "BirthDateSheet(" in hub, "身体数据页缺出生日期弹层"
    assert "fun saveBirthDate(value: String) { save(profile.copy(birthDate = value)); editing = null }" in body, \
        "出生日期保存未走 HealthStore"
    assert "copy(age = null" in body, "年龄不得缓存，保存时须清空 age"
    for token in ("CloudSync", "CloudData", "OkHttp", "HttpURLConnection", "URL(", "NotificationListener"):
        assert token not in metrics and token not in hub and token not in body, \
            f"身体数据代码不得含网络/云端/通知 API：{token}"
