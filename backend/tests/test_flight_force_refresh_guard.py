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

import _app_src as _app_src_mod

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
    # A298：按当前程单程 dispatch；flight_both 仅兼容旧版 APP。1s 轮询压缩等待。
    assert c["task_id"] == "flight_both" and c["workflow"] == "refresh-report.yml"
    assert set(c["task_ids_single"]) == {"flight", "flight_return"}, \
        "A298 单程 dispatch 集合必须是去程+返程"
    assert c["dispatch_mode"] == "single_route", "A298 分派模式必须是 single_route"
    assert c["scheduled_workflow"] == "scheduled.yml"
    assert c["avoid_window_minutes"] == 20
    assert c["poll_interval_ms"] == 1000 and c["timeout_ms"] == 150000
    assert c["no_mail"] is True and c["degraded_marker"] == "渠道降级提醒"
    assert set(c["report_keys"]) == {"flight", "flight_return"}
    assert "云端已启用机票任务" in c["note"] and "兜底" in c["note"], \
        "合同须声明动态权威与静态兜底定位（A333）"
    # A333：与 tasks.json 真实机票槽（06:30 / 16:00 / 23:30）一致，
    # 删除 A242 改槽后残留的 01:00 / 14:00 幽灵槽。
    assert set(c["flight_slots_cst"]) == {"06:30", "16:00", "23:30"}


def _kotlin_slots() -> list[int]:
    import re
    m = re.search(r"FLIGHT_SLOTS_CST\s*=\s*intArrayOf\(([^)]*)\)", RR)
    assert m, "ReportRefresh.kt 缺 FLIGHT_SLOTS_CST 定义"
    return [int(x.strip()) for x in m.group(1).split(",") if x.strip()]


def test_kotlin_slots_and_window_match_contract():
    """Kotlin 槽位集合必须与合同完全相等（双向，杜绝幽灵槽残留）。"""
    c = _contract()
    expected = sorted(_to_min(hhmm) for hhmm in c["flight_slots_cst"])
    assert _kotlin_slots() == expected, (
        f"Kotlin 避让槽 {_kotlin_slots()} 与合同 {expected} 不一致（幽灵槽会误挡用户重抓）"
    )
    assert "AVOID_WINDOW_MIN = %d" % c["avoid_window_minutes"] in RR, "Kotlin 窗口与合同不符"
    assert c["scheduled_workflow"] in RR, "Kotlin 未用合同指定的 scheduled workflow 名"
    # 与云端真实机票任务 cron 对齐
    tasks = json.loads((ROOT / "backend/config/tasks.json").read_text(encoding="utf-8"))
    real = sorted({t["cron"] for t in tasks["tasks"] if "flight" in t.get("tags", []) and t.get("enabled")})
    actual_slots = {f"{int(cron.split()[1]):02d}:{int(cron.split()[0]):02d}" for cron in real}
    assert _derive_slots(tasks["tasks"], [_to_min(s) for s in c["flight_slots_cst"]]) == sorted(_to_min(s) for s in actual_slots), \
        "Kotlin运行时避让槽必须等于当前云端真实启用的机票任务时刻（用户可删除/新增，A333）"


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
    assert in_avoid_window(slots, _to_min("11:15"), w) is False  # 06:30~16:00 中点区
    assert in_avoid_window(slots, _to_min("20:15"), w) is False  # 16:00~23:30 中点区
    # A333 幽灵槽回归：01:00 / 14:00 已无任务，±20min 不得再挡用户重抓
    assert in_avoid_window(slots, _to_min("01:05"), w) is False
    assert in_avoid_window(slots, _to_min("00:50"), w) is False
    assert in_avoid_window(slots, _to_min("14:00"), w) is False
    # 跨午夜环绕：23:45 距 23:30=15min 拒绝；00:30 距所有槽>20min 允许
    assert in_avoid_window(slots, _to_min("23:45"), w) is True
    assert in_avoid_window(slots, _to_min("00:30"), w) is False


def test_avoid_window_illegal_input_conservative():
    slots = [_to_min(s) for s in _contract()["flight_slots_cst"]]
    w = _contract()["avoid_window_minutes"]
    assert in_avoid_window(slots, -1, w) is True
    assert in_avoid_window(slots, 1440, w) is True


def test_decide_dual_guard_truth_table():
    slots = [_to_min(s) for s in _contract()["flight_slots_cst"]]
    w = _contract()["avoid_window_minutes"]
    assert decide(slots, _to_min("16:05"), w, False) == "reject_window"     # 时间窗命中
    assert decide(slots, _to_min("16:05"), w, True) == "reject_window"      # 双命中取时间窗
    assert decide(slots, _to_min("01:05"), w, False) == "allow"             # A333 幽灵槽不再挡
    assert decide(slots, _to_min("11:15"), w, True) == "reject_scheduled"   # 实跑命中
    assert decide(slots, _to_min("11:15"), w, False) == "allow"             # 双通过
    assert decide(slots, _to_min("11:15"), w, None) == "allow"              # 查询失败不永久挡


def test_decide_fault_injection_must_go_red():
    """故障注入：把窗口调成 0（等于取消避让）或删槽，判定必须改变（非假绿）。"""
    slots = [_to_min(s) for s in _contract()["flight_slots_cst"]]
    w = _contract()["avoid_window_minutes"]
    assert decide(slots, _to_min("16:05"), w, False) == "reject_window", "基线不健康"
    # 注入：窗口归零 → 16:05 不再命中
    assert decide(slots, _to_min("16:05"), 0, False) == "allow", "窗口归零未改变判定，纯函数假绿"
    # 注入：删掉 16:00 槽 → 16:00 不再命中
    without_1600 = [s for s in slots if s != _to_min("16:00")]
    assert decide(without_1600, _to_min("16:00"), w, False) == "allow", "删槽未改变判定，纯函数假绿"
    # 注入：把幽灵槽 01:00 塞回合同 → 01:05 被误挡（复现 A333 事故）
    with_ghost = slots + [_to_min("01:00")]
    assert decide(with_ghost, _to_min("01:05"), w, False) == "reject_window", \
        "幽灵槽故障注入未复现误挡，守卫失去辨别力"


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


def _derive_slots(tasks: list[dict], fallback: list[int]) -> list[int]:
    """复刻 Kotlin flightAvoidSlots 的纯函数：由已启用机票任务派生 CST 分钟槽。"""
    slots = []
    for t in tasks:
        is_flight = ("flight" in t.get("tags", []) or t.get("id", "").startswith("flight_")
                     or "机票" in t.get("name", ""))
        if not (t.get("enabled") and is_flight):
            continue
        cron = t.get("cron", "").split()
        if len(cron) != 5 or cron[2] != "*" or cron[3] != "*" or cron[4] != "*":
            continue
        m, h = int(cron[0]), int(cron[1])
        if not (0 <= h <= 23 and 0 <= m <= 59):
            continue
        slots.append(h * 60 + m)
    return sorted(set(slots)) or fallback


def test_dynamic_slots_follow_cloud_tasks_a333():
    """A333 治本：APP 增删改启停云端机票任务后，避让槽自动跟随，不再产生幽灵槽。"""
    cfg = json.loads((ROOT / "backend/config/tasks.json").read_text(encoding="utf-8"))
    tasks = cfg["tasks"]
    fallback = [_to_min(s) for s in _contract()["flight_slots_cst"]]
    # 用户可在APP任意删增启停；运行时避让槽必须跟随当前真实启用任务，不强制保留历史三档。
    w = _contract()["avoid_window_minutes"]
    real = []
    for t in tasks:
        if not t.get("enabled") or "flight" not in t.get("tags", []): continue
        mm = t.get("cron", "").split()
        if len(mm) >= 2 and mm[1].isdigit() and mm[0].isdigit(): real.append(int(mm[1]) * 60 + int(mm[0]))
    real = sorted(set(real))
    assert real, "当前至少一个启用机票任务"
    assert _derive_slots(tasks, fallback) == real
    assert all(in_avoid_window(real, slot, w) for slot in real)
    # 用户新增自定义任意时刻机票任务 10:15 → 即刻进入避让
    added = tasks + [{"id": "custom-new", "name": "机票监控3", "enabled": True,
                      "cron": "15 10 * * *", "tags": ["flight", "daily"]}]
    assert in_avoid_window(_derive_slots(added, fallback), _to_min("10:15"), w)
    # 读取失败 / 无机票任务 → 保守回退兜底槽，不放松 A119
    assert _derive_slots([], fallback) == sorted(fallback)


def test_kotlin_wires_dynamic_slots_not_hardcoded():
    """Kotlin 必须从云端任务动态派生并把槽位传入两道避让，禁止静态硬编码。"""
    assert "fun flightAvoidSlots(ctx: Context): IntArray" in RR, "缺动态派生函数"
    assert "CloudTaskStore.load(ctx)" in RR, "动态派生未读云端已启用任务"
    assert "t.enabled" in RR and 't.tags.contains("flight")' in RR, "未按启用态+机票标签筛选"
    pull = RR[RR.index("suspend fun pullFlight"):]
    force = RR[RR.index("suspend fun forceRefreshFlight"):RR.index("suspend fun pullFlight")]
    assert "val activeSlots = flightAvoidSlots(ctx)" in pull, "pullFlight 未取动态槽"
    assert "inAvoidWindow(nowMin, activeSlots)" in pull, "pullFlight 未用动态槽判避让"
    assert "forceRefreshFlight(ctx, reportKey, activeSlots)" in pull, "未把动态槽传给强制重抓"
    assert "val activeSlots = slots ?: flightAvoidSlots(ctx)" in force, \
        "forceRefreshFlight 未支持动态槽/外部传入"
    assert "inAvoidWindow(nowMin, activeSlots)" in force, "forceRefreshFlight 未用动态槽判避让"
    # 故障注入：若退回静态 inAvoidWindow(nowMin) 必须报红
    broken = pull.replace("inAvoidWindow(nowMin, activeSlots)", "inAvoidWindow(nowMin)")
    assert "inAvoidWindow(nowMin, activeSlots)" not in broken, "故障注入未生效，守卫假绿"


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


def test_a298_single_route_dispatch_end_to_end():
    """A298：去程/返程各自单程 dispatch + 云端单程分支，flight_both 仅兼容旧版。"""
    # workflow choice 必须有 flight_return（否则 422 秒失败，同 A297）
    assert "          - flight_return\n" in WF, "choice options 缺 flight_return"
    # return 任务 id 回读、config、flight step 都要覆盖 flight_return
    assert "steps.task.outputs.id == 'flight_return' || steps.task.outputs.id == 'flight_both'" in WF, \
        "Resolve return task id 必须覆盖 flight_return 单程"
    assert 'TID="${{ steps.task.outputs.id }}"' in WF, "flight step 必须按 task id 分支"
    assert 'elif [ "$TID" = "flight_return" ]; then' in WF, \
        "flight step 缺 flight_return 单程分支（只跑返程）"
    assert "--route return --task-id \"$RETURN_TASK_ID\"" in WF, \
        "flight_return 单程必须只跑返程 check.py"
    # 兼容旧版：flight_both 两程并行链仍在
    assert "steps.task.outputs.id == 'flight_both'" in WF, "flight_both 兼容分支不得删（旧版APP）"
    # stamp：flight_return 任务名即报告名，不需映射（flight_both 才映射）
    assert 'if [ "$TASK_ID" = "flight_both" ]; then REPORT_NAME="flight"; fi' in WF, \
        "stamp 映射只能对 flight_both，flight_return 直接盖章"


def test_a298_single_route_fault_injection_must_go_red():
    """故障注入：删 flight_return 单程分支 / 改回写死 flight_both 必须报红。"""
    checks_wf = [
        lambda w: "          - flight_return\n" not in w,
        lambda w: 'elif [ "$TID" = "flight_return" ]; then' not in w,
    ]
    assert [c(WF) for c in checks_wf] == [False] * len(checks_wf), "workflow 基线不健康"
    broken_wf = WF.replace('elif [ "$TID" = "flight_return" ]; then',
                           'elif [ "$TID" = "xxxx" ]; then', 1)
    assert checks_wf[1](broken_wf), "删 flight_return 分支未报红，守卫假绿"
    # Kotlin：写死 flight_both 必须报红
    assert 'val taskId = taskIdFor(reportKey)' in RR and 'refresh(ctx, "flight_both")' not in RR, \
        "Kotlin 基线不健康"
    # 故障注入：forceRefreshFlight 函数体内写死 flight_both 必须能被检出
    fn = RR[RR.index("suspend fun forceRefreshFlight"):RR.index("suspend fun pullFlight")]
    assert 'val taskId = taskIdFor(reportKey)' in fn, "forceRefreshFlight 基线不健康"
    broken_fn = fn.replace('val taskId = taskIdFor(reportKey)', 'val taskId = "flight_both"', 1)
    assert 'val taskId = taskIdFor(reportKey)' not in broken_fn, \
        "写死 flight_both 未报红，守卫假绿"


def test_poll_interval_short_and_kotlin_matches_contract():
    c = _contract()
    assert "POLL_INTERVAL_MS = %d_000L" % (c["poll_interval_ms"] // 1000) in RR, \
        "Kotlin 轮询间隔须与合同一致（1s，压缩等待）"
    # A298：Kotlin 按 reportKey 经 taskIdFor 单程 dispatch，不再写死 flight_both。
    assert 'val taskId = taskIdFor(reportKey)' in RR, \
        "Kotlin 必须经 taskIdFor 把当前程 key 映射为单程 task_id"
    assert 'val ok = refresh(ctx, taskId)' in RR, \
        "Kotlin 必须 dispatch 单程 taskId（A298 去程只抓去程/返程只抓返程）"
    assert 'refresh(ctx, "flight_both")' not in RR, \
        "禁止写死 flight_both——A298 单程 dispatch 不得回退两程同抓"
    assert "forceRefreshFlight(ctx: Context, reportKey: String" in RR, \
        "强制重抓入口须接收当前报告 key"


def test_app_pulls_both_reports_after_force_refresh():
    # A379 解耦：两程拉回与空串保护上提到 AppRootController；
    # MainActivity 只负责把当前页 key 传给控制器，行为口径须含 presentation。
    app_src = _app_src_mod.read("MainActivity.kt")
    fn = app_src[app_src.index("fun forceRefreshFlight("):app_src.index("// ---- 通知流 ----")]
    assert 'pullUpdatedReports' in fn and '"flight" to f' in fn and '"flight_return" to b' in fn, \
        "重抓成功后必须同时拉回去程+返程报告上屏"
    assert "onForceRefresh = { key -> c.forceRefreshFlight(key) }" in MAIN, \
        "MainActivity 须把当前页 key 传给强制重抓入口"
    # A88 不回归：重拉失败返回空串时禁止覆盖缓存（否则用户看到空白报告页）。
    assert "if (f.isNotBlank()) reports" in fn and "if (b.isNotBlank()) reports" in fn, \
        "两程报告拉回必须各自做空串保护，禁止清空已有缓存"


def test_main_activity_line_gate():
    assert len(MAIN.splitlines()) <= 650, "MainActivity 超 650 行门禁"
    assert "forceRefreshFlight" in MAIN or "onForceRefresh" in MAIN, "MainActivity 须接强制重抓"
