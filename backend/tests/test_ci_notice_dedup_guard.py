# -*- coding: utf-8 -*-
"""A117 守卫（2026-12-04 23:34 用户截图双弹）。

根因：原生 cron 延迟触发 + 准点通道准点触发，两个 Actions run 并行，
各自 checkout、各自写通知，_slot_done 读的 runs jsonl 因 commit 时序差
看不到对方 → 同内容通知弹两次（23:31:34 / 23:33:40 逐字雷同；
11-30 14:00 也发生过，通病影响所有任务）。

修法：ci_commit_results 在所有写入方最后收敛点做内容级去重。
守卫用真实纯函数验证，含故障注入（关掉去重窗口必须红）。
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

_spec = importlib.util.spec_from_file_location(
    "ci_commit_results", ROOT / "tools" / "ci_commit_results.py")
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def _n(ts, task="flight_hit", title="【机票低价】12-16 ¥940", body="首选 12-16 含税¥940", ident="x"):
    return {"id": ident, "created_at": ts, "task_id": task,
            "title": title, "body": body, "consumed": False}


def test_dedup_collapses_parallel_run_duplicate():
    """今天事故：相隔 2 分钟的同内容双弹 → 只留最早一条。"""
    a = _n("2026-12-04T23:31:34+08:00", ident="flight-hit-20261204233134")
    b = _n("2026-12-04T23:33:40+08:00", ident="flight-hit-20261204233340")
    kept, dropped = mod.dedup_notices([a, b])
    assert len(kept) == 1 and dropped == 1, (kept, dropped)
    assert kept[0]["id"] == a["id"], "必须保留先落库那条，后到的重复丢弃"


def test_dedup_keeps_a113_each_slot_notices():
    """A113 每档必弹：三个档位标题/正文不同，不得被误删。"""
    rows = [
        _n("2026-12-04T14:01:00+08:00", title="【14:00档】机票比价 无新低", body="14点档复核",
           ident="a"),
        _n("2026-12-04T23:31:00+08:00", title="【23:30档·复核】机票比价 无新低", body="23点档复核",
           ident="b"),
        _n("2026-12-05T01:02:00+08:00", title="【01:00档·复核】机票比价 无新低", body="1点档复核",
           ident="c"),
    ]
    kept, dropped = mod.dedup_notices(rows)
    assert len(kept) == 3 and dropped == 0, (kept, dropped)


def test_dedup_keeps_daily_same_title_across_days():
    """天气/ETF 每日同标题，间隔 24h，不得被误删。"""
    rows = [
        _n("2026-12-03T08:31:25+08:00", task="weather_daily",
           title="天气日报已生成", body="天气日报已生成", ident="w3"),
        _n("2026-12-04T08:31:49+08:00", task="weather_daily",
           title="天气日报已生成", body="天气日报已生成", ident="w4"),
    ]
    kept, dropped = mod.dedup_notices(rows)
    assert len(kept) == 2 and dropped == 0, (kept, dropped)


def test_dedup_different_body_not_collapsed():
    """同标题但正文变化（价格更新）属实质变化，不得误删。"""
    rows = [
        _n("2026-12-04T23:31:34+08:00", body="最低¥940", ident="v1"),
        _n("2026-12-04T23:33:40+08:00", body="最低¥900", ident="v2"),
    ]
    kept, dropped = mod.dedup_notices(rows)
    assert len(kept) == 2 and dropped == 0, (kept, dropped)


def test_dedup_bad_timestamp_never_drops():
    """无 created_at 的脏数据各自保留——绝不因解析失败误删通知。"""
    rows = [_n("", ident="bad1"), _n("", ident="bad2")]
    kept, dropped = mod.dedup_notices(rows)
    assert len(kept) == 2 and dropped == 0, (kept, dropped)


def test_fault_injection_window_zero_lets_duplicate_through():
    """故障注入：去重窗口设为 0 → 双弹重现，证明守卫不是假绿。"""
    a = _n("2026-12-04T23:31:34+08:00", ident="a")
    b = _n("2026-12-04T23:33:40+08:00", ident="b")
    kept, dropped = mod.dedup_notices([a, b], window_sec=0)
    assert len(kept) == 2 and dropped == 0, "关掉去重窗口后双弹必须重现"


def test_merge_calls_dedup():
    """合并路径确实调用了去重（而非只定义了函数没接上）。"""
    src = (ROOT / "tools" / "ci_commit_results.py").read_text(encoding="utf-8")
    assert "merged, dropped = dedup_notices(merged)" in src, \
        "cloud_notices 合并路径未接入去重，函数成了摆设"
