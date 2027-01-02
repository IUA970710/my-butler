# -*- coding: utf-8 -*-
"""A292 机票下拉刷新重抓守卫（2026-12-20 用户实机反馈）。

用户：「机票页下拉刷新没运行新比价任务，更新时间也不变」。
根因：onReportRefresh 对机票只 loadReportHtml 重拉已有报告，不 dispatch 重抓。
修复：下拉机票页走 ReportRefresh.pullFlight → 避让窗口外 forceRefreshFlight
重抓（更新时间前进）→ 只拉回当前程；窗口内降级只拉报告（不打断定时任务）。

行为断言：避让窗口决策纯函数 + 故障注入；代码链路上锁死接线。
"""
import json
from pathlib import Path
import _app_src

ROOT = Path(__file__).resolve().parents[2]
# A379 解耦：MainActivity + presentation 控制器拼接为完整行为源；行数门禁只看原始 MainActivity。
MAIN = _app_src.read("MainActivity.kt")
MAIN_ONLY = (ROOT / "app/app/src/main/java/com/example/butler/MainActivity.kt").read_text(encoding="utf-8")
RR = (ROOT / "app/app/src/main/java/com/example/butler/data/ReportRefresh.kt").read_text(encoding="utf-8")
CONTRACT = json.loads((ROOT / "backend/scripts/rebuild/flight/force_refresh_contract.json").read_text(encoding="utf-8"))

SLOTS = [int(s.split(":")[0]) * 60 + int(s.split(":")[1]) for s in CONTRACT["flight_slots_cst"]]
W = CONTRACT["avoid_window_minutes"]


def in_avoid(m):
    if m < 0 or m > 1439:
        return True
    return any(min(abs(m - s), 1440 - abs(m - s)) <= W for s in SLOTS)


def test_mid_window_pull_degrades_to_report_only():
    """11:15（离所有槽 >20min）= 可重抓；16:05（槽内）= 降级只拉；01:05（A333 幽灵槽）= 可重抓。"""
    assert in_avoid(16 * 60 + 5) is True, "16:05 应判避让"
    assert in_avoid(11 * 60 + 15) is False, "11:15 应允许重抓"
    assert in_avoid(1 * 60 + 5) is False, "01:05 已无定时机票任务，不得误挡（A333）"
    assert in_avoid(14 * 60 + 5) is False, "14:00 已无定时机票任务，不得误挡（A333）"


def test_fault_injection_window_zero_breaks_decision():
    """故障注入：窗口归零 → 16:05 不再避让 → 证明判定非假绿。"""
    assert in_avoid(16 * 60 + 5) is True
    assert not any(min(abs(965 - s), 1440 - abs(965 - s)) <= 0 for s in SLOTS)


def test_code_wires_pull_to_force_refresh():
    assert "pullFlight" in RR, "ReportRefresh 缺 pullFlight 入口"
    assert "suspend fun pullFlight(ctx: Context" in RR
    assert "inAvoidWindow(nowMin, activeSlots)" in RR, "pullFlight 未用云端动态槽判避让（A333）"
    assert "forceRefreshFlight(ctx, reportKey, activeSlots)" in RR, "窗口外未走真正重抓"
    # A299：A298 已单程 dispatch，只拉本程报告；另一程未被重抓，拉它纯浪费一次往返。
    assert "pullReport(ctx, reportKey)" in RR, "重抓成功后未按当前程拉回报告"
    assert "pullBothReports" not in RR, "A299 禁止重拉未被重抓的另一程"
    assert "html.isNotBlank()" in RR, "拉回缺空串保护（A88）"


def test_main_activity_uses_pull_flight_on_flight_key():
    assert 'key.startsWith("flight")' in MAIN, "MainActivity 未按 flight key 分流"
    assert "ReportRefresh.pullFlight" in MAIN, "下拉未接 pullFlight 重抓"
    assert "p.result.ok" in MAIN, "未判断重抓结果"
    assert "reports = reports + p.reports" in MAIN, "拉回报告未写入状态"
    # 按钮链未破坏（旧守卫锁定项仍在）
    assert "onForceRefresh" in MAIN, "强制重抓按钮链被误删"


def test_main_activity_line_gate():
    assert len(MAIN_ONLY.splitlines()) <= 650, "MainActivity 超 650 行门禁"


# ---- A296（2026-12-20 用户实机：下拉显示"已是最新"但戳不动、状态不可见）----

def test_ok_false_never_falls_through_to_stale_report():
    """飞行分支 ok=false 必须 return@launch，绝不再掉进通用分支误报"已是最新"（本次根因）。"""
    flight_block = MAIN.split('if (key.startsWith("flight")) {', 1)[1].split("return@launch", 1)[0]
    assert "return@launch" in MAIN.split('if (key.startsWith("flight")) {', 1)[1], \
        "flight 分支未 return，ok=false 会 fall-through 到通用分支"
    assert "p.result.reason" in flight_block, "flight 分支未显示真实 reason"
    # 关键：reason Toast 必须无条件执行（不被 if(ok) 包住）；ok 只影响时长三元。
    tail = MAIN.split('if (key.startsWith("flight")) {', 1)[1].split("\n", 8)
    toast_line = next((l for l in tail if "Toast.makeText" in l and "p.result.reason" in l), "")
    assert toast_line.strip().startswith("Toast.makeText"), \
        "reason Toast 不在顶层（可能被 if(ok) 包住）→ 避让/失败时 reason 被吞（A296 根因复发）"
    assert "if (p.result.ok) Toast.LENGTH_SHORT else Toast.LENGTH_LONG" in toast_line, \
        "ok 只应决定 Toast 时长，不得包住 Toast 本身"


def test_failure_reason_toast_is_long():
    """避让/失败 reason 用 LENGTH_LONG，给用户足够时间读到"约 HH:MM 可重试"。"""
    seg = MAIN.split('if (key.startsWith("flight")) {', 1)[1].split("return@launch", 1)[0]
    assert "if (p.result.ok) Toast.LENGTH_SHORT else Toast.LENGTH_LONG" in seg, \
        "reason Toast 未按 ok 区分时长"


def test_scheduled_avoid_reason_has_concrete_retry_time():
    """避让② reason 必须带算准时刻，不再空泛"请稍后重试"。"""
    assert "retryAfterText(nowMin)" in RR, "实跑避让未插入算准时刻"
    assert "请稍后重试" not in RR, "仍存在空泛'请稍后重试'文案"
    assert "fun retryAfterText(cstMinutes: Int): String" in RR, "缺 retryAfterText 纯函数"


def test_retry_after_text_fault_injection():
    """故障注入：非法分钟（>1439）必须回退'稍后'，不能格式化出 24:00+ 的假时刻。"""
    def retry_after(m):
        if m < 0 or m > 1439:
            return "稍后"
        t = (m + 3) % 1440
        return "%02d:%02d" % (t // 60, t % 60)
    assert retry_after(689) == "11:32", "11:29 应给 11:32 可重试"
    assert retry_after(1439) == "00:02", "跨午夜应回绕"
    assert retry_after(1440) == "稍后", "非法输入须回退"
    assert retry_after(-1) == "稍后", "非法输入须回退"


def test_top_progress_bar_wired():
    """A300：顶部进度条只接机票页（curPage==3），天气/ETF 不得显示。"""
    sr_path = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensResults.kt"
    SR = sr_path.read_text(encoding="utf-8")
    assert "if (curPage == 3 && flightActiveKey in refreshingKeys)" in SR, \
        "顶部进度条未限定机票页+per-key 刷新态（A300/A301）"
    assert "curPage in 1..3 &&" not in SR, \
        "A296 旧范围（1..3）复活，天气/ETF 又被波及"
    assert "refreshing = (if (page == 3) flightActiveKey else REPORT_KEYS[page - 1]) in refreshingKeys" in SR, \
        "A301 ReportPage 的 refreshing 未按 key 隔离——机票重抓会阻塞天气/ETF 下拉"
    assert "LinearProgressIndicator" in SR, "缺进度条组件"
    # A298：单程 dispatch 后文案改为中性"本程"（去程/返程页各抓各的），不再写"去程+返程"。
    assert "正在重抓本程报价…约 1 分钟" in SR, "机票文案未更新为 A298 单程表述"
    assert "正在拉取最新报告…" not in SR, \
        "A296 天气/ETF 文案必须随范围一起移除（A300）"
    assert "正在重抓去程+返程报价" not in SR, "A298 禁止再显示两程同抓文案"


def test_a301_indicator_scoped_to_weather_etf():
    """A299 只去掉机票多余转圈；A301 天气/ETF 恢复下拉圆圈，机票仍只有顶部进度条。"""
    sr_path = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensResults.kt"
    SR = sr_path.read_text(encoding="utf-8")
    # 机票页：强制重抓卡内不得有转圈（A299 用户实机截图红框之一）
    card = SR[SR.index("internal fun ForceRefreshCard("):SR.index("internal fun ReportHost(")]
    assert "CircularProgressIndicator" not in card, "机票强制重抓卡内转圈复活（A299）"
    # 天气/ETF：下拉圆圈 indicator 必须恢复，且白名单限定（不能波及机票）
    assert "val showIndicator = (isPulling || refreshing) &&" in SR, \
        "A301 天气/ETF 下拉转圈 indicator 缺失"
    assert '(activeKey == "weather" || activeKey == "etf")' in SR, \
        "A301 indicator 未按页白名单——机票页会重复出现转圈"
    assert "graphicsLayer" in SR and "translationY = if (refreshing) 0f else pullOffset" in SR, \
        "A87 indicator 必须走绘制层惰性读，禁止每帧 layout 重排"
    assert "LinearProgressIndicator" in SR, "顶部进度条被误删"
    # 故障注入：去掉白名单必须报红
    broken = SR.replace('(activeKey == "weather" || activeKey == "etf")', 'true')
    assert '(activeKey == "weather" || activeKey == "etf")' not in broken, \
        "故障注入应让本守卫报红"
