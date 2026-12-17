# -*- coding: utf-8 -*-
"""守卫：2026-11-28 用户拍板的刷新分工。

- 天气：APP 直抓 gd121 实况秒级更新（LiveWeather + LiveWeatherInject），不走云端重算；
- ETF/机票：下拉手势禁用，数据由 GitHub Actions 定时拉取（ETF 每天1次、机票每天3次）；
- 更新时间戳防呆：数据未变不许前进（stamp_update_time.py 比 git HEAD 内容）。
"""
from _screens_src import screens_src
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
LW = APP / "data" / "LiveWeather.kt"
INJ = APP / "ui" / "LiveWeatherInject.kt"
SCREENS = screens_src()
MAIN = APP / "MainActivity.kt"
STAMP = ROOT / "backend" / "scripts" / "shared" / "stamp_update_time.py"


def test_live_weather_fetches_gd121_both_points():
    assert LW.exists(), "缺 LiveWeather.kt（天气实况秒级直抓层）"
    s = LW.read_text(encoding="utf-8")
    assert "wxc.gd121.cn" in s, "必须走 gd121 广东气象境内节点"
    assert "114.50123" in s and "22.70081" in s, "缺 home 示范花园2栋点位"
    assert "114.503388" in s and "22.655012" in s, "缺 ride 示范绿道点位"
    assert "sk_ss_wp" in s, "十分钟平均风必须用 sk_ss_wp（不是瞬时风）"
    # JSONP 回调名随请求变化（getdata/jsonp），不能写死前缀。
    assert "indexOf('(')" in s and "lastIndexOf(')')" in s, "JSONP 必须按首括号提取，不能写死回调名"
    assert "connectTimeout = 2_000" in s and "readTimeout = 3_000" in s, "秒级刷新必须短超时"
    assert "coroutine" in s.lower() or "async" in s, "两点位应并发抓取"


def test_live_weather_injection_is_idempotent_and_themed():
    assert INJ.exists(), "缺 LiveWeatherInject.kt（实况条注入层）"
    s = INJ.read_text(encoding="utf-8")
    assert "hd-live-strip" in s, "实况条必须有固定 id，重复注入不叠加"
    assert "getElementById" in s, "必须先查已存在节点再更新（幂等）"
    assert "evaluateJavascript" in s, "必须走 JS 注入，不改缓存 HTML（避免 mtime 变化整页重载）"
    assert "dark" in s, "实况条配色必须跟随系统主题"
    assert "实况秒更" in s, "必须标明这是秒更实况，与整页更新时间区分"


def test_etf_flight_pull_refresh_enabled():
    s = SCREENS
    assert "refreshEnabled:" in s, "ReportPage 缺 refreshEnabled 参数"
    # A83（2026-12-01 用户拍板）：ETF 下拉刷新回归——用户实测"ETF 下拉没反应"
    # 与"要求回归"不符。天气/ETF/机票三页统一允许下拉，均只重拉云端已有报告，
    # 不触发云端重算、不发信、不改戳（A25 老边界仍守）。天气秒级直抓不变。
    assert "refreshEnabled = true" in s, "三页报告下拉必须全部启用（A83 ETF 回归）"
    assert "A79" in s and "A83" in s, "A79/A83 依据标注缺失"
    assert "currentRefreshEnabled" in s, "下拉手势必须检查 refreshEnabled 门禁"
    assert "onReportRefresh(if (page == 3) flightActiveKey else REPORT_KEYS[page - 1])" in s, \
        "刷新回调必须带动态 key（返程/去程）"


def test_results_screen_receives_live_weather():
    s = SCREENS
    assert "liveWeather:" in s, "ResultsScreen 缺 liveWeather 参数"
    assert "LaunchedEffect(liveWeather)" in s, "实况变化必须触发注入"
    assert "LiveWeatherInject.inject" in s, "必须把实况注入到 weather WebView"
    m = MAIN.read_text(encoding="utf-8")
    assert "liveWeather = liveWeather" in m, "MainActivity 必须把实况状态传给 ResultsScreen"
    assert "LiveWeather.fetch()" in m, "MainActivity 天气下拉必须调用直抓"


def test_stamp_guard_keeps_time_when_data_unchanged():
    s = STAMP.read_text(encoding="utf-8")
    assert "committed_html" in s and "git" in s, "必须对比 git HEAD 已提交报告"
    assert "normalize" in s, "必须抹掉时间戳后比全文"
    assert "guard" in s, "必须有防呆开关（workflow 启用、本地发布可关）"
    assert "数据未变,防呆保持" in s, "防呆生效时须有可见日志"


def test_extract_stamp_has_second_capture_group():
    """防呆依赖 extract_stamp 取 m.group(2)，正则必须有 2 个捕获组。
    2026-11-28 独立审查抓到：只有 1 组时云端盖章必崩 IndexError。"""
    import sys
    sys.path.insert(0, str(STAMP.parent))
    import stamp_update_time as sut
    assert sut.STAMP_RE.groups == 2, "STAMP_RE 必须有 2 个捕获组（前缀 + 时间值）"
    html = '<div>更新时间：2026-11-28 13:48 · 深圳 → 哈尔滨</div>'
    assert sut.extract_stamp(html) == '2026-11-28 13:48', "extract_stamp 必须正确取到时间值"
