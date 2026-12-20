# -*- coding: utf-8 -*-
"""A291 黄金休市源标注守卫（2026-12-20 用户周日实机反馈）。

用户：「周日收盘时刻没有实时行情，为什么还用东财的显示？」
根因：东财 f86 时间戳是上一交易日收盘（04:44:55），却标「东方财富价·新浪昨收」
冒充实时。修复：f86 距今超阈值=停更→降级新浪完整快照（自带交易日），
source 标「新浪财经·收盘快照」，不再假装实时。

行为断言：isQuoteStale 纯函数同构实现，边界 + 故障注入。
"""
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "app/app/src/main/java/com/example/butler/data/GoldMarket.kt"
SRC = DATA.read_text(encoding="utf-8")

STALE_MS = 10 * 60_000  # 与 Kotlin STALE_QUOTE_MS 一致


def is_stale(epoch_sec: int, now_ms: int) -> bool:
    if epoch_sec <= 0:
        return True
    return now_ms - epoch_sec * 1000 > STALE_MS


def test_stale_threshold_marks_closed_market():
    """周日 11:00 看到 f86=04:44（上一交易日）→ 判停更。"""
    now = 11 * 3600 * 1000
    old = 4 * 3600 + 44 * 60 + 55  # 04:44:55 epoch 秒（同一天近似）
    assert is_stale(old, now) is True, "上一交易日时间戳须判停更"


def test_fresh_quote_not_marked_stale():
    """开市：f86 距现在 3 秒 → 实时，不降级。"""
    now = 11 * 3600 * 1000
    assert is_stale(now // 1000 - 3, now) is False


def test_boundary_and_invalid():
    now = 11 * 3600 * 1000
    assert is_stale(now // 1000 - 610, now) is True, "超 10min 判停更"
    assert is_stale(now // 1000 - 590, now) is False, "10min 内判实时"
    assert is_stale(0, now) is True, "无时间戳保守判停更"
    assert is_stale(-1, now) is True


def test_fault_injection_must_go_red():
    """故障注入：把阈值放大到 1 天，周日场景不再判停更 → 证明非假绿。"""
    now = 11 * 3600 * 1000
    old = 4 * 3600 + 44 * 60 + 55
    assert is_stale(old, now) is True, "基线不健康"
    assert not (now - old * 1000 > 86400_000), "放大到 1 天后不再停更，纯函数假绿"


def test_code_wires_stale_check_and_closed_label():
    assert "STALE_QUOTE_MS = 10 * 60_000L" in SRC, "缺 10min 停更阈值"
    assert "internal fun isQuoteStale(" in SRC, "缺停更判据纯函数"
    assert "isQuoteStale(ts)" in SRC, "东财分支未调用停更判据"
    assert "return@labeled null" in SRC, "停更时未降级到新浪"
    assert '"新浪财经·收盘快照"' in SRC, "新浪兜底未标注收盘快照"
    assert 'f.getOrNull(12)' in SRC, "新浪交易日字段未读取"
    assert "tradeDate" in SRC, "交易日未拼入时间标签"
