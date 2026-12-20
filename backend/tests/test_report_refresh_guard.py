# -*- coding: utf-8 -*-
"""锁定 2026-11-28 方案B：下拉刷新触发云端重算（非仅拉旧 HTML）。

红线：
- APP 端必须 dispatch refresh-report.yml + 轮询完成 + 重拉报告；
- 云端 workflow 全程不发信（B13 冻结发信链路）；
- 三个任务分别重算 weather/etf/flight，机票覆盖三航司数据源。
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
WF = (ROOT / ".github/workflows/refresh-report.yml").read_text(encoding="utf-8")
RR = (ROOT / "app/app/src/main/java/com/example/butler/data/ReportRefresh.kt").read_text(encoding="utf-8")


def test_workflow_dispatches_three_tasks():
    assert "workflow_dispatch" in WF, "必须支持手动 dispatch"
    for t in ("weather", "etf", "flight"):
        assert f"steps.task.outputs.id == '{t}'" in WF, f"workflow 缺 {t} 重算分支"
    # 2026-11-28 用户新方案：ETF 每天1次；A119 起机票不再由本 workflow 定时重建。
    # A124：ETF 重建由 08:40 提前到 08:25（UTC 00:25），只重建数据不弹通知。
    assert "schedule:" in WF, "缺定时任务触发"
    assert "Resolve task id" in WF, "schedule 必须按 cron 映射任务类型"
    for cron in ("25 0 * * *",):
        assert cron in WF, f"缺定时 cron {cron}（ETF 08:25 北京时间）"


FLIGHT_CRONS = ("0 6 * * *", "0 17 * * *", "30 15 * * *")


def _a119_check(wf: str) -> list[str]:
    """纯函数：返回 wf 中违反 A119 的 flight 定时列表（空=健康）。"""
    problems = []
    for cron in FLIGHT_CRONS:
        if f"cron: '{cron}'" in wf:
            problems.append(cron)
    return problems


def test_a119_no_flight_cron_in_refresh_workflow():
    """A119：flight.html 只准由 scheduled.yml 的 check.py 写戳。

    refresh-report.yml 原三条 flight schedule 与 scheduled.yml 双写同一份报告；
    GitHub 原生 cron 延迟（实测 01:00 槽拖到 01:56）会把详情页戳从 01:02 盖成 01:58。
    禁止再出现任何 flight 定时；dispatch 分支保留供 watchdog 陈旧补跑。
    """
    assert _a119_check(WF) == [], f"flight 定时复活会双写盖掉准点戳：{_a119_check(WF)}"
    assert "steps.task.outputs.id == 'flight'" in WF, \
        "flight dispatch 分支必须保留（watchdog 陈旧补跑入口）"
    assert "A119" in WF, "缺少 A119 双写说明，防后人误加回 flight 定时"


def test_a119_fault_injection_must_go_red():
    """故障注入：把三条 flight cron 塞回 schedule，纯函数必须逐条报红（证明非假绿）。"""
    broken = WF
    for cron in FLIGHT_CRONS:
        broken = broken.replace("    - cron: '25 0 * * *'",
                                "    - cron: '25 0 * * *'\n    - cron: '%s'" % cron, 1)
    problems = _a119_check(broken)
    assert set(problems) == set(FLIGHT_CRONS), \
        f"故障注入未全报红，守卫是假绿：{problems}"


def test_workflow_never_sends_mail():
    """B13：发信只归本地 08:25。下拉重算绝不能发邮件。"""
    wf_lower = WF.lower()
    assert "--send" not in wf_lower.replace("不带 --send", ""), "weather 不得带 --send 发信"
    # ETF_NO_MAIL=1 必须存在；flight 必须 --dry
    assert "ETF_NO_MAIL" in WF and "'1'" in WF, "ETF 重算必须设 ETF_NO_MAIL=1"
    assert "check.py --dry --force" in WF, "机票重算必须 --dry（写报告不发信）"
    assert "发信" in WF or "B13" in WF, "workflow 须注释发信隔离约束，防后人误加"


def test_workflow_rebuilds_and_commits_report():
    assert "REPORTS_DIR" in WF, "必须设 REPORTS_DIR 让脚本写 APP 报告"
    i = WF.index("- name: Commit refreshed report")
    j = WF.find("\n      - name: ", i + 5)
    step = WF[i:j if j > 0 else len(WF)]
    code = "\n".join(l for l in step.splitlines() if not l.strip().startswith("#"))
    assert "backend/data/reports/" in code, "重算结果必须纳入提交（A240 原子写链）"
    assert "ci_commit_results.py" in code, \
        "提交必须走原子工具（A70），APP 才能拉到新报告"
    assert "git push" not in code, "禁止裸 git push（A240 报告静默丢失事故）"


def test_flight_covers_three_airlines():
    # 机票重算走 check.py，其三航司数据源必须在 config.template.json 里——
    # config.json 被 gitignore、CI 从 template 生成，若只配本地 config.json，
    # 云端重算不会查龙江/春秋/南航（2026-11-28 CI 抓到的真 bug）。
    cfg = (ROOT / "backend/scripts/rebuild/flight/config.template.json").read_text(encoding="utf-8")
    for src in ("longjiang", "spring", "csair", "hainan", "loongair"):
        assert f'"{src}"' in cfg, f"template 机票数据源缺 {src}（五航司之一），云端重算会漏"


def test_app_dispatches_and_waits():
    assert "refresh-report.yml" in RR, "APP 必须 dispatch refresh-report.yml"
    assert "dispatches" in RR, "APP 必须调用 GitHub dispatch API"
    assert "workflow_runs" in RR and '"status"' in RR, "APP 必须轮询 run 状态"
    assert "completed" in RR, "APP 必须等到 run 完成"
    assert "taskIdFor" in RR, "必须有报告 key -> task_id 映射"
    for k in ("weather", "etf", "flight"):
        assert f'"{k}" ->' in RR or f'"{k}" ->' in RR, f"taskIdFor 缺 {k}"


# ---- A297（2026-12-20）：APP dispatch 的 task_id 必须是 workflow choice 合法值 ----
# 根因：APP forceRefreshFlight dispatch "flight_both"，但 workflow 的 task_id
# 是 type: choice 且 options 只有 weather/etf/flight → GitHub 返回 422
# 「Provided value 'flight_both' ... not in the list of allowed values」→ 0.x 秒失败，
# 用户下拉永远"重抓失败或超时"。两个文件各写一半、无契约守卫是根因。
import re

WF_CHOICE_BLOCK = re.compile(
    r"task_id:.*?type:\s*choice\s*\n\s*options:\s*\n((?:\s*-\s*\w+\s*\n)+)",
    re.S,
)


def _choice_options(wf: str) -> set[str]:
    m = WF_CHOICE_BLOCK.search(wf)
    if not m:
        return set()
    return set(re.findall(r"-\s*(\w+)", m.group(1)))


def _app_dispatch_ids(rr: str) -> set[str]:
    """APP 端实际会 dispatch 的 task_id 全集：refresh(ctx, X) 字面量 + taskIdFor 映射右值。"""
    ids = set(re.findall(r'refresh\(ctx,\s*"(\w+)"\)', rr))
    # taskIdFor: "key" -> "value"， else -> reportKey 是恒等映射（调用方传字面量已覆盖）
    for _k, v in re.findall(r'"(\w+)"\s*->\s*"(\w+)"', rr):
        ids.add(v)
    return ids


def test_app_dispatch_ids_within_workflow_choice_options():
    """A297：APP dispatch 的每个 task_id 都必须在 workflow choice options 内，否则 422。"""
    options = _choice_options(WF)
    dispatched = _app_dispatch_ids(RR)
    # A297：flight_both 兼容旧版 APP；A298：flight_return 是现版单程返程 dispatch
    assert "flight_both" in options, \
        "workflow choice options 缺 flight_both → 旧版 APP dispatch 422（A297 根因）"
    assert "flight_return" in options, \
        "workflow choice options 缺 flight_return → 现版返程下拉 dispatch 422（A298）"
    missing = dispatched - options
    assert missing == set(), \
        f"APP 会 dispatch 的 task_id 不在 workflow choice options：{sorted(missing)} → GitHub 422"


def test_a297_fault_injection_must_go_red():
    """故障注入：删掉 choice 里的 flight_return / flight_both，守卫必须报红（证明非假绿）。"""
    dispatched = _app_dispatch_ids(RR)
    # A298：删 flight_return → 现版返程 dispatch 漏配，必须精确报红
    broken_ret = WF.replace("          - flight_return\n", "", 1)
    assert dispatched - _choice_options(broken_ret) == {"flight_return"}, \
        "fault injection 应精确报出 flight_return 漏配（A298）"
    # A297：删 flight_both → 旧版兼容项漏配（合同要求保留）
    broken_both = WF.replace("          - flight_both\n", "", 1)
    assert "flight_both" not in _choice_options(broken_both), "故障注入未生效"


def test_a297_stamp_maps_task_name_to_report_name():
    """A297：stamp 脚本只认报告名；flight_both 任务名必须先映射成 flight，返程另盖。"""
    i = WF.index("- name: Stamp report update time")
    j = WF.find("\n      - name: ", i + 5)
    step = WF[i:j if j > 0 else len(WF)]
    assert "stamp_update_time.py \"${{ steps.task.outputs.id }}\"" not in step, \
        "禁止把任务名直接传给 stamp 脚本（flight_both 会触发未知报告→报告不上云）"
    assert 'REPORT_NAME="flight"' in step and 'if [ "$TASK_ID" = "flight_both" ]' in step, \
        "缺 flight_both→flight 映射"
    assert "stamp_update_time.py flight_return" in step, "flight_both 必须另盖返程报告"


def test_a297_stamp_fault_injection_must_go_red():
    """故障注入：把映射删掉、直接传任务名，守卫必须报红。"""
    broken = WF.replace('          if [ "$TASK_ID" = "flight_both" ]; then REPORT_NAME="flight"; fi\n', "", 1)
    i = broken.index("- name: Stamp report update time")
    j = broken.find("\n      - name: ", i + 5)
    step = broken[i:j if j > 0 else len(broken)]
    assert 'REPORT_NAME="flight"' not in step, "故障注入未生效"


def test_app_no_java_time_on_minsdk24():
    """minSdk 24 无 java.time；审查已抓一次 NoClassDefFoundError，必须锁定不用。"""
    assert "java.time.Instant" not in RR, "禁止用 java.time（minSdk 24 无此类，真机崩溃）"
    assert "SimpleDateFormat" in RR, "必须用 SimpleDateFormat 解析 ISO 时间"


def test_app_failure_never_stucks_spinner():
    assert "TIMEOUT_MS" in RR, "轮询必须有超时，不能无限转圈"
    assert "false" in RR, "失败/超时必须返回 false 让调用方收起 indicator"


def test_timeout_covers_cloud_recompute():
    """2026-11-28 事故：超时 90/40 秒 < 云端重算 84-102 秒，APP 提前放弃拉旧报告。
    新方案天气已改 APP 直抓秒级；本超时仅兜底定时 workflow 的手动调试触发，须覆盖云端耗时。"""
    assert "TIMEOUT_MS = 150_000L" in RR, "超时须覆盖云端最坏耗时，不许再 90 秒就放弃"
    assert "ETF_TIMEOUT_MS = 150_000L" in RR, "ETF 不许再 40 秒提前放弃"


def test_a297_flight_both_timeout_covers_230s_cloud_run():
    """A297：flight_both 云端实测 230s（install40+抓数168+提交），APP 超时必须 >230s 留余量。"""
    assert "FLIGHT_BOTH_TIMEOUT_MS = 300_000L" in RR, \
        "flight_both 超时须覆盖云端 230s 实测，否则 APP 提前放弃误报失败"
    assert '"flight_both" -> FLIGHT_BOTH_TIMEOUT_MS' in RR, \
        "maxWait 分派必须把 flight_both 用到专属超时（定义了不用=假修）"
    assert "TIMEOUT_MS = 150_000L" in RR, "weather/etf 单程 150s 不得被一起放宽"


def test_a297_timeout_fault_injection_must_go_red():
    """故障注入：把 flight_both 分派删掉退回通用 150s，守卫必须报红。"""
    broken = RR.replace('            "flight_both" -> FLIGHT_BOTH_TIMEOUT_MS\n', "", 1)
    assert '"flight_both" -> FLIGHT_BOTH_TIMEOUT_MS' not in broken
    assert '            "flight_both" -> FLIGHT_BOTH_TIMEOUT_MS' in RR, "基线分派丢了"


# ---- A124（2026-12-08）：ETF 数据重建 08:40 -> 08:25，通知时刻 08:30 不动 ----

def _a124_sources() -> tuple[str, str, str, str]:
    return (
        WF,
        (ROOT / "tools" / "sync_cronjobs.py").read_text(encoding="utf-8"),
        (ROOT / ".github" / "workflows" / "watchdog.yml").read_text(encoding="utf-8"),
        (ROOT / "backend" / "scripts" / "rebuild" / "etf_cloud_notice.py").read_text(encoding="utf-8"),
    )


def _a124_problems(wf: str, sync_src: str, watchdog: str, notice: str) -> list[str]:
    """纯函数：四处链路只要有一处仍写 08:40（或漏 08:25）就报出，空=健康。"""
    problems = []
    if "cron: '25 0 * * *'" not in wf:
        problems.append("workflow: 缺 08:25 ETF 重建 cron")
    if "cron: '40 0 * * *'" in wf:
        problems.append("workflow: 旧 08:40 重建 cron 复活")
    if "'25 0 * * *') echo \"id=etf\"" not in wf:
        problems.append("workflow: cron→etf 任务映射未同步到 08:25")
    if 'REPORT_BY_TAG = {"etf": ("etf", -5)}' not in sync_src:
        problems.append("sync: ETF 重建槽偏移不是任务槽 -5min")
    if "key='25 0 * * *'" not in watchdog:
        problems.append("watchdog: 陈旧补跑 dedupe_key 仍指旧 08:40 槽")
    if "08:25 重建槽" not in notice:
        problems.append("notice: 08:30 核验通知仍让用户等 08:40 重建")
    return problems


def test_a124_etf_rebuild_slot_is_0825_end_to_end():
    problems = _a124_problems(*_a124_sources())
    assert problems == [], "ETF 重建提前链路未对齐：%s" % problems


def test_a124_fault_injection_old_slot_must_go_red():
    wf, sync_src, watchdog, notice = _a124_sources()
    assert _a124_problems(wf, sync_src, watchdog, notice) == [], "基线不健康"
    assert _a124_problems(wf.replace("cron: '25 0 * * *'", "cron: '40 0 * * *'", 1),
                          sync_src, watchdog, notice), "把 workflow 改回 08:40 未报红"
    assert _a124_problems(wf, sync_src.replace('("etf", -5)', '("etf", 10)'),
                          watchdog, notice), "把 sync 偏移改回 +10 未报红"


def test_a124_rebuild_slot_never_becomes_notification_slot():
    """A120 边界：提前的是不弹通知的重建 job；08:30 准点通知通道保持原样。"""
    sys.path.insert(0, str(ROOT / "tools"))
    import sync_cronjobs as sc
    tasks = json.loads((ROOT / "backend" / "config" / "tasks.json").read_text(
        encoding="utf-8"))["tasks"]
    active = [t for t in tasks if t.get("enabled", True)]
    notify_slots = {sc.parse_daily_slot(t.get("cron", "")) for t in active}
    refresh_slots = set(sc._desired_refresh_jobs(active, "fake-pat"))
    assert (8, 30) in notify_slots, "ETF 08:30 准点通知槽丢了"
    assert ("etf", (8, 25)) in refresh_slots, "ETF 08:25 重建槽没推导出来"
    assert (8, 25) not in notify_slots, "重建槽不得变成通知槽（违 A120）"
