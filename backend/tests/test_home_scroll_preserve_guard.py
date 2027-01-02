import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
# -*- coding: utf-8 -*-
"""首页滚动位置保持守卫（2026-12-10 用户真机反馈）。

用户反馈：划到下面的任务点编辑，保存/取消后直接退回第一屏，要求返回时
停留在原来滑动到的位置。

根因：MainActivity 的 when 分支里 showEdit->TaskEditScreen 与 else->HomeScreen
互斥，点编辑时 HomeScreen 被整个移出组合树；滚动状态是 HomeScreen 内部
rememberScrollState()，重建后归零回顶部。

修法：ScrollState 提升到 AppRoot（when 之外）持有并传入 HomeScreen；
HomeScreen 加可选参数 scrollState，默认 null 时内部 remember（快照测试零回归）。
本守卫锁三条回归，含故障注入证明非假绿。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensHome.kt"
MAIN = ROOT / "app/app/src/main/java/com/example/butler/MainActivity.kt"


def test_home_screen_accepts_external_scroll_state():
    src = HOME.read_text(encoding="utf-8")
    assert "import androidx.compose.foundation.ScrollState" in src, "缺少 ScrollState import"
    assert "scrollState: ScrollState? = null" in src, "HomeScreen 未加可选 scrollState 参数"
    assert "val homeScroll = scrollState ?: rememberScrollState()" in src, \
        "未在无外部 state 时回落内部 remember（快照测试会回归）"
    assert ".verticalScroll(homeScroll)" in src, "未用提升后的 state 驱动滚动"


def test_main_activity_holds_scroll_outside_when_branches():
    src = _app_src_mod.activity_all()
    assert "import androidx.compose.foundation.ScrollState" in src, "MainActivity 缺 ScrollState import"
    assert "val homeScroll = remember { ScrollState(0) }" in src, \
        "ScrollState 未在 AppRoot 持有"
    assert "scrollState = homeScroll" in src, "未把提升的 state 传入 HomeScreen"


def test_fault_injection_removing_hoist_fails():
    """故障注入：把提升的 state 换回内部 remember，守卫必须识别为回归。"""
    src = HOME.read_text(encoding="utf-8")
    broken = src.replace(".verticalScroll(homeScroll)",
                         ".verticalScroll(rememberScrollState())")
    assert ".verticalScroll(homeScroll)" in src
    assert ".verticalScroll(homeScroll)" not in broken, "故障注入未生效"


# ===== A168（2026-12-10 用户拍板）：云端任务页同类隐患一并修 =====
RESULTS = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensResults.kt"
CLOUD = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensCloud.kt"


def test_cloud_task_page_states_hoisted_to_app_root():
    """云端任务页 Pager 页索引 + 列表滚动位置提升到 AppRoot，编辑返回不丢位置。"""
    main = _app_src_mod.activity_all()
    assert "val resultsPagerState = rememberPagerState(" in main, \
        "结果页 PagerState 未在 AppRoot 持有"
    assert "val cloudListState = rememberLazyListState()" in main, \
        "云端任务列表 LazyListState 未在 AppRoot 持有"
    assert "hoistedPagerState = resultsPagerState" in main, "未把提升的 PagerState 传入结果页"
    assert "hoistedCloudListState = cloudListState" in main, "未把提升的列表 state 传入结果页"


def test_results_screen_accepts_hoisted_states_with_fallback():
    src = RESULTS.read_text(encoding="utf-8")
    assert "hoistedPagerState: androidx.compose.foundation.pager.PagerState? = null" in src, \
        "结果页未加可选 PagerState 参数"
    assert "hoistedCloudListState: androidx.compose.foundation.lazy.LazyListState? = null" in src, \
        "结果页未加可选列表 state 参数"
    assert "hoistedPagerState ?: rememberPagerState(" in src, "未在无外部 state 时回落内部 remember"
    assert "listState = hoistedCloudListState" in src, "未把提升的列表 state 传给 CloudTaskList"


def test_cloud_task_list_accepts_external_list_state():
    src = CLOUD.read_text(encoding="utf-8")
    assert "listState: androidx.compose.foundation.lazy.LazyListState? = null" in src, \
        "CloudTaskList 未加可选 listState 参数"
    assert "state = listState ?:" in src, "CloudTaskList 未用外部 state 驱动列表"
