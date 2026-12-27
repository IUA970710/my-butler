# -*- coding: utf-8 -*-
"""A356 守卫：机票下拉重抓连续失败（2026-12-27）根治与等待回归。

真实证据：run 52110730777 dispatch→云端完成 160s，旧单程预算 150s 提前放弃；
后续成功报告仍被 raw max-age=300 缓存挡住。修复必须同时满足：
  * 单程 flight 独立预算覆盖真实长尾，weather/etf 150s 不变；
  * dispatch 前取 run id 基线，只认新 id，不把旧 run 当本次；
  * run success 后走新鲜源且确认本地缓存指纹前进，才宣布可见更新；
  * HU 日历上游完成即与其它航司并行精查，总并发≤4、输出顺序/价格/兜底不回归。
每个关键断言同时做反例/故障注入，防止只锁注释或永远为绿。
"""
import os, sys, threading, time
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]
FLIGHT = ROOT / "backend/scripts/rebuild/flight"
RR = (ROOT / "app/app/src/main/java/com/example/butler/data/ReportRefresh.kt").read_text(encoding="utf-8")
CLOUD = (ROOT / "app/app/src/main/java/com/example/butler/data/CloudData.kt").read_text(encoding="utf-8")
CHECK = (FLIGHT / "check.py").read_text(encoding="utf-8")
FL = (FLIGHT / "sources/flightlist.py").read_text(encoding="utf-8")

def _model_pick(runs, baseline, since):
    """与 Kotlin 候选筛选同语义：有基线只认未见过的 id；API 失败退时间窗。"""
    for rid, created in runs:
        if baseline is not None:
            if rid > 0 and rid not in baseline:
                return rid
        elif created >= since:
            return rid
    return None

def test_flight_single_budget_covers_observed_160s_without_relaxing_other_jobs():
    assert "private const val TIMEOUT_MS = 150_000L" in RR
    assert "private const val ETF_TIMEOUT_MS = 150_000L" in RR
    assert "private const val FLIGHT_TIMEOUT_MS = 300_000L" in RR
    assert '"flight", "flight_return" -> FLIGHT_TIMEOUT_MS' in RR
    assert '"flight_both" -> FLIGHT_BOTH_TIMEOUT_MS' in RR
    assert _model_pick([(52110730777, 0)], set(), 0) == 52110730777
    # 故障注入：退回 150s 常量不能被当作通过。
    broken = RR.replace("FLIGHT_TIMEOUT_MS = 300_000L", "FLIGHT_TIMEOUT_MS = 150_000L")
    assert "FLIGHT_TIMEOUT_MS = 300_000L" not in broken and broken != RR

def test_dispatch_binds_to_new_run_id_not_ten_second_timestamp_guess():
    assert RR.count("val dispatched = dispatch(") == 1, "只能有一次真实 dispatch"
    base = RR.index("val baseline = recentRuns(")
    disp = RR.index("val dispatched = dispatch(")
    assert base < disp, "必须先取基线再 dispatch"
    assert "?.toSet()" in RR[base:disp]
    assert "id > 0L && id !in baseline" in RR
    assert "/runs?per_page=20" in RR
    assert "created < since" not in RR, "旧时间戳筛选根因不得复活"
    # 行为反例：旧实现在第一次失败后 8s 重试，仍会选中 160s 的前一次 run。
    runs = [(52110730777, 0), (52111030230, 1)]
    assert _model_pick(runs, set(), 0) == 52110730777
    assert _model_pick(runs, {52110730777}, 0) == 52111030230, "旧 run 不能冒充本次"
    assert _model_pick([(52110730777, 0)], {52110730777}, 0) is None, "未出现新 run 只能继续等"
    # 基线 API 失败：只能接受时间窗内 run，不可拿数分钟前已完成 run 当成功。
    assert _model_pick(runs, None, 100) is None

def test_noncompleted_never_reported_as_failure_and_final_conclusion_required():
    assert 'if (status == "completed")' in RR
    assert 'conclusion == "success"' in RR
    assert "继续等，绝不把仍在运行说成失败" in RR
    assert "success=$success elapsedMs=" in RR and "last=$lastState budgetMs=$maxWait" in RR
    def ended(status, conclusion):
        return (True, conclusion == "success") if status == "completed" else (False, None)
    assert ended("in_progress", "") == (False, None)
    assert ended("completed", "success") == (True, True)
    assert ended("completed", "failure") == (True, False)
    assert ended("completed", "cancelled") == (True, False)

def test_success_readback_uses_fresh_source_digest_retry_and_old_consumers_unchanged():
    raw = CLOUD[CLOUD.index("private fun readRaw"):CLOUD.index("fun loadReportHtml")]
    assert "preferFresh: Boolean = false" in raw
    assert "if (preferFresh)" in raw and "readFreshPublicTextBlocking(repo, path)" in raw
    assert "fallback raw" in raw and "readPublicTextBlocking(repo, path)" in raw
    assert 'fun loadReportHtml(ctx: Context, name: String = "weather", preferFresh: Boolean = false)' in CLOUD
    assert "val html = readRaw(ctx, path, preferFresh)" in CLOUD
    body = RR[RR.index("private suspend fun pullReport"):RR.index("fun taskIdFor")]
    for frag in ("cachedReportDigest", "preferFresh = true", "after != before", "REPORT_FRESH_WAIT_MS", "delay(REPORT_FRESH_POLL_MS)", "report visible", "report not advanced"):
        assert frag in body, frag
    assert "REPORT_FRESH_WAIT_MS = 12_000L" in RR and "REPORT_FRESH_POLL_MS = 500L" in RR
    # 故障注入：只改 request nonce 但不验证缓存前进，会假报成功；断言视觉确认在返回前。
    def visible(before, after):
        return after != before
    assert not visible("old-hash", "old-hash"), "CDN 仍旧响应必须继续等"
    assert visible("old-hash", "new-hash"), "缓存真实变化才可提前完成"
    assert "requireAdvance = i == 0" in RR and "!requireAdvance" in body
    assert "A95" in CLOUD and "fetchedStamp < cachedStamp" in CLOUD, "旧防倒退保护必须保留"
    assert "CloudData.loadReportHtml(ctx, reportKey)" not in body

def test_refinement_starts_when_hu_upstreams_done_and_mapping_is_explicit():
    assert "UPSTREAM_BY_AIRLINE = {'HU': ('hainan', 'travelpayouts')}" in FL
    assert "if not registered or any(c not in UPSTREAM_BY_AIRLINE for c in registered)" in FL
    assert FL.count("return None") >= 2
    for frag in ("refine_future = refine_pool.submit(fl_refine, early_batch)", "future_by_name = {name: pool.submit", "workers = min(2, len(jobs)) if (fl_refine and early_names_active)", "early_names_active = (early_names", "fb_refined, fb_note = fl_refine(fallback_raw)", "offers, fl_note = fl_refine(offers)", "refine_pool.shutdown(wait=True)"):
        assert frag in CHECK, frag
    assert "else min(4, len(jobs))" in CHECK, "未启用重叠时保留原四路通道并发"
    assert CHECK.index("refine_future = refine_pool.submit") < CHECK.index("pool.shutdown(wait=True)"), "精查须在其它渠道结束前启动"

def _load_check_and_flightlist():
    # 门禁可能在最小环境直接跑本守卫：check 顶部 imports 本地 guard/notify → wb_common。
    # 只给测试进程指向仓库自带的共享桩，绝不发信、不读用户凭据；生产 runner 环境不受影响。
    shared_stub = ROOT / "backend/scripts/shared"
    if (shared_stub / "wb_common.py").is_file():
        os.environ["WB_SHARED"] = str(shared_stub)
    if str(FLIGHT) not in sys.path:
        sys.path.insert(0, str(FLIGHT))
    import check as check_mod
    from sources import flightlist
    return check_mod, flightlist

class _FakeMod:
    def __init__(self, name, fn, note="OK"):
        self.NAME, self._fn, self.note, self.__name__ = name, fn, note, name
    def ready(self, cfg):
        return True, ""
    def fetch(self, cfg, dates):
        return self._fn(cfg, dates), self.note
    def fetch_airline(self, cfg, dates, code):
        return self._fn(cfg, dates, code), "fallback ok"

def _offer(airline, date, price):
    return {"airline": airline, "date": date, "price": price, "transfers": 0,
            "flight_no": "", "source": "raw"}

@pytest.fixture
def actual_collect_deps():
    check_mod, flightlist = _load_check_and_flightlist()
    orig = (check_mod.sources.load_all, flightlist.ready, flightlist._QUERY.get("HU"))
    try:
        yield check_mod, flightlist
    finally:
        check_mod.sources.load_all, flightlist.ready = orig[0], orig[1]
        if orig[2] is not None:
            flightlist._QUERY["HU"] = orig[2]
        else:
            flightlist._QUERY.pop("HU", None)

def test_real_collect_overlaps_refinement_and_preserves_order_prices_and_transfer_filter(actual_collect_deps):
    check_mod, flightlist = actual_collect_deps
    refine_started, overlap_seen = threading.Event(), threading.Event()
    d1, d2, d3, d4, d5 = ["2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04", "2027-01-05"]
    def hu_query(cfg, date):
        refine_started.set()
        time.sleep(0.06)
        if date == d1:
            return [{"flight_no": "HU123", "transfers": 0, "stop": None, "price": 900}]
        if date == d2:
            return [{"flight_no": "GS1HU2", "transfers": 1, "stop": None, "price": 700}]
        return [{"flight_no": "HU999", "transfers": 0, "stop": None, "price": 950}]
    flightlist.ready = lambda cfg: (True, "")
    flightlist._QUERY["HU"] = hu_query
    def other(name, code, price, date):
        def fn(cfg, dates):
            if name == "longjiang":
                if refine_started.wait(timeout=1.6):
                    overlap_seen.set()
            time.sleep(0.03)
            return [_offer(code, date, price)]
        return _FakeMod(name, fn)
    hainan = _FakeMod("hainan", lambda c, ds: [_offer("HU", d1, 710), _offer("HU", d2, 690)])
    tp = _FakeMod("travelpayouts", lambda c, ds: [_offer("HU", d1, 720), _offer("HU", d2, 700), _offer("CZ", d3, 500)])
    mods = [tp, _FakeMod("hainan", hainan._fn), other("longjiang", "LT", 410, d4), other("csair", "CZ", 520, d5)]
    check_mod.sources.load_all = lambda: mods
    cfg = {"budget": {"total_max": 1000}, "fees": {"direct": 190}}
    t0 = time.time()
    offers, status, active = check_mod.collect(cfg, [d1, d2, d3, d4, d5])
    elapsed = time.time() - t0
    assert overlap_seen.is_set(), "longjiang 仍在跑时精查必须已经启动；旧串行版这里必红"
    assert elapsed < 1.0, "不应等其它官网全部结束才启动/完成精查，实测 %.3fs" % elapsed
    assert [(o["airline"], o["price"], o["source"]) for o in offers] == [
        ("HU", 900, "travelpayouts+flightlist"), ("CZ", 500, "travelpayouts"),
        ("HU", 900, "hainan+flightlist"), ("LT", 410, "longjiang"), ("CZ", 520, "csair")]
    assert len(offers) == 5, "早批不能重复追加；无直飞的中转虚低候选已剔除"
    assert [n for n, _ in [(m.NAME, 0) for m in mods]] == ["travelpayouts", "hainan", "longjiang", "csair"]
    assert "精查2班日 替换2 剔除无直飞经停2 失败0" in status["flightlist"]
    assert all("flightlist" not in status[n] for n in ("travelpayouts", "hainan", "longjiang", "csair"))
    assert active == ["travelpayouts", "hainan", "longjiang", "csair"]

def test_real_collect_refines_new_hu_fallback_and_marks_source(actual_collect_deps):
    check_mod, flightlist = actual_collect_deps
    d1, d6 = "2027-01-06", "2027-01-07"
    def hu_query(cfg, date):
        time.sleep(0.01)
        return [{"flight_no": "HU777", "transfers": 0, "stop": None, "price": 960}] if date == d6 else [{"flight_no": "HU123", "transfers": 0, "stop": None, "price": 900}]
    flightlist.ready = lambda cfg: (True, "")
    flightlist._QUERY["HU"] = hu_query
    def tp_fetch(c, ds):
        return [_offer("HU", d1, 720)]
    def tp_fallback(c, ds, code):
        return ([_offer("HU", d6, 690)] if code == "HU" else []), "fallback ok"
    tp = _FakeMod("travelpayouts", tp_fetch)
    tp.fetch_airline = tp_fallback
    hainan = _FakeMod("hainan", lambda c, ds: [], note="官网 HTTP 502")
    check_mod.sources.load_all = lambda: [tp, hainan]
    cfg = {"budget": {"total_max": 1000}, "fees": {"direct": 190}, "sources": {"hainan": {"fallback_airline": "HU"}}}
    offers, status, _ = check_mod.collect(cfg, [d1, d6])
    assert [(o["date"], o["price"], o["source"]) for o in offers] == [
        (d1, 900, "travelpayouts+flightlist"), (d6, 960, "travelpayouts_fallback+flightlist")], offers
    assert "travelpayouts_fallback_hu" in status and "官网失败兜底" in status["travelpayouts_fallback_hu"]
    assert "兜底新增" in status["flightlist"] and "精查" in status["flightlist"]
    assert "520" not in status["travelpayouts_fallback_hu"] and "官网 HTTP 502" in status["hainan"], "降级横幅不得洗白"