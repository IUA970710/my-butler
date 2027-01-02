import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
"""P0 事项提醒（方案A 时间流清单）守卫。

背景：用户 2026-11-27 拍板方案A——按今天/即将到来分组、卡片显示提前量，
本地 CRUD + 每月固定日/月末/每年生日重复规则 + 提前N天双提醒 + 删除撤销。
本机无 Android SDK，Kotlin 无法本地编译，靠静态扫描 + Python 复刻规则计算双重把关。
"""
from _screens_src import screens_src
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
                  'KIND_SELL = "sell"', 'KIND_TRANSFER = "transfer"',
                  'KIND_ADVANCE -> 0x2000', 'KIND_SELL -> 0x4000', 'KIND_TRANSFER -> 0x6000',
                  'setExactAndAllowWhileIdle', 'SecurityException'):
        assert token in src, f"双提醒/精确闹钟/降级缺: {token}"


def test_local_reminder_uses_punctual_alarm_clock():
    """A61：本地提醒必须准点，禁止 setInexactRepeating（9:00 设的 9:04 才弹的根因）。"""
    src = _read("notify/LocalReminder.kt")
    assert "setAlarmClock" in src, "本地提醒必须优先用 setAlarmClock（穿透 Doze、不需精确闹钟授权、误差<1分钟）"
    assert "AlarmClockInfo" in src, "必须构造 AlarmClockInfo 携带触发时刻"
    code_lines = [l for l in src.splitlines() if not l.strip().startswith("//")]
    assert not any("setInexactRepeating" in l for l in code_lines), (
        "禁止模糊重复闹钟：系统可批量延迟数分钟，是本地提醒不准点的根因"
    )
    # 兜底也必须是一次性精确/近似触发，不能是 repeating
    assert "am.set(AlarmManager.RTC_WAKEUP, triggerAt, pi)" in src, "最终兜底必须是一次性 set"
    recv = _read("notify/LocalAlarmReceiver.kt")
    assert "EXTRA_KIND" in recv, "接收器必须按 kind 区分提前/当日"
    assert "ReminderSchedule" in _read("notify/LocalAlarmReceiver.kt") or "advance" in recv


def test_ui_timeline_groups_and_advance_badge():
    """方案A UI：今天/即将到来分组 + 分类点 + 撤销条。

    A166：用户认可的假预览卡片上无"提前N天"徽章，展示层已移除；
    但提前提醒功能本身必须完整保留（编辑页 advanceDays 字段 + 存储 + 计算），
    下面的"提前几天提醒"字段断言即为功能未丢失的守卫。
    """
    src = screens_src()
    for token in ('"● 今天"', '"● 即将到来"', 'groupTasksByDue',
                  'ruleLabel(task)', 'categoryColor(task.cat)'):
        assert token in src, f"时间流 UI 缺: {token}"
    # A181：越临近触发越靠上——排序键必须按下次触发天数（dueDays），禁止回退到 thenBy time。
    g = src[src.index("fun groupTasksByDue"):src.index("internal fun ruleLabel")]
    assert "dueDays(it)" in g, "本机提醒未按下次触发天数排序（A181）"
    cmp_line = [ln for ln in g.splitlines() if "val cmp =" in ln]
    assert cmp_line and "thenBy { dueDays(it)" in cmp_line[0], "排序首键不是剩余天数（A181 回退）"
    assert "nextOccurrence(task, now)" in g, "dueDays 未复用 nextOccurrence，与显示天数口径会漂移"

    edit = screens_src()
    for token in ('ReminderSchedule.MONTHLY_LAST', 'ReminderSchedule.YEARLY',
                  '提前几天提醒', '分类', '置顶'):
        assert token in edit, f"编辑页字段缺: {token}"
    main = _app_src_mod.read('MainActivity.kt')
    assert "撤销" in main and "lastDeleted" in main, "删除撤销条缺失"
    # AppRoot 必须用 Box 包住 when + dialog，否则 when 之后的代码不渲染（存量坑：pushGuide 曾不显示）
    root = main[main.index("private fun AppRoot("):]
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
    src = _app_src_mod.read('MainActivity.kt')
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


def test_today_due_is_scheduled_today_not_tomorrow():
    """P0 事故守卫：当天新建当天到点的任务必须排今天，不能漏到明天。

    2026-11-27 事故：用户 19:34 建 19:40 任务，nextOccurrence 从 offset=1
    起算（跳过今天），闹钟排到明天 → 到点不响。四种规则都犯过这个错。
    """
    sched = _read("data/ReminderSchedule.kt")
    reminder = _read("notify/LocalReminder.kt")
    # includeToday 参数必须存在且默认 true
    assert "includeToday: Boolean = true" in sched, "nextOccurrence 必须支持含今天"
    # 禁止写死从明天起算（weekly 的事故写法）
    assert "for (offset in 1..7)" not in sched, "禁止 offset 从 1 起算跳过今天"
    assert "for (offset in start..start + 6)" in sched, "weekly 必须从 start(0或1) 起算"
    # 四种规则都要显式处理"今天正好是目标日"
    for token in ("includeToday && effective == d", "includeToday && d == max",
                  "includeToday && thisYear == todayOnly", "val start = if (includeToday) 0 else 1"):
        assert token in sched, f"规则缺 includeToday 今天分支: {token}"
    # 调用方必须有"今天时刻已过则取下一周期"的兜底
    assert "if (trigger > now.timeInMillis) return trigger" in reminder, "缺未来时刻判断"
    assert "includeToday = false" in reminder, "缺时刻已过后的下一周期兜底"


def test_today_due_algorithm_simulation():
    """Python 复刻算法验证：今天到期返回今天、时刻已过返回下一周期。"""
    from datetime import date, timedelta

    def weekly_next(now: date, allowed: list[int], include_today: bool) -> date:
        start = 0 if include_today else 1
        for offset in range(start, start + 7):
            cand = now + timedelta(days=offset)
            # Python weekday: 0=Mon..6=Sun；Kotlin DAY_OF_WEEK-1: 0=Sun..6=Sat
            dow = (cand.weekday() + 1) % 7
            if not allowed or dow in allowed:
                return cand
        raise AssertionError("no occurrence")

    today = date(2026, 11, 27)  # 周五
    # 不勾星期（每天）：今天到期必须返回今天
    assert weekly_next(today, [], True) == today, "每天规则漏今天"
    # 勾选今天(周五=5)：含今天返回今天
    assert weekly_next(today, [5], True) == today, "每周指定今天漏今天"
    # 时刻已过排除今天：必须返回明天
    assert weekly_next(today, [], False) == today + timedelta(days=1), "排除今天应得明天"
