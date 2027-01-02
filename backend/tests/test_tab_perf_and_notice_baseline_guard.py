"""第一层 tab 切换性能 + 新装执行动态空列表守卫（2026-11-26）。

用户反馈：
  1) 新装 APP 执行动态显示一堆历史测试通知 —— 要求初始为空、后续新动态正常显示。
  2) 第一层三 tab（执行动态/数据报告/云端任务）快速切换明显比第二层报告 tab
     卡顿 —— 根因是 when(tab) 每次切换完整 dispose+重组，通知 19 张卡全量构造，
     每张还带入场 Animatable 重播。第二层是 WebViewPool attach/detach 零成本。
"""
from _screens_src import screens_src
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
SCREENS = screens_src()
import _app_src
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
MAIN = APP / "MainActivity.kt"
ALL_SRC = _app_src.activity_all()
PREFS = APP / "data" / "Preferences.kt"


def _strip_comments(src):
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


# ---- 新装执行动态初始为空 ----
def test_notice_baseline_water_mark_exists():
    """Preferences 需有通知基线水位：首次安装把当时通知记为历史，之后才显示新动态。"""
    src = _strip_comments(PREFS.read_text(encoding="utf-8"))
    assert "KEY_NOTICE_BASELINE" in src, "缺少通知基线 key"
    assert "getNoticeBaseline" in src and "setNoticeBaseline" in src, "缺少基线读写"


def test_visible_notices_filters_history_before_baseline():
    """visibleNotices 必须：基线为空时记为水位并返回空；否则只显示晚于基线的新动态。"""
    src = _strip_comments(ALL_SRC)
    i = src.index("private fun visibleNotices")
    body = src[i:src.index("\n    }", i) + 6]
    assert "baseline.isBlank()" in body, "未处理首次安装（基线为空）"
    # A34：首次安装云端部分为空（cloudVisible = emptyList()），但仍要返回本地执行记录，
    # 不是整函数 return emptyList()——用户本地提醒的记录不能被云端基线吞掉。
    assert "cloudVisible = emptyList()" in body, "首次安装云端部分必须空"
    assert "setNoticeBaseline" in body, "首次安装必须记录水位"
    assert "created_at > baseline" in body, "必须只显示晚于基线的新动态"
    assert "it.id !in hidden" in body, "本地手动隐藏的卡片仍需过滤"


# ---- 第一层 tab 切换性能 ----
def test_notice_list_uses_lazy_column():
    """通知列表必须 LazyColumn，禁止全量构造 19+ 张卡（切 tab 首帧提速）。"""
    src = _strip_comments(SCREENS)
    i = src.index("internal fun NoticeList")
    body = src[i:src.index("internal fun SwipeableNoticeCard")]
    assert "LazyColumn" in body, "通知列表未改 LazyColumn"
    assert "items(notices, key =" in body, "LazyColumn 需要稳定 key 复用卡片"
    assert "verticalScroll" not in body, "仍用全量 verticalScroll 构造所有卡片"


def test_cloud_task_list_uses_lazy_column():
    """云端任务列表同样 LazyColumn，避免切 tab 全量重建。"""
    src = _strip_comments(SCREENS)
    i = src.index("internal fun CloudTaskList")
    body = src[i:src.index("fun CloudTaskEditScreen")] if "fun CloudTaskEditScreen" in src[i:] else src[i:i + 2600]
    assert "LazyColumn" in body, "云端任务列表未改 LazyColumn"
    assert "items(tasks, key =" in body, "需稳定 key"


def test_notice_card_has_no_entry_animation():
    """通知卡不得有入场 Animatable/LaunchedEffect：切 tab 重建会重播导致掉帧。"""
    src = _strip_comments(SCREENS)
    i = src.index("internal fun SwipeableNoticeCard")
    body = src[i:src.index("internal val REPORT_KEYS")]
    assert "alpha.animateTo" not in body, "入场动画会随切 tab 重播，导致掉帧"
    assert "detectHorizontalDragGestures" in body, "甩出删除手势必须保留（用户明确要求）"
    assert "Animatable(offsetX)" in body, "甩出回弹动画必须保留"


def test_tab_switch_keeps_webview_pool_unchanged():
    """第二层报告 tab 的池化机制不能被本次重构破坏（它本是丝滑基准）。"""
    src = _strip_comments(SCREENS)
    # 2026-11-28：改为单层 5 页 HorizontalPager（动态/天气/ETF/机票/云端任务），
    # 仍是「按需组合」而非 alpha 叠放多个滚动容器；杜绝嵌套 Pager 互吃手势。
    assert "HorizontalPager" in src, "未用 HorizontalPager（左右滑动切页失效）"
    assert "when (page)" in src, "Pager 内容仍需按需组合（禁止叠放多个滚动容器抢手势）"
    assert "WebViewPool" in src and "ReportPage" in src, "报告页池化架构被破坏"
    assert "ReportPanel" not in _strip_comments(SCREENS), "旧嵌套 ReportPanel 未移除（嵌套 Pager 互吃手势）"


def test_derived_values_are_cached():
    """首页 latestNotice 派生值需 remember，避免每次重组遍历通知列表。"""
    src = _strip_comments(_app_src_mod.activity_all())
    assert "val latestNotice get() = notices.maxByOrNull { it.created_at }" in src, \
        "latestNotice 未在控制器统一派生"
    assert "latestNotice = c.latestNotice" in src, "HomeScreen 未使用控制器派生的 latestNotice"
