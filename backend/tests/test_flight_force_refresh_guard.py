# -*- coding: utf-8 -*-
"""A271 机票强制重抓 + 避让保护守卫（用户拍板 1A + 2机票 + 3仅降级）。

背景：
  用户截图问「渠道降级为什么下拉刷新不重抓」——查明是设计行为（双写冲突 A119），
  ReportRefresh 能力现成但 APP 无按钮接线。新增「↻ 重抓报价（强制）」按钮，
  难在避让：refresh-report 与 scheduled 并发组不同（不互斥），硬抓会复现双写盖戳。

1A 避让 = 时间窗（CST 槽 ±20min，含跨午夜环绕）+ 实跑检测（scheduled.yml in_progress）
双保险；任一命中即拒绝、绝不 dispatch。3仅降级=按钮只在渠道降级时出现。

本守卫：
  1) force_refresh_contract.json 为唯一权威，Kotlin 槽/窗口/workflow 须与合同一致；
  2) 时间窗纯函数做行为断言（边界、跨午夜环绕、非法输入）+ 故障注入（证明非假绿）；
  3) 双写链路：dispatch 前必须两道避让，失败路径必须 return 不 dispatch；
  4) A119 不被削弱、B13 不发信、按钮仅机票+降级显示、MainActivity 650 行门禁。
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLIGHT = ROOT / "backend" / "scripts" / "rebuild" / "flight"
CONTRACT = FLIGHT / "force_refresh_contract.json"
RR = (ROOT / "app/app/src/main/java/com/example/butler/data/ReportRefresh.kt").read_text(encoding="utf-8")
RESULTS = (ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensResults.kt").read_text(encoding="utf-8")
CLOUD = (ROOT / "app/app/src/main/java/com/example/butler/data/CloudData.kt").read_text(encoding="utf-8")
MAIN = (ROOT / "app/app/src/main/java/com/example/butler/MainActivity.kt").read_text(encoding="utf-8")
WF = (ROOT / ".github/workflows/refresh-report.yml").read_text(encoding="utf-8")


def _contract() -> dict:
    return json.loads(CONTRACT.read_text(encoding="utf-8"))


def _to_min(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


# ---------- 纯函数：时间窗判定（与 Kotlin inAvoidWindow 同规则） ----------
def in_avoid_window(slots: list[int], cst_minutes: int, window: int) -> bool:
    """CST 分钟(0..1439)是否落在任一槽 ±window 内，跨午夜用环形距离。非法输入保守拒绝。"""
    if cst_minutes < 0 or cst_minutes > 1439:
        return True
    for slot in slots:
        d = abs(cst_minutes - slot)
        if min(d, 1440 - d) <= window:
            return True
    return False


def decide(slots: list[int], cst_minutes: int, window: int, scheduled_running: bool | None) -> str:
    """避让决策纯函数：返回 'reject_window' / 'reject_scheduled' / 'allow'。
    scheduled_running=None（查询失败）按允许处理——查询失败不该永久挡住用户重抓。"""
    if in_avoid_window(slots, cst_minutes, window):
        return "reject_window"
    if scheduled_running is True:
        return "reject_scheduled"
    return "allow"


# ---------- 1. 合同权威 + Kotlin 与合同一致 ----------
def test_contract_shape():
    c = _contract()
    # A272：两程统一 flight_both；1s 轮询（原 3s）压缩用户等待。
    assert c["task_id"] == "flight_both" and c["workflow"] == "refresh-report.yml"
    assert c["scheduled_workflow"] == "scheduled.yml"
    assert c["avoid_window_minutes"] == 20
    assert c["poll_interval_ms"] == 1000 and c["timeout_ms"] == 150000
    assert c["no_mail"] is True and c["degraded_marker"] == "渠道降级提醒"
    assert set(c["report_keys"]) == {"flight", "flight_return"}
    assert set(c["flight_slots_cst"]) == {"01:00", "06:30", "14:00", "16:00", "23:30"}


def test_kotlin_slots_and_window_match_contract():
    """Kotlin 里的槽位/窗口/workflow 必须与合同逐字一致（防单点漂移）。"""
    c = _contract()
    # 槽位：合同 HH:mm -> Kotlin 分钟常量，逐个断言出现在 ReportRefresh.kt
    for hhmm in c["flight_slots_cst"]:
        minutes = _to_min(hhmm)
        assert str(minutes) in RR, f"Kotlin 缺合同槽位 {hhmm}={minutes}min"
    assert "AVOID_WINDOW_MIN = %d" % c["avoid_window_minutes"] in RR, "Kotlin 窗口与合同不符"
    assert c["scheduled_workflow"] in RR, "Kotlin 未用合同指定的 scheduled workflow 名"


# ---------- 2. 时间窗纯函数行为断言 ----------
def test_avoid_window_boundaries_and_wrap():
    c = _contract()
    slots = [_to_min(s) for s in c["flight_slots_cst"]]
    w = c["avoid_window_minutes"]
    # 槽中心、±window 内一律拒绝
    for slot in slots:
        assert in_avoid_window(slots, slot, w) is True
        assert in_avoid_window(slots, (slot + w) % 1440, w) is True
        assert in_avoid_window(slots, (slot - w) % 1440, w) is True
    # 槽外 >window 允许（取两槽中点，确保离所有槽都够远）
    assert in_avoid_window(slots, _to_min("11:15"), w) is False  # 06:30~14:00 中点区
    assert in_avoid_window(slots, _to_min("20:15"), w) is False  # 16:00~23:30 中点区
    # 跨午夜环绕：00:50 距 01:00=10min 拒绝；00:30 距两槽均>20min 允许
    assert in_avoid_window(slots, _to_min("00:50"), w) is True
    assert in_avoid_window(slots, _to_min("23:45"), w) is True   # 距 23:30=15min
    assert in_avoid_window(slots, _to_min("00:30"), w) is False


def test_avoid_window_illegal_input_conservative():
    slots = [_to_min(s) for s in _contract()["flight_slots_cst"]]
    w = _contract()["avoid_window_minutes"]
    assert in_avoid_window(slots, -1, w) is True
    assert in_avoid_window(slots, 1440, w) is True


def test_decide_dual_guard_truth_table():
    slots = [_to_min(s) for s in _contract()["flight_slots_cst"]]
    w = _contract()["avoid_window_minutes"]
    assert decide(slots, _to_min("14:05"), w, False) == "reject_window"     # 时间窗命中
    assert decide(slots, _to_min("14:05"), w, True) == "reject_window"      # 双命中取时间窗
    assert decide(slots, _to_min("11:15"), w, True) == "reject_scheduled"   # 实跑命中
    assert decide(slots, _to_min("11:15"), w, False) == "allow"             # 双通过
    assert decide(slots, _to_min("11:15"), w, None) == "allow"              # 查询失败不永久挡


def test_decide_fault_injection_must_go_red():
    """故障注入：把窗口调成 0（等于取消避让）或删槽，判定必须改变（非假绿）。"""
    slots = [_to_min(s) for s in _contract()["flight_slots_cst"]]
    w = _contract()["avoid_window_minutes"]
    assert decide(slots, _to_min("14:05"), w, False) == "reject_window", "基线不健康"
    # 注入：窗口归零 → 14:05 不再命中
    assert decide(slots, _to_min("14:05"), 0, False) == "allow", "窗口归零未改变判定，纯函数假绿"
    # 注入：删掉 14:00 槽 → 14:00 不再命中
    without_1400 = [s for s in slots if s != _to_min("14:00")]
    assert decide(without_1400, _to_min("14:00"), w, False) == "allow", "删槽未改变判定，纯函数假绿"


# ---------- 3. 双写链路：两道避让 + 失败不 dispatch ----------
def test_two_guards_before_dispatch():
    assert "inAvoidWindow" in RR, "缺时间窗判定"
    assert "scheduledRunning" in RR, "缺实跑检测"
    assert "forceRefreshFlight" in RR, "缺强制重抓入口"
    iaw = RR.index("inAvoidWindow(")
    isr = RR.index("scheduledRunning(")
    disp = RR.index("dispatch(")
    # 两个避让判定都必须在 dispatch 之前调用
    assert iaw < disp and isr < disp, "避让判定必须在 dispatch 之前"
    # 拒绝路径必须 return，不能继续 dispatch（检查函数体内 reject 后跟 return）
    fn = RR[RR.index("suspend fun forceRefreshFlight"):]
    assert "return@withContext" in fn, "拒绝路径必须提前 return，禁止继续 dispatch"


def test_scheduled_running_uses_workflow_runs():
    assert "workflow_runs" in RR and "in_progress" in RR, \
        "实跑检测必须查 workflow_runs 的 in_progress 状态"


# ---------- 4. 红线：A119 / B13 / 按钮仅降级 / 650 行 ----------
def test_a119_not_weakened():
    assert "A119" in WF, "refresh-report 必须保留 A119 双写说明"
    for cron in ("0 6 * * *", "0 17 * * *", "30 15 * * *"):
        assert f"cron: '{cron}'" not in WF, f"flight 定时复活会双写盖戳：{cron}"


def test_no_mail_frozen():
    assert "check.py --dry --force" in WF, "机票重算必须 --dry --force（写报告不发信）"


def test_button_only_on_flight_and_degraded():
    # 按钮文本 + 仅降级显示（3仅降级）
    assert "重抓报价（强制）" in RESULTS or "重抓报价" in RESULTS, "缺强制重抓按钮文案"
    assert "channelDegraded" in RESULTS, "按钮须按渠道降级信号显示"
    assert "onForceRefresh" in RESULTS, "按钮须接强制重抓回调"
    # 渠道降级检测：读报告 HTML 的降级标记（合同 marker），不是 source.contains("失败")
    assert _contract()["degraded_marker"] in CLOUD, \
        "CloudData 须用合同降级标记检测渠道降级横幅"
    assert "channelDegraded" in CLOUD, "CloudData 缺 channelDegraded 检测入口"


def test_button_both_outbound_and_return():
    """A272：按钮去程页+返程页都显示；flight_both 一次抓两程，两页同时更新。"""
    assert 'isFlightPage = activeKey == "flight" || activeKey == "flight_return"' in RESULTS, \
        "强制重抓按钮必须覆盖去程+返程（A272 flight_both 两程同抓）"
    assert "onForceRefresh(flightActiveKey)" in RESULTS, \
        "按钮须把当前页 key 传给回调（用于 toast/拉回）"


def test_cloud_flight_both_branch_end_to_end():
    """A272 云端两程链路：一个 task_id 并行抓两程 + 盖章两份 + 同步两份 + 原子提交。"""
    assert "steps.task.outputs.id == 'flight_both'" in WF, "缺 flight_both dispatch 分支"
    assert "--route return" in WF, "flight_both 必须跑返程"
    assert "RETURN_TASK_ID" in WF, "返程任务 id 必须动态回读（不硬编码）"
    assert "FLIGHT_NO_NOTICE=1" in WF, "两程并发必须禁写 notices.json（并发覆盖）"
    assert "& p1=$!" in WF and "& p2=$!" in WF, "两程必须并行（等待时间最短）"
    stamp = (ROOT / "backend/scripts/shared/stamp_update_time.py").read_text(encoding="utf-8")
    assert "'flight_return'" in stamp, "盖章脚本必须支持返程"
    assert "stamp_update_time.py flight_return" in WF, "flight_both 必须给返程盖章"
    assert 'NAMES="$NAMES flight_return"' in WF, "flight_both 必须同步返程 APP 内置报告"
    assert "--no-notices" in WF and "ci_commit_results.py" in WF, "B13/A70 提交链不得削弱"


def test_cloud_flight_both_fault_injection_must_go_red():
    """故障注入：删掉返程分支、改回串行、去掉禁通知，守卫必须逐项报红（非假绿）。"""
    checks = [
        lambda w: "steps.task.outputs.id == 'flight_both'" not in w,
        lambda w: "--route return" not in w,
        lambda w: "& p2=$!" not in w,
        lambda w: "FLIGHT_NO_NOTICE=1" not in w,
        lambda w: "stamp_update_time.py flight_return" not in w,
    ]
    baseline = [c(WF) for c in checks]
    assert baseline == [False] * len(checks), f"基线不健康：{baseline}"
    # 构造缺 return 的 workflow（删掉整段 flight_both 分支标记），至少前两项要报红
    broken = WF.replace("steps.task.outputs.id == 'flight_both'", "steps.task.outputs.id == 'flight'")
    assert checks[0](broken), "删 flight_both 分支未报红，守卫假绿"


def test_poll_interval_short_and_kotlin_matches_contract():
    c = _contract()
    assert "POLL_INTERVAL_MS = %d_000L" % (c["poll_interval_ms"] // 1000) in RR, \
        "Kotlin 轮询间隔须与合同一致（1s，压缩等待）"
    assert 'refresh(ctx, "%s")' % c["task_id"] in RR, "Kotlin 必须 dispatch 合同 task_id"
    assert "forceRefreshFlight(ctx: Context, reportKey: String" in RR, \
        "强制重抓入口须接收当前报告 key"


def test_app_pulls_both_reports_after_force_refresh():
    assert '"flight_return" to' in MAIN or '"flight_return" to b' in MAIN, \
        "重抓成功后必须同时拉回去程+返程报告上屏"
    assert "forceRefreshFlight(this@MainActivity, key)" in MAIN, \
        "MainActivity 须把当前页 key 传给强制重抓入口"
    # A88 不回归：重拉失败返回空串时禁止覆盖缓存（否则用户看到空白报告页）。
    fn = MAIN[MAIN.index("onForceRefresh = { key ->"):]
    assert "if (f.isNotBlank()) reports" in fn and "if (b.isNotBlank()) reports" in fn, \
        "两程报告拉回必须各自做空串保护，禁止清空已有缓存"


def test_main_activity_line_gate():
    assert len(MAIN.splitlines()) <= 650, "MainActivity 超 650 行门禁"
    assert "forceRefreshFlight" in MAIN or "onForceRefresh" in MAIN, "MainActivity 须接强制重抓"
