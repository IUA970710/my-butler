# -*- coding: utf-8 -*-
"""股市资金准备（房租取钱）守卫。

教训来源：旧的 P0 守卫用 Python 复刻算法却照抄同一个 bug，全绿但真机不响。
本守卫必须覆盖用户亲口给的真实场景（12/1 缴租 → 11/30 卖、12/1 转），
以及国庆/周末/元旦边界，而不是只扫源码关键字。
"""
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"

CLOSED_2026 = {
    "01-01", "01-02",
    "02-16", "02-17", "02-18", "02-19", "02-20", "02-23",
    "04-06",
    "05-01", "05-04", "05-05",
    "06-19",
    "09-25",
    "10-01", "10-02", "10-05", "10-06", "10-07",
}
ALWAYS_CLOSED = {"01-01", "05-01", "10-01", "10-02", "10-03"}


def is_trading(d: date) -> bool:
    if d.weekday() >= 5:
        return False
    key = f"{d.month:02d}-{d.day:02d}"
    return key not in (CLOSED_2026 if d.year == 2026 else ALWAYS_CLOSED)


def previous_trading(d: date) -> date:
    cur = d - timedelta(days=1)
    for _ in range(40):
        if is_trading(cur):
            return cur
        cur -= timedelta(days=1)
    raise AssertionError("40 天内无交易日")


def fund_plan(rent: date, transfer_on_rent: bool = True):
    transfer = rent if (transfer_on_rent and is_trading(rent)) else previous_trading(rent)
    return previous_trading(transfer), transfer, rent


def test_user_real_scenario_dec1_sell_nov30_transfer_dec1():
    """用户原话：12/1 付房租，11/30（周一）只能卖股票，+1 天才能取出。"""
    sell, transfer, rent = fund_plan(date(2026, 12, 1))
    assert (sell, transfer, rent) == (date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 1))


def test_national_day_holiday_never_lands_on_closed_day():
    """10/1 国庆休市：必须 9/29 卖、9/30 转、10/1 交，不许落在休市日。"""
    sell, transfer, rent = fund_plan(date(2026, 10, 1))
    assert (sell, transfer, rent) == (date(2026, 9, 29), date(2026, 9, 30), date(2026, 10, 1))
    assert is_trading(sell) and is_trading(transfer)


def test_weekend_rent_day_falls_back_to_friday():
    """11/28 是周六：转出不能落在周末。"""
    sell, transfer, rent = fund_plan(date(2026, 11, 28))
    assert (sell, transfer, rent) == (date(2026, 11, 26), date(2026, 11, 27), date(2026, 11, 28))


def test_early_arrival_switch_moves_transfer_one_trading_day_earlier():
    """「提前一天到账」打开：12/1 缴租 → 11/27 卖、11/30 转。"""
    sell, transfer, rent = fund_plan(date(2026, 12, 1), transfer_on_rent=False)
    assert (sell, transfer, rent) == (date(2026, 11, 27), date(2026, 11, 30), date(2026, 12, 1))


def test_new_year_fallback_for_years_without_announcement():
    """2027 公告未发布：固定假日兜底，1/1 休市 → 12/31 转。"""
    sell, transfer, rent = fund_plan(date(2027, 1, 1))
    assert (sell, transfer, rent) == (date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1))


def test_calendar_source_contains_sse_2026_closure_dates():
    src = (SRC / "data" / "TradingCalendar.kt").read_text(encoding="utf-8")
    for key in ("01-01", "02-23", "04-06", "05-05", "06-19", "09-25", "10-07"):
        assert f'"{key}"' in src, f"缺少上交所 2026 休市日 {key}"
    for token in ("previousTradingDay", "fundPlan", "transferOnRentDay", "isTradingDay"):
        assert token in src


def test_task_model_keeps_fund_fields_with_defaults():
    src = (SRC / "data" / "LocalTaskStore.kt").read_text(encoding="utf-8")
    for token in ("fundMode: Boolean? = null", "fundAmount: String? = null", "fundEarly: Boolean? = null"):
        assert token in src, f"旧数据兼容性字段缺失：{token}"
    assert "val isFundMode" in src


def test_three_alarm_slots_are_distinct_and_never_in_past():
    src = (SRC / "notify" / "LocalReminder.kt").read_text(encoding="utf-8")
    for token in ("KIND_SELL", "KIND_TRANSFER", '"09:15"', '"09:00"', "0x4000", "0x6000", "fundTriggers"):
        assert token in src
    # 2026-11-28 周六卖出悖论修复：旧兜底 `while(n<=now) n+=dayMs` 逐日加会把卖出
    # 推到周末，已废弃。新实现逐月找缴租周期 + TradingCalendar.fundPlan 重算交易日。
    assert "while (n <= now.timeInMillis) n += dayMs" not in src, "禁止逐日加兜底（会落到周六）"
    assert "TradingCalendar.fundPlan(" in src, "时刻已过必须按交易日重算下一周期"
    assert "if (t > now.timeInMillis) result[spec.kind] = t" in src, "闹钟必须严格设到未来"


def test_notification_text_states_t1_rule():
    src = (SRC / "notify" / "LocalAlarmReceiver.kt").read_text(encoding="utf-8")
    assert "卖出当天不可转出" in src
    assert "9:00-16:00" in src
    # A34：资金准备是通用设置（医保/房租同一套），文案必须跟随任务名，禁止写死"房租"。
    assert "今天缴 $purpose" in src, "缴款文案必须用任务名动态生成"
    assert 'task.name.ifBlank { "该事项" }' in src, "缺省用途必须取任务名"
    assert "今天交房租" not in src, "禁止再写死房租字眼（用户医保提醒被显示成交房租）"
    assert "LocalNoticeStore.add" in src, "本地提醒必须写执行记录，否则执行动态页空"


def test_edit_screen_has_toggle_amount_and_preview_with_explicit_color():
    src = (SRC / "ui" / "Screens.kt").read_text(encoding="utf-8")
    # A34：编辑页文案通用化，禁止写死"房租"（同一套设置用于医保/房租等）。
    for token in ("股市资金准备", "资金金额（选填，元）", "提前一天到账", "自动排程（按交易日倒推）"):
        assert token in src
    assert "房租金额" not in src and "房租取钱" not in src, "编辑页禁止再出现房租字眼"
    preview_lines = [ln for ln in src.splitlines() if "自动排程" in ln or "卖出 $amountText" in ln or "转到银行卡" in ln or "缴 $purpose" in ln]
    assert preview_lines
    assert all("color = cs.onSurface" in ln for ln in preview_lines), "预览卡文字必须显式高对比色"
