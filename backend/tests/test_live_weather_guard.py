import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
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
    # A262（2026-12-17 用户拍板）：公开 APK 绝不硬坐标/真 key，改本机导入。
    for leaked in ("114.50123", "22.70081", "114.503388", "22.655012"):
        assert leaked not in s, f"公开源码不得残留近似真坐标 {leaked}"
    assert "LiveWeatherConfig.current(ctx)" in s, "实况必须读本机导入配置"
    assert "fetchRaNow(cfg.homeLat, cfg.homeLon, cfg.raAk, cfg.raNano)" in s, \
        "Ra 湿度必须带本机导入的 ak/nano"
    assert "sk_ss_wp" in s, "十分钟平均风必须用 sk_ss_wp（不是瞬时风）"
    # JSONP 回调名随请求变化（getdata/jsonp），不能写死前缀。
    assert "indexOf('(')" in s and "lastIndexOf(')')" in s, "JSONP 必须按首括号提取，不能写死回调名"
    assert "connectTimeout = 2_000" in s and "readTimeout = 3_000" in s, "秒级刷新必须短超时"
    assert "coroutine" in s.lower() or "async" in s, "两点位应并发抓取"


def test_live_weather_config_is_local_only_and_city_placeholder():
    """A262：真坐标/key 只能本机导入，公开源码只有城市级占位。"""
    cfg = APP / "data" / "LiveWeatherConfig.kt"
    assert cfg.exists(), "缺 LiveWeatherConfig.kt（本机坐标/key 存储层）"
    s = cfg.read_text(encoding="utf-8")
    for leaked in ("114.50123", "22.70081", "114.503388", "22.655012"):
        assert leaked not in s, f"本机配置层不得内置近似真坐标 {leaked}"
    assert "getSharedPreferences" in s, "本机配置必须只存 SharedPreferences（不上传）"
    assert "fun savePoints(" in s, "必须支持 APP 内输入面板直接保存真坐标/key"
    assert "fun clear(ctx: Context)" in s, "必须支持一键还原占位"
    assert "PLACEHOLDER_LAT" in s and "PLACEHOLDER_LON" in s, "缺城市级占位坐标"
    assert "YOUR_QWEATHER_KEY" in s and "YOUR_QWEATHER_NANO_ID" in s, "缺占位 key"
    ui = SCREENS
    # A266（2026-12-18）：真值入口从天气页收敛到首页「本机真值设置」独立页，
    # 消除报告浏览时的误触。断言对象从「天气页」改为「独立页 + 首页入口 + 天气页无残留」。
    lc = APP / "ui" / "ScreensLocalConfig.kt"
    assert lc.exists(), "缺本机真值设置独立页 ScreensLocalConfig.kt"
    cfg_ui = lc.read_text(encoding="utf-8")
    cfg_ctrl = _app_src_mod.read("presentation/config/LocalConfigController.kt")
    assert "LiveWeatherConfig.savePoints" in cfg_ctrl, "独立页缺 APP 内输入保存调用"
    assert "LiveWeatherConfig.current" in cfg_ctrl, "独立页缺当前值预填（编辑态）"
    assert "OutlinedTextField" in cfg_ui, "独立页输入面板必须有输入框"
    assert "清除本机配置" in cfg_ui and "确认清除本机真值" in cfg_ui, \
        "独立页清除需二次确认（A266 用户拍板）"
    assert "天气真坐标" in cfg_ui and "未配置" in cfg_ui and "已配置" in cfg_ui, \
        "独立页须显示分区状态标签"
    # A268：标题/副标题对比度。未显式设色的 Text 继承 LocalContentColor，在深色卡片上偏暗
    # （用户实机截图反馈）。卡片标题、副标题、ConfigTopBar 三处都必须显式 onSurface。
    assert "Text(title, fontWeight = FontWeight.SemiBold, color = cs.onSurface)" in cfg_ui, \
        "配置卡片标题必须显式 onSurface，否则深色卡片上对比度低（A268）"
    assert cfg_ui.count("color = MaterialTheme.colorScheme.onSurface") >= 2, \
        "标题栏与说明文字须显式高对比色（A268）"
    # 首页必须有可见入口；天气报告页不得再残留小字热区。
    home = (APP / "ui" / "ScreensHome.kt").read_text(encoding="utf-8")
    hub = (APP / "ui" / "ScreensCategory.kt").read_text(encoding="utf-8")
    assert "数据导入与配置" in home, "首页设置·本机大类入口须提示数据导入与配置"
    assert "3 -> { // 设置 · 本机" in home, "设置·本机大类入口必须有图标（kind=3 分支）"
    assert 'HubItem("导", "数据导入与配置", "天气坐标 · 财务真数据"' in hub, \
        "设置·本机大类缺数据导入与配置入口（A266→A267 更名）"
    assert "真坐标·点按还原" not in ui and "输入本机坐标" not in ui, \
        "天气报告页不得残留易误触的小字入口（A266）"
    assert "weatherImportLauncher" not in ui, "APP 内输入版不应再残留系统文件选择器"


def test_cloud_weather_scripts_have_no_near_real_points_or_place_names():
    """A262：云端脚本公开默认也必须是城市级占位，真坐标只走 Secrets 注入。"""
    wx = ROOT / "backend" / "scripts" / "weather"
    # 注入器本身是代码（不含真值），必须入库；曾被 **/*secret* 误伤导致 CI 导入失败。
    injector = wx / "weather_secrets.py"
    assert injector.exists(), "weather_secrets.py 必须入库（仅代码，无真值）"
    gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "!backend/scripts/weather/weather_secrets.py" in gi, \
        ".gitignore 必须显式放行 weather_secrets.py（weather_secrets.json 仍排除）"
    names = ("weather_data.py", "weather_gd.py", "weather_report_html.py",
             "build_report.py", "remind.py")
    for name in names:
        s = (wx / name).read_text(encoding="utf-8")
        for leaked in ("114.50123", "22.70081", "114.503388", "22.655012",
                       "示范绿道", "示范花园", "滨海"):
            assert leaked not in s, f"{name} 不得残留近似真值/地点 {leaked}"
    data = (wx / "weather_data.py").read_text(encoding="utf-8")
    assert 'weather_secrets.point("ride"' in data and 'weather_secrets.point("home"' in data, \
        "云端坐标必须走 Secrets 注入层"
    assert "23.1100" in data and "114.4200" in data, "缺城市级占位坐标"


def test_live_weather_injection_is_idempotent_and_themed():
    assert INJ.exists(), "缺 LiveWeatherInject.kt（实况条注入层）"
    s = INJ.read_text(encoding="utf-8")
    assert "hd-live-strip" in s, "实况条必须有固定 id，重复注入不叠加"
    assert "getElementById" in s, "必须先查已存在节点再更新（幂等）"
    assert "evaluateJavascript" in s, "必须走 JS 注入，不改缓存 HTML（避免 mtime 变化整页重载）"
    assert "dark" in s, "实况条配色必须跟随系统主题"
    assert "实况秒更" in s, "必须标明这是秒更实况，与整页更新时间区分"


def test_live_strip_auto_dismiss_after_3s():
    """A311/A312（2026-12-21 用户拍板）：秒更条无操作 3s 后自动淡出移除。
    Material Design Snackbar 常规 4–10s；用户明确要求 3s（与撤销条 3.5s 同档），以用户拍板为准。"""
    import re
    s = INJ.read_text(encoding="utf-8")
    m = re.search(r"setTimeout\(dismiss,\s*(\d+)\)", s)
    assert m, "秒更条缺自动收起 setTimeout(dismiss, N)"
    ms = int(m.group(1))
    assert 2000 <= ms <= 10000, f"停留 {ms}ms 超出合理区间 2–10s"
    assert ms == 3000, f"用户拍板 3s 淡出，实际 {ms}ms"
    assert "el.style.opacity = '0'" in s and "translateY(-6px)" in s, "移除前必须淡出+上移，禁止硬切"
    assert "removeChild(el)" in s, "淡出后必须从 DOM 移除，不能只隐藏"
    assert "transition:opacity 220ms ease" in s, "须有淡出过渡"


def test_live_strip_click_dismiss_and_timer_reset():
    """点击立即收起；重复下拉必须清旧计时器，避免上一次 timer 提前收起新内容。"""
    s = INJ.read_text(encoding="utf-8")
    assert "el.onclick = dismiss" in s, "点击秒更条须立即收起"
    assert "window.hdLiveStripTimer" in s, "计时器必须挂在 window 上跨注入可见"
    assert "if(window.hdLiveStripTimer){ clearTimeout(window.hdLiveStripTimer)" in s, \
        "重复注入须清旧计时器，否则上一次 timer 会提前收起新内容"
    assert "el.style.opacity = '1'" in s and "translateY(0)" in s, \
        "重复注入须重置淡入态（上次点击/淡出后 opacity 仍是 0）"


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
    assert "LaunchedEffect(liveWeatherTick)" in s, "实况注入必须由递增 tick 触发（非 data class 内容）"
    assert "LiveWeatherInject.inject" in s, "必须把实况注入到 weather WebView"
    m = _app_src_mod.activity_all()
    assert "liveWeather = c.liveWeather" in m, "MainActivity 必须把实况状态传给 ResultsScreen"
    assert "LiveWeather.fetch(activity)" in m, "MainActivity 天气下拉必须传 Context 直抓"


def test_live_strip_only_on_pull_not_navigation():
    """A312b（2026-12-21 用户拍板）：秒更条只在下拉成功抓取时弹，
    任何跳转/点击/重组都不得凭残留 liveWeather 再弹。用提升态消费位锁死。"""
    s = SCREENS
    assert "liveWeatherTick > liveWeatherConsumedTick" in s, \
        "只有 tick 前进（下拉）才注入，跳转/点击 tick 未变不得弹"
    assert "onLiveWeatherConsumed(liveWeatherTick)" in s, \
        "注入后必须回写消费位，防重挂载重放同一 tick"
    assert "liveWeatherConsumedTick: Int = 0" in s, "ResultsScreen 缺消费位参数"
    m = _app_src_mod.activity_all()
    assert "liveWeatherTick++" in m, "每次下拉成功抓取必须递增 tick（第二次拉也要弹）"
    assert "liveWeatherConsumedTick = c.liveWeatherConsumedTick" in m, \
        "MainActivity 必须传消费位给 ResultsScreen（提升态跨重组保留）"
    assert "onLiveWeatherConsumed = { c.liveWeatherConsumedTick = it }" in m, \
        "消费位回写必须提升回 MainActivity，不能被 ResultsScreen 局部 remember 吞掉"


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
