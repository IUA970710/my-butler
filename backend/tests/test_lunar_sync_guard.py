# -*- coding: utf-8 -*-
"""农历生日 + 移除云端同步 + 检查更新即时反馈 守卫（2026-11-27 用户拍板）。

真实场景（用户家人过农历生日）：
- 农历六月初六 → 公历 2026-07-19（周日）、2027-07-09（周五）；
  依据是权威万年历，不可改。守卫同时检查源码按"当前农历年"扫描、
  闰月取第一个月，防止又出现"固定提前 N 天"或"拿农历年当公历年"的低级错。
- 用户明确移除云端同步开关与误导 Toast，任何回加都要 FAIL。
"""
from _screens_src import screens_src
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
LUNAR = (SRC / "data" / "LunarCalendar.kt").read_text(encoding="utf-8")
TASK = (SRC / "data" / "LocalTaskStore.kt").read_text(encoding="utf-8")
SCHED = (SRC / "data" / "ReminderSchedule.kt").read_text(encoding="utf-8")
SCREENS = screens_src()
import _app_src
MAIN = _app_src.activity_all()


def test_lunar_uses_native_icu_no_dependency():
    assert "android.icu.util.ChineseCalendar" in LUNAR
    assert "API 24+" in LUNAR, "必须写明 minSdk 依据，防止后人引入第三方库"
    assert "IS_LEAP_MONTH, 0" in LUNAR, "闰月默认取第一个月（用户拍板）"
    assert "getActualMaximum" in LUNAR, "农历月没有 30 号时必须退到该月最后一天"
    assert "ChineseCalendar(java.util.Date(now.timeInMillis))" in LUNAR, \
        "真编译教训：java.util.TimeZone 不匹配 ICU 构造函数、ICU Calendar 无 time setter；必须用 Date 单参"
    assert "val cc = ChineseCalendar()" in LUNAR, "换算用无参构造，不依赖 java.util.TimeZone"


def test_lunar_scans_by_current_lunar_year_not_gregorian():
    """核心防错：农历年 != 公历年，必须回读公历日期再和今天比较。"""
    assert "ChineseCalendar.EXTENDED_YEAR" in LUNAR, \
        "必须用绝对年：YEAR 是 60 甲子周期(1-60)、ERA=AM(0) 会算出公元前日期，农历生日永不响"
    assert "ChineseCalendar.ERA, ChineseCalendar.AM" not in LUNAR or "cc.set(ChineseCalendar.ERA, ChineseCalendar.AM)" not in LUNAR, \
        "禁止把 ERA 设成 AM(0)（无效周期）"
    assert "currentLunarYear(now)" in LUNAR or "ChineseCalendar.EXTENDED_YEAR)" in LUNAR
    assert "for (offset in 0..2)" in LUNAR, "必须扫当前农历年及后两年"
    assert "candidate.before(today)" in LUNAR, "过去日期必须跳过"
    assert "includeToday" in LUNAR, "今天到点必须能响（P0 铁律）"


def test_lunar_reuses_existing_fields_and_defaults_to_solar():
    assert 'calendarType: String? = null' in TASK
    assert 'calendarType == "lunar"' in TASK
    assert "val lunarMonth" in TASK and "val lunarDay" in TASK, "农历月日复用现有字段，不新增存储"
    assert "task.isLunar" in SCHED, "YEARLY 分支必须按历法分流"


def test_edit_screen_has_segmented_calendar_switch_and_preview():
    assert '"solar" to "阳历（公历）"' in SCREENS
    assert '"lunar" to "农历（阴历）"' in SCREENS
    assert "LunarCalendar.nextLunarOccurrence" in SCREENS, "编辑页必须显示自动换算的下一次公历日期"
    assert "农历生日对应的公历日期" in SCREENS
    assert "农历月" in SCREENS and "农历日" in SCREENS
    assert "农历${task.lunarMonth}月${task.lunarDay}日" in SCREENS, "列表卡片要标出农历规则"


def test_ui_contrast_on_new_calendar_control():
    """UI 铁律：新增分段按钮文字必须显式 color，不许裸 Text。"""
    segment = SCREENS[SCREENS.index('"solar" to "阳历'):SCREENS.index('"solar" to "阳历') + 1800]
    assert "color = if (calendarType == key) cs.onPrimary else cs.onSurface" in segment
    assert "color = cs.onSurface" in SCREENS[SCREENS.index("历法"):SCREENS.index("历法") + 400]


def test_cloud_sync_switch_and_misleading_toast_removed():
    assert "同步到云端备份" not in SCREENS, "开关必须移除（用户拍板帮助不大）"
    assert "已同步云端" not in SCREENS and "已同步" not in SCREENS
    assert "onSync" not in SCREENS and "onSync" not in MAIN
    assert "同步失败，请检查网络" not in MAIN, "误导 Toast 必须移除"
    assert "云端同步失败，提醒仍在本机生效" not in MAIN
    assert "sync.loadCloudData(" in MAIN, "MainActivity 必须通过 CloudSync 实例调用同步"


def test_new_task_never_marks_sync():
    assert "syncToCloud = false" in SCREENS, "新建任务一律不勾选同步"


def test_update_check_has_immediate_feedback_and_real_error():
    assert "checkingUpdate = true" in MAIN and "checkingUpdate = false" in MAIN
    home = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
            / "ui" / "ScreensHome.kt").read_text(encoding="utf-8")
    assert 'Text("检查更新 ›"' not in home, "2026-12-23：检查更新已收进设置·本机，首页不再显示"
    hub = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
           / "ui" / "ScreensCategory.kt").read_text(encoding="utf-8")
    assert 'HubItem("更", "检查更新", "版本号与更新说明"' in hub, "检查更新入口必须在设置·本机大类"
    assert "result.error" in MAIN and "result.info" in MAIN
    assert "已是最新版本" in MAIN, "只有确认无新版本才允许报已是最新"
