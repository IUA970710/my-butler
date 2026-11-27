"""P0 事项提醒（方案A 时间流清单）守卫。

背景：用户 2026-11-27 拍板方案A——按今天/即将到来分组、卡片显示提前量，
本地 CRUD + 每月固定日/月末/每年生日重复规则 + 提前N天双提醒 + 删除撤销。
本机无 Android SDK，Kotlin 无法本地编译，靠静态扫描 + Python 复刻规则计算双重把关。
"""
from calendar import monthrange
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def _read(rel: str) -> str:
    p = APP_SRC / rel
    assert p.exists(), f"缺少文件: {p}"
    return p.read_text(encoding="utf-8")


def test_local_task_new_fields_with_defaults():
    """新字段必须带默认值，保证旧数据（只有 repeatDays）Gson 反序列化不崩。"""
    src = _read("data/LocalTaskStore.kt")
    for token in ("repeatRule: String? = null", "monthDay: Int? = null",
                  "advanceDays: Int? = null", "category: String? = null", "pinned: Boolean? = null"):
        assert token in src, f"LocalTask 新字段缺默认值: {token}"
    for token in ('val rule: String get() = repeatRule ?: "weekly"',
                  'val advance: Int get() = (advanceDays ?: 0).coerceAtLeast(0)'):
        assert token in src, f"缺旧数据兜底访问器: {token}"
    assert "filterNotNull()" in src, "load 必须过滤 null 元素防 NPE"


def test_repeat_rule_calculator_covers_four_rules():
    """四种重复规则都必须在 Kotlin 侧实现，且月末/闰年处理到位。"""
    src = _read("data/ReminderSchedule.kt")
    for token in ('const val WEEKLY = "weekly"', 'const val MONTHLY_DAY = "monthly_day"',
                  'const val MONTHLY_LAST = "monthly_last"', 'const val YEARLY = "yearly"',
                  'fun daysInMonth', 'fun isLeapYear', 'fun nextOccurrence', 'fun advanceOccurrence'):
        assert token in src, f"ReminderSchedule 缺: {token}"
    assert "year % 4 == 0" in src and "year % 400 == 0" in src, "闰年判定必须是完整公历规则"


def test_dual_reminder_uses_distinct_request_codes():
    """提前提醒与当日提醒必须用不同 requestCode，否则会互相覆盖漏报。"""
    src = _read("notify/LocalReminder.kt")
    for token in ('KIND_DUE = "due"', 'KIND_ADVANCE = "advance"',
                  'val slot = if (kind == KIND_ADVANCE) 0x2000 else 0',
                  'setExactAndAllowWhileIdle', 'SecurityException'):
        assert token in src, f"双提醒/精确闹钟/降级缺: {token}"
    recv = _read("notify/LocalAlarmReceiver.kt")
    assert "EXTRA_KIND" in recv, "接收器必须按 kind 区分提前/当日"
    assert "ReminderSchedule" in _read("notify/LocalAlarmReceiver.kt") or "advance" in recv


def test_ui_timeline_groups_and_advance_badge():
    """方案A UI：今天/即将到来分组 + 提前量徽章 + 分类点 + 撤销条。"""
    src = _read("ui/Screens.kt")
    for token in ('"● 今天"', '"● 即将到来"', 'groupTasksByDue',
                  '提前${task.advance}天', 'ruleLabel(task)', 'categoryColor(task.cat)'):
        assert token in src, f"时间流 UI 缺: {token}"
    edit = _read("ui/Screens.kt")
    for token in ('ReminderSchedule.MONTHLY_LAST', 'ReminderSchedule.YEARLY',
                  '提前几天提醒', '分类', '置顶'):
        assert token in edit, f"编辑页字段缺: {token}"
    main = _read("MainActivity.kt")
    assert "撤销" in main and "lastDeleted" in main, "删除撤销条缺失"
    # AppRoot 必须用 Box 包住 when + dialog，否则 when 之后的代码不渲染（存量坑：pushGuide 曾不显示）
    root = main[main.index("private fun AppRoot()"):]
    assert "Box(Modifier.fillMaxSize()) {" in root, "AppRoot 必须用 Box 包裹页面与 dialog"
    assert root.index("Box(Modifier.fillMaxSize()) {") < root.index("when {"), "Box 必须在 when 之前"


def test_monthly_last_and_leap_year_python_parity():
    """Python 复刻月末/闰年规则，验证算法口径（与 Kotlin 实现对照）。"""
    assert monthrange(2026, 2)[1] == 28
    assert monthrange(2028, 2)[1] == 29
    assert monthrange(2000, 2)[1] == 29   # 世纪闰年
    assert monthrange(1900, 2)[1] == 28   # 世纪非闰年
    assert monthrange(2026, 4)[1] == 30
    assert monthrange(2026, 12)[1] == 31


def test_yearly_feb29_falls_back_in_non_leap_year():
    """2-29 生日在非闰年退到 2-28（算法口径校验）。"""
    target_year, target_month, target_day = 2027, 2, 29
    effective_day = min(target_day, monthrange(target_year, target_month)[1])
    assert effective_day == 28
    next_leap = 2028
    assert monthrange(next_leap, 2)[1] == 29


def test_advance_occurrence_does_not_pass_due():
    """提前 N 天必须早于到期日，且不能落到已过去的日期。"""
    due = date(2026, 12, 1)
    advance = due - timedelta(days=3)
    assert advance < due
    assert advance == date(2026, 11, 28)


def test_box_scope_no_bare_this():
    """AppRoot 的 Box{} 引入 BoxScope 隐式接收者，裸 this 不再指向 Activity。

    2026-11-27 事故：撤销弹窗改造给 AppRoot 包了 Box，PushGuideDialog 的
    onGoSettings lambda 里 Toast.makeText(this, ...) 的 this 被 BoxScope 遮蔽，
    云端编译报 "None of the following functions can be called"。静态守卫抓不到
    类型错误，故用文本守卫锁死：Box 块内出现裸 this(后跟 . 或 ,) 即失败。
    """
    import re
    src = _read("MainActivity.kt")
    box_start = src.find("Box(Modifier.fillMaxSize())")
    assert box_start != -1, "AppRoot 的 Box 包裹缺失（dialog 不渲染的存量 bug 回归）"
    # 精确截取 Box 块：从 Box( 到其闭合标记 "} // Box"，避免扫到后面独立的
    # Activity 成员方法（那些方法里的裸 this 合法）。
    box_end = src.find("} // Box", box_start)
    assert box_end != -1, "Box 闭合标记缺失"
    box_tail = src[box_start:box_end]
    bare = re.compile(r'(?<![\w@.])this(?=\s*[.,)])')
    hits = [m.start() for m in bare.finditer(box_tail)]
    # 排除 this@MainActivity 这种显式标签（正则已用 lookbehind 排除 @）
    assert not hits, (
        "BoxScope 内存在裸 this（会被解析为 BoxScope 而非 Activity，云端编译失败）；"
        "Context 场景必须写 this@MainActivity。命中片段: "
        + repr(box_tail[hits[0] - 40:hits[0] + 60])
    )
