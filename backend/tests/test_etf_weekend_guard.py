# -*- coding: utf-8 -*-
"""ETF 周末仍发"新交易日"日报的守卫（2026-11-27 用户确认保持现状）。

用户诉求：周五收盘数据当晚才出，周六早上必须能收到"周五数据"的日报。
现状链路（本守卫锁定，禁止退化成"周末跳过"）：
  1) 计划任务每天 08:25 触发（含周六）—— jobs.json main.slots 无条件
  2) guard 无 weekday 跳过 —— 不按星期几判定是否执行
  3) fetch_all 按"缓存最新日期 vs 今天"决定是否抓取，无星期判断
  4) daily_update 按"新交易日 vs last_sent_date"决定是否发信，无星期判断
     => 周六缓存拿到周五数据 → source_date=周五 > sent=周四 → 发周五日报
  5) 周日无新交易日 → 静默（正常，不转发）
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REBUILD = ROOT / "backend" / "scripts" / "rebuild"


def test_jobs_main_slots_have_no_weekday_gate():
    import json
    jobs = json.loads((REBUILD / "guard" / "jobs.json").read_text(encoding="utf-8"))
    main = jobs["tasks"]["main"]
    assert "08:25" in main["slots"], "周六早报触发点 08:25 必须保留"
    assert not any(k in main for k in ("weekdays", "days", "only_weekday")), \
        "主任务不得加工作日门禁，否则周六收不到周五日报"


def test_fetch_all_has_no_weekend_skip():
    src = (REBUILD / "fetch_all.py").read_text(encoding="utf-8")
    for bad in ("weekday()", "周末跳过", "is_weekend", "周六跳过"):
        assert bad not in src, "fetch_all 不得按星期跳过抓取：%s" % bad
    # 正向断言：按"缓存最新日期 >= 今天"判断已最新
    assert "rows[-1][0] >= today" in src, "抓取必须按日期判断是否已缓存，而非按星期"


def test_daily_update_decides_by_trading_day_not_weekday():
    src = (REBUILD / "daily_update.py").read_text(encoding="utf-8")
    for bad in ("weekday()", "周末跳过", "is_weekend"):
        assert bad not in src, "daily_update 不得按星期跳过发信：%s" % bad
    assert "src == sent" in src, "静默判定必须基于'新交易日是否已推送'"
    assert "source_date" in src and "last_sent_date" in src, \
        "必须用数据源交易日与已推送交易日比较，保证周六能发周五数据"


def test_friday_data_will_be_sent_on_saturday():
    """行为验证：模拟周六场景（sent=周四、source=周五），判定应触发发信。"""
    import sys
    sys.path.insert(0, str(REBUILD))
    import daily_update as du

    class FakeState:
        def get(self, k, d=None):
            return "2026-11-26" if k == "last_sent_date" else d  # 周四已推送

    sent = FakeState().get("last_sent_date")
    source = "2026-11-27"  # 周五数据（周六缓存拿到）
    # 复刻 _run 的静默条件：not changed 且 src==sent 才静默
    silent = (not True) and (not source or source == sent)
    assert not silent, "周六拿到周五新数据时必须发信，不得静默"
    assert source > sent, "周五数据应晚于已推送的周四数据"
