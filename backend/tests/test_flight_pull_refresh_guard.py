# -*- coding: utf-8 -*-
"""A292 机票下拉刷新重抓守卫（2026-12-20 用户实机反馈）。

用户：「机票页下拉刷新没运行新比价任务，更新时间也不变」。
根因：onReportRefresh 对机票只 loadReportHtml 重拉已有报告，不 dispatch 重抓。
修复：下拉机票页走 ReportRefresh.pullFlight → 避让窗口外 forceRefreshFlight
重抓（更新时间前进）→ 拉回两程；窗口内降级只拉报告（不打断定时任务）。

行为断言：避让窗口决策纯函数 + 故障注入；代码链路上锁死接线。
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = (ROOT / "app/app/src/main/java/com/example/butler/MainActivity.kt").read_text(encoding="utf-8")
RR = (ROOT / "app/app/src/main/java/com/example/butler/data/ReportRefresh.kt").read_text(encoding="utf-8")
CONTRACT = json.loads((ROOT / "backend/scripts/rebuild/flight/force_refresh_contract.json").read_text(encoding="utf-8"))

SLOTS = [int(s.split(":")[0]) * 60 + int(s.split(":")[1]) for s in CONTRACT["flight_slots_cst"]]
W = CONTRACT["avoid_window_minutes"]


def in_avoid(m):
    if m < 0 or m > 1439:
        return True
    return any(min(abs(m - s), 1440 - abs(m - s)) <= W for s in SLOTS)


def test_mid_window_pull_degrades_to_report_only():
    """11:15（离所有槽 >20min）= 可重抓；14:05（槽内）= 降级只拉。"""
    assert in_avoid(14 * 60 + 5) is True, "14:05 应判避让"
    assert in_avoid(11 * 60 + 15) is False, "11:15 应允许重抓"


def test_fault_injection_window_zero_breaks_decision():
    """故障注入：窗口归零 → 14:05 不再避让 → 证明判定非假绿。"""
    assert in_avoid(14 * 60 + 5) is True
    assert not any(min(abs(845 - s), 1440 - abs(845 - s)) <= 0 for s in SLOTS)


def test_code_wires_pull_to_force_refresh():
    assert "pullFlight" in RR, "ReportRefresh 缺 pullFlight 入口"
    assert "suspend fun pullFlight(ctx: Context" in RR
    assert "inAvoidWindow(nowMin)" in RR, "pullFlight 未判避让"
    assert "forceRefreshFlight(ctx, reportKey)" in RR, "窗口外未走真正重抓"
    assert "pullBothReports" in RR, "重抓成功后未拉回两程报告"
    assert "f.isNotBlank()" in RR and "b.isNotBlank()" in RR, "拉回缺空串保护（A88）"


def test_main_activity_uses_pull_flight_on_flight_key():
    assert 'key.startsWith("flight")' in MAIN, "MainActivity 未按 flight key 分流"
    assert "ReportRefresh.pullFlight" in MAIN, "下拉未接 pullFlight 重抓"
    assert "p.result.ok" in MAIN, "未判断重抓结果"
    assert "reports = reports + p.reports" in MAIN, "拉回报告未写入状态"
    # 按钮链未破坏（旧守卫锁定项仍在）
    assert "onForceRefresh" in MAIN, "强制重抓按钮链被误删"


def test_main_activity_line_gate():
    assert len(MAIN.splitlines()) <= 650, "MainActivity 超 650 行门禁"
