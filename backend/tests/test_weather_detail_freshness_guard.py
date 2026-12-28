# -*- coding: utf-8 -*-
"""A361 守卫：首页/通知已新，但天气详情正文与更新时间仍是旧报告（2026-12-28 12:30 档）。

真证：12:31 云端 report+notices 均新；APP 首页最新提醒 12:31:21，详情顶部实况 12:32 实时，
但蓝框报告仍 08:35。根因三层：
  1. raw max-age=300，12:31:31 投递事件/通知直达/冷启动仍用默认 raw 的旧响应；
  2. 天气下拉只抓 gd32 实况并改顶部条，不重读云端报告；「实况无变化」被误当成报告已核对；
  3. 即便下拉同时重读，新报告 loadUrl 会冲掉先画在旧 DOM 上的 3 秒实况条。
修法：用户可见报告读取显式新鲜源（认证优先→匿名→raw 兜底），天气下拉并行抓实况+报告、
同帧发布并如实分报两项结果；实况条等本次报告页 onPageFinished 后再注入。旧戳保护、
A356 机票新鲜读、A311/A312 实况条门控全部保留。
"""
import re
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
CLOUD = (APP / "data" / "CloudData.kt").read_text(encoding="utf-8")
MAIN = (APP / "MainActivity.kt").read_text(encoding="utf-8")
SYNC = (APP / "CloudSync.kt").read_text(encoding="utf-8")
POOL = (APP / "ui" / "WebViewPool.kt").read_text(encoding="utf-8")
RESULTS = (APP / "ui" / "ScreensResults.kt").read_text(encoding="utf-8")
API = (APP / "data" / "GitHubApi.kt").read_text(encoding="utf-8")


def _between(src, start, end):
    return src[src.index(start) + len(start):src.index(end, src.index(start))]


def _raw_body():
    return _between(CLOUD, "private fun readRaw", "fun loadReportHtml")


def _refresh_body():
    return _between(MAIN, "onReportRefresh = { key ->", "onDismissNotice = {")


def _jump():
    return _between(MAIN, "LaunchedEffect(incomingNotice.value)", "// 启动即加载")


def _event():
    return _between(MAIN, "NoticeEventBus.events.collect", "// 启动时静默检查新版本")


def _weather():
    return _between(_refresh_body(), 'if (key == "weather") {', "// A296：机票下拉")


def _assert_consumers_fresh(jump, event, sync, refresh):
    assert "CloudData.loadReportHtml(this@MainActivity, reportKey, preferFresh = true)" in jump
    assert "CloudData.loadReportHtml(this@MainActivity, ev.target, preferFresh = true)" in event
    assert sync.count("CloudData.loadReportHtml(ctx, name, preferFresh = true)") == 2, \
        "冷启动首拉与单次重试都必须读新鲜源"
    assert "val html = withContext(Dispatchers.IO) { com.example.butler.data.CloudData.loadReportHtml(this@MainActivity, key, preferFresh = true) }" in refresh, \
        "ETF 等手动重读也不得被 raw 的 5 分钟旧响应挡住；天气专用新鲜读另由 WeatherRefresh 守卫"
    for old in ("CloudData.loadReportHtml(this@MainActivity, reportKey)",
                "CloudData.loadReportHtml(this@MainActivity, ev.target)",
                "CloudData.loadReportHtml(ctx, name)"):
        assert old not in jump + event + sync, "旧默认 raw 的消费路径回潮: " + old


def test_every_user_visible_report_consumer_explicitly_bypasses_stale_raw():
    args = (_jump(), _event(), SYNC, _refresh_body())
    _assert_consumers_fresh(*args)
    # 故障注入：任一消费点撤回 preferFresh=true 必红，不能只锁注释/单个入口。
    for i, name in enumerate(("通知直达", "投递事件", "冷启动同步", "手动重读")):
        broken = list(args)
        broken[i] = broken[i].replace("preferFresh = true", "preferFresh = false")
        assert broken[i] != args[i], name + " 样本未改写"
        with pytest.raises(AssertionError):
            _assert_consumers_fresh(*broken)


def raw_edge_at_1231(filled_at, now):
    """故障模型：raw 边缘在 12:30:40 已缓存 08:35；max-age=300 未过仍回旧。"""
    old = "更新时间：2026-12-28 08:35"
    new = "更新时间：2026-12-28 12:31"
    return old if now - filled_at < 300 else new


def resolve_report_path(prefer_fresh, filled_at, now, fresh, raw):
    """与控制流同语义：显式新鲜先 fresh；默认路径只 raw（可命中旧缓存）。"""
    return fresh() if prefer_fresh else raw()


def test_observed_1231_repro_and_fresh_bypass_model():
    filled, observed = 12 * 3600 + 30 * 60 + 40, 12 * 3600 + 31 * 60 + 31
    raw = lambda: raw_edge_at_1231(filled, observed)
    fresh = lambda: "更新时间：2026-12-28 12:31"
    assert "08:35" in raw_edge_at_1231(filled, observed), "真证旧响应的模型前提"
    assert "08:35" in resolve_report_path(False, filled, observed, fresh, raw), "旧路径复现"
    got = resolve_report_path(True, filled, observed, fresh, raw)
    assert "12:31" in got and got == fresh(), "显式新鲜必须绕过旧 raw"
    assert got != raw(), "旧 raw 响应不能被当成新鲜报告"


def test_fresh_source_prefers_authenticated_core_then_anonymous_then_raw():
    b = _raw_body()
    i_tok = b.index("val token = Preferences.getToken(ctx)")
    i_auth = b.index("readFreshAuthenticatedTextBlocking(repo, path, token)")
    i_pub = b.index("readFreshPublicTextBlocking(repo, path)")
    i_raw = b.index("readPublicTextBlocking(repo, path)")
    assert i_tok < i_auth < i_pub < i_raw
    assert "if (preferFresh)" in b and "if (token.isNotBlank())" in b
    assert "preferFresh: Boolean = false" in b, "默认旧调用零变化"
    for line in b.splitlines():
        if "Log." in line:
            assert "token" not in line.lower(), "凭据绝不入日志"
    assert '.header("Authorization", "Bearer $token")' in API, "认证只进请求头"

    def route(token, auth_ok, anon_ok, raw):
        if token:
            if auth_ok:
                return "auth:new"
        if anon_ok:
            return "anon:new"
        return raw
    assert route("pat", True, False, "raw:old") == "auth:new"
    assert route("pat", False, True, "raw:old") == "anon:new"
    assert route("", False, True, "raw:old") == "anon:new"
    assert route("", False, False, "raw:old") == "raw:old"


def test_a95_newer_cache_protection_and_asset_fallback_unchanged():
    # 只锁 A361 不破坏既有语义；A95 全量细则由 test_report_cache_freshness_guard 负责。
    assert "if (isStale) {" in CLOUD and "fetchedStamp < cachedStamp" in CLOUD
    assert "if (cachedText == null || cachedText != fetched) atomicWrite(f, fetched)" in CLOUD
    stale = _between(CLOUD, "if (isStale) {", "} else {")
    assert "atomicWrite" not in stale
    assert "val html = readRaw(ctx, path, preferFresh)" in CLOUD
    assert "readPublicTextBlocking(repo, path)" in _raw_body(), "新鲜源全失败仍保留 raw 兜底"


def _helper():
    return (APP / "data" / "WeatherRefresh.kt").read_text(encoding="utf-8")


def _assert_weather_core(impl):
    assert 'CloudData.loadReportHtml(ctx, "weather", preferFresh = true)' in impl
    assert "async(Dispatchers.IO)" in impl and "reportDeferred.await()" in impl, "报告须并行在 IO 抓"
    assert impl.index("reportDeferred.await()") < impl.index("val liveMsg"), "先等报告完成再组装同一份结果"
    for msg in ("实况无变化（", "实况已更新", "实况获取失败，数据源暂时不可用",
                "报告云端响应较旧，已保留本地新数据", "报告云端拉取失败，显示本地缓存",
                "报告刷新失败，请稍后重试", "报告已更新到最新", "报告已是最新"):
        assert msg in impl, "缺诚实结果文案: " + msg
    assert '"$liveMsg · $reportMsg"' in impl, "Toast 必须同时汇报实况与报告两个独立结果"


def _assert_weather_main(w):
    assert 'com.example.butler.data.WeatherRefresh.pull(this@MainActivity, liveWeather, reports["weather"].orEmpty())' in w
    assert "LiveWeather.fetch(this@MainActivity)" in w, "实况秒更必须保留，且仍由主页带 Context 直抓"
    assert 'reports = reports + ("weather" to r.reportUri)' in w, "必须把新报告 URI 写回，WebView 才重载"
    assert "r.live?.let { now -> liveWeather = now; liveWeatherTick++ }" in w
    assert "Toast.makeText(this@MainActivity, r.toast, Toast.LENGTH_LONG)" in w
    # 同一主线程帧：先更新 reports，再发布实况 tick；否则 tick 单独触发会画旧页。
    assert w.index('reports = reports + ("weather" to r.reportUri)') < w.index("liveWeatherTick++")
    assert "LiveWeatherInject" not in w, "抓取层不直接操作 WebView"


def _assert_weather_dual(w, impl=None):
    _assert_weather_main(w)
    _assert_weather_core(_helper() if impl is None else impl)


def test_weather_pull_refreshes_report_as_well_as_live_weather():
    w, impl = _weather(), _helper()
    _assert_weather_dual(w, impl)
    # 故障注入：任一半（报告重读/等回写/回写/实况发布/诚实结果）被撤回必红。
    for old_s, new_s in (
        ('CloudData.loadReportHtml(ctx, "weather", preferFresh = true)', '""'),
        ("val html = reportDeferred.await()", 'val html = ""'),
    ):
        broken = impl.replace(old_s, new_s)
        assert broken != impl
        with pytest.raises(AssertionError):
            _assert_weather_dual(w, broken)
    for old_s, new_s in (
        ('reports = reports + ("weather" to r.reportUri)', 'Unit'),
        ("liveWeatherTick++", "Unit"),
    ):
        broken = w.replace(old_s, new_s)
        assert broken != w
        with pytest.raises(AssertionError):
            _assert_weather_dual(broken, impl)
    # 行为模型：实况旧签名不变时，旧文案只说实况；新实现把报告的「旧/新」单独说清。
    def old_toast(same):
        return "实况无变化（12:32 已核对）" if same else "实况已更新 12:32"
    def new_toast(same, report_advanced):
        live = "实况无变化（12:32 已核对）" if same else "实况已更新 12:32"
        report = "报告已更新到最新（2026-12-28 12:31）" if report_advanced else "报告已是最新（2026-12-28 12:31）"
        return live + " · " + report
    assert "报告" not in old_toast(True), "旧实现根因：实况不变化即短 Toast 结束，报告没被检查"
    assert "报告已更新" in new_toast(True, True)
    assert "报告已是最新（2026-12-28 12:31）" in new_toast(True, False)


class _PageRaceModel:
    """与 whenPageReady/onPageFinished/get 的栅栏同语义。"""
    def __init__(self, uri):
        self.uri, self.uri_loaded, self.ready, self.pending, self.shown = uri, uri, True, None, []
    def load(self, uri):
        self.uri_loaded, self.ready, self.uri = uri, False, uri
    def schedule(self, expected, action):
        if self.ready and (not expected or self.uri_loaded == expected):
            action()
        else:
            self.pending = action
    def finish(self):
        self.ready = True
        if self.pending:
            cb, self.pending = self.pending, None
            cb()


def test_live_strip_survives_report_reload_and_keeps_no_reload_path():
    get_body = _between(POOL, "fun get(key: String, uri: String)", "return web")
    assert "pageReady.remove(key)" in get_body and get_body.index("pageReady.remove(key)") < get_body.index("web.loadUrl(uri)")
    assert "fun whenPageReady(key: String, expectedUri: String, action: (WebView) -> Unit)" in POOL
    assert "pendingPageReady[key] = action" in POOL, "重载中只暂存，不能立即画旧 DOM"
    assert "pendingPageReady.remove(key)" in POOL
    assert "runCatching { action(view) }" in POOL, "实况条临时提示失败不得影响报告"
    assert "pageReady.clear()" in POOL and "pendingPageReady.clear()" in POOL, "销毁池不得残留回调"
    old, new, now = "file:///w.html?v=08:35", "file:///w.html?v=12:31", "now"
    # 父层先收到 tick，子层尚未 get：expected 已是新 URI，loaded 仍旧 → 必须等。
    m = _PageRaceModel(old + "&ready")
    m.schedule(new, lambda: m.shown.append((m.uri_loaded, now)))
    m.load(new); m.finish()
    assert m.shown == [(new, now)], "新报告就绪后实况条应恰好注入一次"
    # 子层先 get(new) 尚未完成：ready 被清除 → 暂存到 finish。
    m = _PageRaceModel(old + "&ready"); m.load(new)
    m.schedule(new, lambda: m.shown.append((m.uri_loaded, now)))
    m.finish()
    assert m.shown == [(new, now)]
    # 报告已最新（同 URI 且已就绪）：保留原即时注入，无需无谓等。
    m = _PageRaceModel(new); m.schedule(new, lambda: m.shown.append((m.uri_loaded, now)))
    assert m.shown == [(new, now)]
    # 反例：旧实现 tick 立即画旧 DOM，随后 load(new) 冲掉 → 用户看不到本次 3 秒提示。
    m = _PageRaceModel(old); m.shown.append((m.uri_loaded, now)); m.load(new); m.finish()
    assert m.shown == [(old, now)] and all(u != new for u, _ in m.shown)


def test_results_injects_via_fence_and_consumes_only_once():
    assert 'activePool.whenPageReady("weather", reports["weather"].orEmpty())' in RESULTS
    assert "LiveWeatherInject.inject(web, now, dark)" in RESULTS
    assert "liveWeatherTick > liveWeatherConsumedTick" in RESULTS
    assert "onLiveWeatherConsumed(liveWeatherTick)" in RESULTS
    assert 'activePool.get("weather", "")' not in RESULTS, "禁止绕过页面就绪栅栏直接画旧页"
