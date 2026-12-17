"""股市资金卖出提醒必须落交易日（2026-11-28 周六卖出悖论守卫）。

事故：用户房租提醒设每月1号 14:00 + 资金准备 + 提前一天到账，排程应为
11/27(五)卖 → 11/30(一)转 → 12/1(二)缴。但 11/28(六) 11:00 弹出"今天卖出"。
根因：LocalReminder.fundTriggers 的时刻已过兜底 `while (n <= now) n += 一天`
只加自然日，且 fundPlan(includeToday=false) 在同一缴租周期内 sell 不变 →
卖出从 11/27 逐日加到 11/28(六)。

修法：逐月找缴租周期 + TradingCalendar.fundPlan 重算真实交易日，sell/transfer
必落交易日且严格晚于 now。本机无 Android SDK，用静态守卫 + Python 复刻算法双把关。
"""
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def _read(rel: str) -> str:
    p = APP_SRC / rel
    assert p.exists(), f"缺少文件: {p}"
    return p.read_text(encoding="utf-8")


def test_fund_triggers_no_naive_day_bump():
    """禁止旧兜底：简单逐日加会把卖出推到周末。"""
    src = _read("notify/LocalReminder.kt")
    assert "while (n <= now.timeInMillis) n += dayMs" not in src, (
        "fundTriggers 仍有简单逐日加兜底，卖出会落到周末（2026-11-28 悖论复发）"
    )
    assert "val dayMs = 24L * 3600 * 1000" not in src, "旧的 dayMs 逐日兜底残留"


def test_fund_triggers_recompute_by_cycle():
    """新实现必须逐月找缴租周期 + 用 TradingCalendar.fundPlan 重算。"""
    src = _read("notify/LocalReminder.kt")
    for token in (
        "for (attempt in 0 until 14) {",           # 逐月找周期
        "ReminderSchedule.nextOccurrence(task, cursor",  # 从游标找下个缴租日
        "TradingCalendar.fundPlan(",                # 交易日重算
        "transferOnRentDay = !task.isFundEarly",    # 提前一天到账口径不变
        "if (t > now.timeInMillis) result[spec.kind] = t",  # 严格晚于 now
    ):
        assert token in src, f"fundTriggers 缺交易日重算要素: {token}"


# ---- Python 复刻 TradingCalendar（与 Kotlin 同口径）----
CLOSED_2026 = {
    "01-01", "01-02", "02-16", "02-17", "02-18", "02-19", "02-20", "02-23",
    "04-06", "05-01", "05-04", "05-05", "06-19", "09-25",
    "10-01", "10-02", "10-05", "10-06", "10-07",
}
ALWAYS_CLOSED = {"01-01", "05-01", "10-01", "10-02", "10-03"}


def is_trading_day(d: date) -> bool:
    if d.weekday() >= 5:  # 5=Sat, 6=Sun
        return False
    key = f"{d.month:02d}-{d.day:02d}"
    closed = CLOSED_2026 if d.year == 2026 else ALWAYS_CLOSED
    return key not in closed


def prev_trading_day(d: date) -> date:
    cur = d
    for _ in range(40):
        cur -= timedelta(days=1)
        if is_trading_day(cur):
            return cur
    raise AssertionError("no trading day in 40 days")


def fund_plan(rent: date, transfer_on_rent_day: bool):
    transfer = rent if (transfer_on_rent_day and is_trading_day(rent)) else prev_trading_day(rent)
    sell = prev_trading_day(transfer)
    return sell, transfer, rent


def next_monthly_day(now: date, day: int, include_today: bool) -> date:
    effective = min(day, [31, 28 if now.year % 4 else 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][now.month - 1])
    if include_today and effective == now.day:
        return now
    if effective > now.day:
        return date(now.year, now.month, effective)
    y, m = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
    return date(y, m, min(day, [31, 28 if y % 4 else 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]))


def fund_triggers(now: date, day: int = 1, is_fund_early: bool = True):
    """复刻新 fundTriggers：返回 sell/transfer/rent 三个日期（都 > now）。"""
    result = {}
    cursor = now
    for attempt in range(14):
        if len(result) == 3:
            break
        rent = next_monthly_day(cursor, day, include_today=(attempt == 0))
        sell, transfer, r = fund_plan(rent, transfer_on_rent_day=not is_fund_early)
        for kind, d in (("sell", sell), ("transfer", transfer), ("rent", r)):
            if kind not in result and d > now:
                result[kind] = d
        cursor = rent + timedelta(days=1)
    return result


def test_saturday_sell_paradox_fixed():
    """核心场景：11/27 卖出触发后重排 / 11/28 周六查看，卖出都不得落周末。"""
    for now in (date(2026, 11, 27), date(2026, 11, 28)):
        r = fund_triggers(now)
        assert "sell" in r, f"{now} 未算出卖出日"
        assert r["sell"].weekday() < 5, f"{now} 卖出日仍落周末: {r['sell']}"
        assert is_trading_day(r["sell"]), f"{now} 卖出日非交易日: {r['sell']}"
        assert r["sell"] > now, f"{now} 卖出日没排到未来"
        assert "transfer" in r and is_trading_day(r["transfer"]), f"{now} 转出日非交易日: {r.get('transfer')}"


def test_old_algorithm_reproduces_bug():
    """对照组：旧算法（逐日加）确实把卖出推到周六，证明守卫抓住的是真 bug。"""
    now = date(2026, 11, 27)
    old_sell_next = date(2026, 11, 27)  # fundPlan(includeToday=false) 同周期 sell 不变
    n = old_sell_next
    while n <= now:
        n += timedelta(days=1)
    assert n == date(2026, 11, 28) and n.weekday() == 5, "旧算法应复现周六卖出"
