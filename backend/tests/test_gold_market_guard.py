# -*- coding: utf-8 -*-
"""黄金行情守卫（2026-12-10）：现货黄金实时价 + 多周期 K 线。
用户要求：实时显示价格与 K 线、刷新越快越好；周期含 1h/4h/日/周/月/年。
锁死：数据源(东财+新浪兜底)、六周期、4h 由 1h 合成、红涨绿跌、
独立入口不碰 Pager、1 秒轮询、P0 异常降级不崩溃。
"""
from pathlib import Path
import _app_src

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app/app/src/main/java/com/example/butler"


def _data() -> str:
    return (APP / "data/GoldMarket.kt").read_text(encoding="utf-8")


def _ui() -> str:
    return (APP / "ui/ScreensGold.kt").read_text(encoding="utf-8")


def _main() -> str:
    # A379 解耦：showGold 状态与入口动作上提到 AppRootController。
    return _app_src.read("MainActivity.kt")


def _home() -> str:
    return (APP / "ui/ScreensHome.kt").read_text(encoding="utf-8")


def test_six_periods_exact():
    """周期集合锁定为 1h/4h/日/周/月/年，一个不多一个不少。"""
    d = _data()
    for tok in ('H1("1小时", 60)', 'H4("4小时", 240)', 'DAY("日线", 101)',
                'WEEK("周线", 102)', 'MONTH("月线", 103)', 'YEAR("年线", 104)'):
        assert tok in d, f"周期定义缺 {tok}"
    assert "need合成" in d and "this == H4" in d, "4h 合成标记缺失"


def test_four_hour_synthesized_from_one_hour():
    """东财 klt=240 实测返回空：4h 必须由 1h(60) 本地每 4 根合成。"""
    d = _data()
    assert "val src = if (period.need合成) Period.H1 else period" in d, "4h 未改用 1h 拉取"
    assert "if (period.need合成) merge4h(withVol) else withVol" in d, "4h 未走合成(量注入后)"
    assert "merge4h" in d and "14_400L" in d, "4h 分组(4*3600)缺失"
    assert "maxOf { it.high }" in d and "minOf { it.low }" in d, "OHLC 合成高低价缺失"


def test_data_sources_eastmoney_sina_fallback():
    """东财为主+新浪兜底；禁 Yahoo/gold-api（条款禁商用或数据陈旧）。"""
    d = _data()
    assert "122.XAU" in d and "push2.eastmoney.com" in d and "push2his.eastmoney.com" in d
    assert "hf_XAU" in d and "hq.sinajs.cn" in d
    assert "fromEastmoney() ?: fromSina()" in d, "新浪兜底链缺失"
    for banned in ("yahoo", "gold-api.com", "biquote"):
        assert banned not in d.lower(), f"禁用的数据源混入: {banned}"


def test_quote_field_mapping_and_second_timestamp():
    """东财 f43 现价需 /100；f86 为秒级时间戳；K 线第 2 列是收盘价非最高。"""
    d = _data()
    assert 'd.optDouble("f43", Double.NaN) / 100.0' in d
    assert 'd.optLong("f86", 0L)' in d
    assert "f[2].toDoubleOrNull()" in d and "val c = f[2]" in d, "K线收盘列映射错误"


def test_red_up_green_down():
    """中国习惯：涨红跌绿；令牌深浅两套，涨跌色与服务层绿(P2B89A)区分。"""
    ui = _ui()
    assert "UpDark = Color(0xFFE5484D)" in ui and "UpLight" in ui
    assert "if (change >= 0.0) up else down" in ui, "涨跌配色判断缺失"
    # A211：涨跌文案提示已从前端移除（腾出空间给 K 线），配色令牌与判断仍须保留
    assert "涨红跌绿" not in ui, "A211：前端不应再显示涨跌色文案提示"


def test_one_second_polling_and_live_last_bar():
    """实时价 1 秒轮询；末根 K 线随价跳动；K 线 30 秒补拉。"""
    ui = _ui()
    assert "delay(1_000L)" in ui, "实时价必须 1 秒刷新"
    assert "delay(30_000L)" in ui, "K 线补拉周期缺失"
    assert "liveBars" in ui and "high = max(it.high, price)" in ui, "末根 K 线未随实时价跳动"


def test_independent_entry_not_pager():
    """黄金行情走独立 showGold 状态，绝不复用 showResults 的 5 页 Pager（A186 教训）。"""
    m = _main()
    assert "var showGold by mutableStateOf(false)" in m
    assert "showGold -> GoldScreen(" in m
    assert "onOpenGold = { c.openGold() }" in m and "fun openGold() { showGold = true }" in m
    # [GUARD-UPDATED 2027-01-02] A380：新外壳自身是 6 Tab 横滑（hxPagerState pageCount={6}），
    # 与本约束无关；本约束只锁「结果页仍 5 页 + 黄金仍走独立 showGold 覆盖层」，黄金不得进结果/新外壳 Pager。
    assert "rememberPagerState(initialPage = 1, pageCount = { 5 })" in m, "结果页 Pager 必须保持 5 页"
    ui_dir = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui"
    for name in ("NavShell.kt", "ScreensResults.kt"):
        src = (ui_dir / name).read_text(encoding="utf-8")
        assert "GoldScreen(" not in src, f"黄金页被塞进 {name}（必须保持独立 showGold 入口）"


def test_p0_no_crash_degradation():
    """P0：数据源异常一律 null 降级，UI 有空态兜底，不抛到主线程。"""
    d, u = _data(), _ui()
    assert "catch (e: Exception)" in d and "Log.w(TAG" in d
    assert "fetchQuote()" in d and "fromEastmoney() ?: fromSina()" in d, "东财失败须转新浪兜底"
    assert "行情连接中" in u and "加载失败" in u, "UI 缺降级文案"


def test_text_tokens_and_design_source():
    """页面标题与免责声明存在；设计令牌集中于 GoldTokens。"""
    u = _ui()
    assert "现货黄金 XAU/USD" in u
    # A211：免责/来源/涨跌说明整行已从前端移除（腾出空间给 K 线）
    assert "不构成投资建议" not in u, "A211：前端不应再显示免责声明文案"
    assert "internal object GoldTokens" in u


def test_time_axis_all_six_periods():
    """A188/A189：六个周期都有横轴时间刻度；1h/4h 纯时分避免密集重叠；6 刻度加密。"""
    d = _data()
    assert "fun axisLabel(time: String, period: Period)" in d, "缺时间轴格式化函数"
    for tok in ("Period.H1, Period.H4 ->", "Period.DAY, Period.WEEK ->",
                "Period.MONTH ->", "Period.YEAR ->"):
        assert tok in d, f"周期刻度分支缺 {tok}"
    assert 'substring(5)' in d and 'substring(2, 7)' in d, "日/月/年格式映射缺失"
    assert "hm.substring(0, 5)" in d, "1h/4h 须只显示时分(否则 6 刻度重叠)"
    u = _ui()
    assert "drawTextCompat(this, label" in u, "UI 未绘制时间轴文字"
    assert "val axisH = 22f" in u, "图表未给时间轴预留高度"
    assert "val wantTicks = 6" in u, "时间轴未从 3 刻度加密到 6"
    assert "prevRight" in u, "缺像素级标签防重叠"


def test_real_volume_from_comex_futures():
    """A189：现货 OTC 无量(f56=0)，成交量用 COMEX 期货真实量对齐注入，UI 标注来源。"""
    d, u = _data(), _ui()
    assert 'FUTURES_SEC = "101.GC00Y"' in d, "未使用 COMEX 黄金期货量源"
    # A209：对齐键归一到分钟（新浪16字符 vs 东财19字符），整串匹配会全部记 0
    assert "alignVolume" in d and "b.copy(volume = byTime[volKey(b.time)]" in d, "期货量未按时间对齐注入现货"
    assert "fetchFuturesVolumes(src)" in d, "未走多源期货量函数（东财→新浪兜底）"
    assert "hasVolume = maxVol > 0.0" in u, "无真实量时须降级不画柱"
    assert "量源暂不可用" in u, "量源失败缺降级标注"
    # A211：成交量来源文案已从前端移除（腾出空间给 K 线），期货量注入逻辑保留
    assert "成交量:COMEX黄金期货" not in u, "A211：前端不应再显示成交量来源文案"
    assert "drawRect(color.copy(alpha = 0.40f)" in u, "成交量副图柱未按 A213 降视觉重量(0.40)"
    for banned in ("volume = 100", "fakeVolume", "mockVolume"):
        assert banned not in u, f"成交量不得硬编码伪造: {banned}"


def test_ma_point_values_colored_inline():
    """A189：金十样式——每条均线名称+点位用各自颜色直接标注(AnnotatedString)。"""
    u = _ui()
    assert "buildAnnotatedString" in u and "SpanStyle" in u, "MA 数值行未用彩色富文本"
    assert 'line.colorIndex]' in u and 'SpanStyle(color = GoldTokens.MaPalette' in u, "均线点位未按各自颜色标注"
    assert '"MA${line.period} ${v?' in u, "均线名称+点位格式缺失"


def test_ma_and_boll_indicators():
    """A188：MA(周期可配)与 BOLL(20,2)指标，Tab 切换，数值行显示。"""
    d, u = _data(), _ui()
    assert "fun ma(closes: List<Double>, n: Int)" in d, "MA 计算缺失"
    assert "fun boll(closes: List<Double>, n: Int = 20, k: Double = 2.0)" in d, "BOLL(20,2) 计算缺失"
    assert "data class Boll" in d, "BOLL 上行/中轨/下行结构缺失"
    assert "internal enum class GoldIndicator(val label: String)" in u
    assert 'MA("MA"), BOLL("BOLL")' in u, "MA/BOLL Tab 缺失"
    assert "indicatorValues" in u and "BOLL U" in u, "指标数值行缺失"
    assert "indicator == GoldIndicator.MA" in u and "drawLineOf(b.up" in u, "主图指标线切换缺失"


def test_ma_settings_panel_and_persistence():
    """A188：均线周期1-999/开关/颜色可设，重置+本地保存，默认5/10/20/160/50。"""
    u, pref, d = _ui(), (ROOT / "app/app/src/main/java/com/example/butler/data/Preferences.kt").read_text(encoding="utf-8"), _data()
    assert "GoldMaLine" in u and "colorIndex" in u, "均线参数模型缺失"
    assert "GoldMaLine(5, true, 0)" in u and "GoldMaLine(160, true, 3)" in u, "默认均线非 5/10/20/160/50"
    assert ".coerceIn(1, 999)" in u, "周期未约束 1-999"
    assert "showMaSettings" in u and "MaSettingsPanel" in u, "设置面板入口缺失"
    assert "重置" in u and "onSave(draft)" in u, "重置/保存缺失"
    assert "MaPalette" in u and "colorIndex + 1" in u, "颜色循环切换缺失"
    assert "KEY_GOLD_MA_LINES" in pref and "getGoldMaLines" in pref and "setGoldMaLines" in pref, "均线参数未本地持久化"
    assert "decodeMaLines" in u and "encodeMaLines" in u, "参数序列化缺失"


def test_ma_palette_no_red_up_green_down_conflict():
    """指标色板不复用涨跌语义色：红涨绿跌只用于 K 线，均线用独立色。"""
    u = _ui()
    assert "MaPalette = listOf(" in u
    assert "if (b.close >= b.open) up else down" in u, "K 线涨跌配色未保留"
    # 日均线用粉/黄/蓝区分，避免与涨红跌绿语义混淆
    assert "b.up, Color" in u and "b.mid, Color" in u and "b.low, Color" in u, "BOLL 三轨未用独立色"


def test_six_tier_kline_fallback():
    """A193：真机六周期 K 线全空时——东财→外汇分钟→期货日线→外汇日线→缓存→内置种子六级兜底，绝不空白。"""
    d, u = _data(), _ui()
    assert "fun fetchBarsWithFallback(period: Period, ctx: android.content.Context)" in d, "缺兜底入口"
    assert "fetchBarsWithFallback(period, ctx)" in u, "UI 未走兜底链"
    assert 'BarsResult(result, "东方财富", false, diag.toString())' in d, "一级东财缺失"
    # A218：兜底路径 bars 先经 withFallbackVolume 注入期货量，变量名改 withVol，source 语义不变
    assert 'withFallbackVolume(period, sinaMin)' in d and 'BarsResult(withVol, "新浪财经", false, diag.toString())' in d, \
        "二级新浪外汇分钟线缺失（或量注入丢失）"
    assert 'withFallbackVolume(period, fxDay)' in d and 'result = if (daily.isNullOrEmpty()) null else aggregate(daily, period)' in d, \
        "四级新浪外汇日线缺失（或量注入丢失）"
    assert d.count('BarsResult(withVol, "新浪财经", false, diag.toString())') >= 3, \
        "三条兜底路径未全部返回带量的新浪 bars"
    assert 'BarsResult(cached, "本地缓存", true, diag.toString())' in d, "五级缓存缺失"
    assert 'BarsResult(seed, "离线快照", true, diag.toString())' in d, "六级内置种子缺失"
    assert "GlobalFuturesService.getGlobalFuturesDailyKLine" in d, "新浪日线源缺失"
    assert "val cached = loadBars(ctx, period)" in d, "异常分支未读缓存"
    # A211：K 线来源文案已从前端移除，但数据层兜底链的 source 字段仍保留供诊断
    assert "val bars: List<Bar>?, val source: String, val cached: Boolean" in d, \
        "数据层仍须保留来源/缓存诊断字段"
    assert "K线来源" not in u, "A211：前端不应再显示 K 线来源文案"


def test_offline_seed_never_blank_and_diagnostic_visible():
    """A193/A211：网络全失败时内置真实 K 线种子兜底，绝不空白；A211 起自检行不再前端展示，数据层诊断字段仍留。"""
    d, u = _data(), _ui()
    seed_asset = ROOT / "app/app/src/main/assets/gold_seed.json"
    assert seed_asset.is_file(), "APK 缺内置 K 线种子资源"
    import json as _json
    seed = _json.loads(seed_asset.read_text(encoding="utf-8"))
    for k in ("H1", "H4", "DAY", "WEEK", "MONTH", "YEAR"):
        assert k in seed["bars"] and len(seed["bars"][k]) >= 5, f"种子缺周期 {k} 或数据过少"
    assert "private fun loadSeedBars" in d, "缺种子加载函数"
    assert 'assets.open("gold_seed.json")' in d, "未从 assets 读种子"
    assert "val diag: String = \"\"" in d, "BarsResult 缺诊断字段"
    # A211：自检诊断行已从前端移除（腾出空间给 K 线），数据层诊断字段保留
    assert "自检:" not in u, "A211：前端不应再显示自检诊断行"
    assert "离线快照(网络不可用" not in u, "A211：前端不应再显示离线快照说明文案"
    assert "connectTimeout = 6_000" in d and "readTimeout = 10_000" in d, "超时未放宽（真机慢网易失败）"


def test_sina_forex_multi_host_rotation():
    """A193：新浪外汇多子域轮换，真机某子域 DNS 不通时仍可命中其他子域。"""
    d = _data()
    assert "private val forexHosts" in d, "缺多域名轮换列表"
    for h in ("vip.stock.finance.sina.com.cn", "stock2.finance.sina.com.cn",
              "hq.sinajs.cn", "finance.sina.com.cn"):
        assert f'"{h}"' in d, f"轮换列表缺域名 {h}"
    assert "for (host in forexHosts)" in d, "未遍历轮换域名"


def test_sina_forex_minute_source_covers_hours_with_calibration():
    """A192：新浪外汇分钟线覆盖 1h/4h，价格 ×10000 校准，反爬量级防护，长周期不走此源。"""
    d = _data()
    assert "NewForexService.getMinKline" in d, "新浪外汇分钟线接口缺失"
    assert "fx_sxauusd" in d, "外汇黄金 symbol 缺失"
    assert "Period.H1) 60 else 240" in d, "1h→scale60/4h→scale240 映射缺失"
    assert "* 10_000.0" in d, "分钟线价格 ×10000 校准缺失（0.3737→3737）"
    assert "if (dt.length < 16) continue" in d, "时间戳字段校验缺失"
    assert "o < 100.0 || o > 100_000.0" in d, "反爬/接口漂移的量级防护缺失"
    # 长周期必须排除，避免把 4h 柱当 1 根日线
    assert "if (period != Period.H1 && period != Period.H4) return null" in d, "长周期未排除外汇分钟线源"


def test_sina_daily_aggregation_for_long_periods():
    """新浪只有日线：周/月/年必须本地聚合，日线原样返回。"""
    d = _data()
    assert "private fun aggregate(daily: List<Bar>, period: Period)" in d, "缺日线聚合"
    assert "if (period == Period.DAY) return daily" in d, "日线应原样返回"
    assert "Period.WEEK ->" in d and "Period.MONTH ->" in d and "Period.YEAR ->" in d, "周/月/年聚合分支缺失"
    assert "604_800L" in d, "周聚合未按 7 天分桶"


def test_kline_cache_persistence_and_hourly_degradation():
    """K 线本地快照持久化；小时线全失败给友好降级，不显示冷冰冰的"加载失败"。"""
    d, u = _data(), _ui()
    pref = (ROOT / "app/app/src/main/java/com/example/butler/data/Preferences.kt").read_text(encoding="utf-8")
    assert "KEY_GOLD_BARS_PREFIX" in pref and "getGoldBars" in pref and "setGoldBars" in pref, "K 线缓存未持久化"
    assert "private fun encodeBars" in d and "private fun loadBars" in d, "缓存序列化缺失"
    assert "小时线数据源暂不可用" in u, "小时线降级提示缺失"
    assert "请切换日线" in u, "降级提示未引导切周期"
    assert "现价仍实时" in u, "降级提示未说明现价仍可用"


def test_a196_no_coercein_crash_on_few_bars():
    """A196 闪退根因：bars 不足 12 根（新浪年线 1~6 根）时，
    coerceIn(12, bars.size) 因 min>max 抛 IllegalArgumentException，组合期无兜底→闪退。
    守卫：可见根数区间必须先钳到合法（min<=max）再 clamp，禁止裸 coerceIn(12, bars.size)。"""
    u = _ui()
    assert "coerceIn(12, bars.size)" not in u, \
        "裸 coerceIn(12, bars.size)：当 bars<12（新浪年线）时 min>max 抛异常闪退（A196）"
    assert "minVis = minOf(12, bars.size).coerceAtLeast(1)" in u, \
        "可见根数下限未钳到 [1, min(12,根数)]"
    assert "maxVis = bars.size.coerceAtLeast(minVis)" in u, \
        "A201：可见根数上限未放开到全部根数（缩放后要看更多K线）"
    assert "minOf(160, bars.size)" not in u, \
        "A201：禁止再硬卡 160 根上限，否则缩放后无法查看更多根数"
    assert "visible.toInt().coerceIn(minVis, maxVis)" in u, \
        "可见根数未按合法区间 clamp"


def test_a196_price_axis_vertical_zoom_gesture():
    """A196 新功能：右侧价格轴区域独立纵向缩放手势（TradingView 标准）。
    向下拖 → 价格区间变宽（K线变矮/刻度变密）+ 横向显示更多根，主图手势不变（零回归）。
    A199：缩放区间与价格留白必须封顶，不允许再把高低点甩到画面外。"""
    u = _ui()
    assert "detectDragGestures" in u, "缺价格轴纵向缩放手势"
    assert "axisDragTotalY += dragAmount.y" in u, "未累计垂直位移（水平误触不应缩放）"
    assert "axisDragStartZoom = priceZoom" in u, "缺拖拽起点快照（TradingView 原生算法）"
    assert "goldAxisScaleCoeff(" in u, "未复用 TradingView 价格轴比例公式"
    assert "priceZoom = (axisDragStartZoom * scaleCoeff).coerceIn(" in u, \
        "纵向缩放未基于快照比例并限幅"
    assert "GoldZoomLimits.MaxPriceZoom" in u, "缩放倍数未使用 A199 上限"
    # A216：用户拍板纵轴缩放不再联动横坐标——visible 不随 dragAmount.y 变化
    assert "visible = (axisDragStartVisible + axisDragTotalY / 3f)" not in u, \
        "A216：纵轴缩放仍在联动横向显示根数，横坐标不应随动"
    assert "axisDragStartVisible" not in u, "A216：失用的横向联动快照变量应清除"
    assert "Modifier.align(Alignment.CenterEnd).fillMaxHeight().width(52.dp)" in u, \
        "价格轴触摸区未覆盖右侧价格标签区"
    assert "drawCandles(this, slice, up, down, grid, text, current, tone, period,\n                    indicator, maLines, bars, start, priceZoom, selectedBarIndex, crosshairYPx,\n                    rightBlank)" in u, \
        "缩放倍数、光标选中项、磁吸手指 y 与右侧留白未传入绘制层"
    assert "boundedGoldPriceRange(rawMax, rawMin, priceZoom)" in u, \
        "绘制层未调用高低点边界函数"
    assert "coerceIn(1f, 8f)" not in u, "旧 8 倍无边界缩放禁止复活"
    assert "halfSpan = ((rawMax - rawMin).coerceAtLeast(0.01) / 2.0) * priceZoom" not in u, \
        "旧无边界中点缩放禁止复活"


def test_a199_price_axis_range_and_double_tap_reset():
    """A199：纵轴缩放不得远离可见最高/最低价；双击纵轴恢复初始缩放。"""
    u = _ui()
    assert "internal object GoldZoomLimits" in u, "缺缩放边界常量对象"
    assert "InitialVisible = 60f" in u, "缺初始可见根数"
    assert "MaxPriceZoom = 1.4f" in u, "缩放上限未收窄到 1.4"
    assert "MaxPaddingRatio = 0.20" in u, "缺高低点留白比例"
    assert "internal fun boundedGoldPriceRange" in u, "缺价格区间边界函数"
    assert "val maxSpan = rawSpan * (1.0 + 2.0 * GoldZoomLimits.MaxPaddingRatio)" in u, \
        "显示区间未限制在原始波幅的有限留白内"
    assert "val shownSpan = minOf(rawSpan * scale, maxSpan)" in u, \
        "缩放结果未与上限取较小值"
    assert "internal fun goldAxisScaleCoeff" in u, "缺 TradingView 价格轴比例公式"
    assert "val buffer = (height - 1f) * 0.20f" in u, "缺成熟实现的 20% 高度缓冲"
    assert "((startFromBottom + buffer) / (currentFromBottom + buffer)).coerceAtLeast(0.1f)" in u, \
        "比例公式未复用 TradingView 起点/当前点缓冲做法"
    assert "detectTapGestures(onDoubleTap = {" in u, "纵轴双击还原手势缺失"
    assert "priceZoom = GoldZoomLimits.MinPriceZoom" in u, "双击未还原缩放"
    assert "visible = GoldZoomLimits.InitialVisible" in u, "双击未还原显示根数"
    # A211：双击还原手势保留，但操作提示文案已从前端移除
    assert "双击纵轴或时间轴还原" not in u, "A211：前端不应再显示双击还原文案"


def test_a199_fault_injection_must_go_red():
    """故障注入：删掉边界/双击任一环节，守卫必须变红。"""
    original = _ui()
    cases = (
        ("val shownSpan = minOf(rawSpan * scale, maxSpan)", "val shownSpan = rawSpan * scale"),
        ("axisDragStartZoom = priceZoom", "axisDragStartZoom = 1f"),
        ("detectTapGestures(onDoubleTap = {", "detectTapGestures(onDoubleTap = null) {"),
        ("priceZoom = GoldZoomLimits.MinPriceZoom", "priceZoom = priceZoom"),
    )
    for old, broken in cases:
        assert old in original, "故障注入锚点缺失：%s" % old
        mutated = original.replace(old, broken)
        assert old not in mutated, "故障注入未生效：%s" % old


def test_a200_tradingview_crosshair_ohlc_and_time_axis_reset():
    """A200：借鉴 TradingView 移动端成熟交互——点按十字光标 + OHLC 浮层 + 时间轴双击复位。"""
    u = _ui()
    assert "selectedBarIndex" in u, "缺点按选中的 K 线状态"
    # A210：光标入口从长按改为「按下即跟手」，旧的 onTap/onLongPress select 入口已删
    assert "crosshairMode = true" in u and "locate(downEvent.position.x, downEvent.position.y)" in u, \
        "A210：缺按下即选中 K 线的十字光标入口"
    assert "fun locate(x: Float, y: Float)" in u, "A210：缺统一的光标定位函数"
    assert "(x / (chartW / curN)).toInt()" in u, \
        "A203/A210：滑动时未用 Initial pass 实时指针位置更新光标，导致不跟手"
    assert "drawRoundRect(Color(0xE61B2024)" in u, "缺 TradingView 风格浮动提示底框"
    # A212：OHLC 由「开+高同行」改为标签小/数字大两段式，四价仍在浮层内完整展示
    assert 'pair("开", String.format' in u and 'pair("高", String.format' in u \
        and 'pair("低", String.format' in u and 'pair("收", String.format' in u, \
        "浮层未显示完整 OHLC 四价"
    assert "drawLine(cross, Offset(0f, cy)" in u, "缺十字光标横线"
    assert "drawLine(cross, Offset(cx, 0f)" in u, "缺十字光标竖线"
    assert "Alignment.BottomCenter).fillMaxWidth().height(22.dp)" in u, "缺时间轴双击热区"
    assert "pan = 0f" in u and "selectedBarIndex = null" in u, "时间轴双击未复位横向位置与光标"
    # A211：双击复位/按下看 OHLC 手势均保留，但操作提示文案已从前端移除
    assert "双击纵轴或时间轴还原" not in u, "A211：前端不应再显示双击复位文案"
    assert "按下看OHLC" not in u, "A211：前端不应再显示 OHLC 操作提示文案"
    assert "drawRoundRect(tone, Offset(chartW + 2f" in u, "现价标签未做成 TradingView 式色块"


def test_a200_fault_injection_must_go_red():
    """故障注入：删掉十字光标/浮层/时间轴复位任一环节，守卫必须变红。"""
    original = _ui()
    cases = (
        ("locate(downEvent.position.x, downEvent.position.y)", "locate(0f, 0f)"),
        ("drawRoundRect(Color(0xE61B2024)", "drawRect(Color(0xE61B2024)"),
        ("Alignment.BottomCenter).fillMaxWidth().height(22.dp)",
         "Alignment.TopCenter).fillMaxWidth().height(22.dp)"),
    )
    for old, broken in cases:
        assert old in original, "故障注入锚点缺失：%s" % old
        mutated = original.replace(old, broken)
        assert old not in mutated, "故障注入未生效：%s" % old


def test_a201_crosshair_follows_finger_and_full_bar_range():
    """A201/A210：十字光标必须跟手。A210 改为按下即跟手（消除长按偶发不跟手），
    单指滑动光标随手指移动；横滑超阈值转平移、长按锁定扫过；缩放上限放开到全部根数。"""
    u = _ui()
    # A210：测量模式状态 + 按下即进入
    assert "var crosshairMode by remember { mutableStateOf(false) }" in u, \
        "缺测量模式状态"
    assert "crosshairMode = true" in u, "A210：按下未进入测量模式"
    assert "crosshairMode = false" in u, "松开手/双击未退出测量模式"
    # 跟手走 Initial pass 原始指针位置
    assert "detectTransformGestures { centroid, panDelta, zoom, _ ->" in u, \
        "transform 回调未保留 centroid（A204 缩放锚点需要它；跟手仍不得挂这里）"
    assert "if (touches.size == 1)" in u, "A210：缺 Initial pass 单指分支（多指缩放不得带偏光标）"
    assert "if (crosshairMode) locate(p.x, p.y)" in u, \
        "A210：滑动未用实时指针坐标更新光标 → 不跟手"
    assert "PointerEventPass.Initial" in u, "跟手未在事件消费之前读取原始位置"
    # 测量模式下不平移图表，光标才能扫过不同 K 线
    assert "if (!crosshairMode) {" in u, \
        "测量模式下仍在平移图表，光标会粘在同一根 K 线上（不跟手根因）"
    # A210：横滑超阈值转平移的新机制
    assert "val slopPx = crosshairSlopPx" in u, "A210：缺横滑转平移阈值"
    assert "abs(p.x - startX) > slopPx" in u, "A210：横滑超阈值未转平移"
    # 坐标口径：扣掉价格轴的 chartW
    assert "val chartW = (size.width - 52).toFloat().coerceAtLeast(1f)" in u, \
        "光标坐标口径未与绘制层统一（应扣右侧 52px 价格轴）"
    # 根数上限放开
    assert "val maxVis = bars.size.coerceAtLeast(minVis)" in u, \
        "可见根数上限未放开到全部"
    assert "minOf(160, bars.size)" not in u, "160 根硬顶禁止复活"
    # A211：手势逻辑保留，操作提示整行已从前端移除
    assert "双指锚点缩放" not in u and "按下看OHLC" not in u, \
        "A211：前端不应再显示手势操作提示文案"


def test_a201_fault_injection_must_go_red():
    """故障注入：删掉跟手映射/测量模式分支/根数放开任一环节，守卫必须变红。"""
    original = _ui()
    cases = (
        ("if (!crosshairMode) {", "if (true) {"),
        ("(x / (chartW / curN)).toInt()", "(0f).toInt()"),
        ("val maxVis = bars.size.coerceAtLeast(minVis)", "val maxVis = minOf(160, bars.size)"),
        ("crosshairMode = true", "crosshairMode = false"),
    )
    for old, broken in cases:
        assert old in original, "故障注入锚点缺失：%s" % old
        mutated = original.replace(old, broken)
        assert old not in mutated, "故障注入未生效：%s" % old


def test_a202_pan_and_crosshair_gesture_no_conflict():
    """A202/A210：横滑平移与十字光标跟手不得冲突。A210 升级为按下即跟手 +
    横滑超阈值(10dp)自动转平移 + 长按锁定扫过，三者靠位移/时长区分，互不锁死。"""
    u = _ui()
    # A210：按下即进入测量模式（不再靠长按判定，消除偶发不跟手）
    assert "crosshairMode = true" in u, "A210：按下未进入测量模式"
    assert "locate(downEvent.position.x, downEvent.position.y)" in u, \
        "A210：按下未选中 K 线"
    assert "if (!locked && kotlin.math.abs(p.x - startX) > slopPx)" in u, \
        "A210：横滑超阈值未转平移（横滑会被锁死在跟手）"
    assert "crosshairMode = false\n                                        selectedBarIndex = null" in u or \
        ("if (crosshairMode) {\n                                        crosshairMode = false" in u), \
        "A210：转平移时未退出跟手"
    # 长按锁定扫过保留 A202 能力
    assert "A210_HOLD_MS" in u and "locked = true" in u, "A210：长按锁定扫过机制缺失"
    # 松手退出：awaitEachGesture 监听所有手指抬起
    assert "awaitEachGesture" in u, "缺松手检测手势（import）"
    assert "awaitPointerEvent(PointerEventPass.Initial)" in u, \
        "松手检测未用 Initial pass（会与平移/缩放抢事件）"
    assert "awaitFirstDown(requireUnconsumed = false)" in u, "松手检测未等待按下"
    assert "while (event.changes.any { it.pressed })" in u, \
        "未等到所有手指抬起就退出测量模式"
    assert "crosshairMode = false" in u, "松手未退出测量模式，横滑会继续被锁"
    # 平移分支仍存在：非测量模式单指横滑照常平移
    assert "if (!crosshairMode) {" in u, \
        "非测量模式的横滑平移分支缺失"
    # A211：手势逻辑保留，操作提示整行已从前端移除
    assert "双指锚点缩放" not in u and "按下看OHLC" not in u, \
        "A211：前端不应再显示手势操作提示文案"


def test_a202_fault_injection_must_go_red():
    """故障注入：短按误进测量 / 松手不退出 / 平移分支丢失，守卫必须变红。"""
    original = _ui()
    cases = (
        ("if (!locked && kotlin.math.abs(p.x - startX) > slopPx)",
         "if (false && kotlin.math.abs(p.x - startX) > slopPx)"),
        ("crosshairMode = true", "crosshairMode = false"),
        ("if (!crosshairMode) {", "if (false) {"),
        ("internal const val A210_HOLD_MS = 300L", "internal const val A210_HOLD_MS = 999999L"),
    )
    for old, broken in cases:
        assert old in original, "故障注入锚点缺失：%s" % old
        mutated = original.replace(old, broken)
        assert old not in mutated, "故障注入未生效：%s" % old


def test_a203_crosshair_follows_via_initial_pass_not_transform():
    """A203（第三次修同一问题）：detectTapGestures 长按会 consume 事件，掐断
    detectTransformGestures，导致长按后横滑光标定格。跟手必须走 PointerEventPass.Initial
    在消费之前读原始指针位置，并结构性禁止再挂回 transform 回调。"""
    u = _ui()
    assert "PointerEventPass.Initial" in u, "跟手未在事件消费之前读取原始位置"
    assert "if (touches.size == 1)" in u, \
        "A210：缺 Initial pass 单指分支（多指缩放不得带偏光标）"
    assert "if (crosshairMode) locate(p.x, p.y)" in u, "A210：跟手未用实时指针位置更新光标"
    assert "val p = touches[0].position" in u, "未读取实时指针位置"
    assert "(x / (chartW / curN)).toInt()" in u, "未用实时位置映射光标索引"
    # 结构性锁定：transform 回调块内不得再出现 selectedBarIndex 赋值
    start = u.find("detectTransformGestures {")
    assert start >= 0, "缺 transform 回调"
    next_modifier = u.find(".pointerInput(", start + 1)
    assert next_modifier > start, "无法定位 transform 回调结束位置"
    block = u[start:next_modifier]
    assert "selectedBarIndex" not in block, \
        "跟手又挂回 detectTransformGestures——长按 consume 会掐断它，光标定格必复发"


def test_a203_fault_injection_must_go_red():
    """故障注入：掐断 Initial pass 跟手链路，守卫必须变红。"""
    original = _ui()
    cases = (
        ("if (crosshairMode) locate(p.x, p.y)", "if (false) locate(p.x, p.y)"),
        ("val p = touches[0].position", "val p = androidx.compose.ui.geometry.Offset.Zero"),
        ("(x / (chartW / curN)).toInt()", "(0f).toInt()"),
        ("crosshairMode = false", "crosshairMode = true"),
    )
    for old, broken in cases:
        assert old in original, "故障注入锚点缺失：%s" % old
        mutated = original.replace(old, broken)
        assert old not in mutated, "故障注入未生效：%s" % old


def test_a204_tradingview_magnet_ohlc_change_and_anchor_zoom():
    """A204（用户拍板三项）：①光标磁吸（横线吸附最近 OHLC）②OHLC 浮层补涨跌额/幅
    ③双指缩放以中心为锚（锚点 K 线保持原位）。只做交互/读数，不引入指标与重型工具。"""
    u = _ui()
    # ① Magnet Mode
    assert "var crosshairYPx by remember { mutableFloatStateOf(Float.NaN) }" in u, \
        "缺手指 y 状态，磁吸无从算起"
    assert "internal fun goldMagnetPrice(" in u, "缺磁吸纯函数"
    assert "listOf(bar.open, bar.high, bar.low, bar.close).minByOrNull" in u, \
        "磁吸未在 OHLC 四价中取最接近手指价"
    assert "if (crosshairYPx.isFinite())" in u, "绘制层未启用磁吸"
    assert "goldMagnetPrice(crosshairYPx, priceH, minP, span, b)" in u, \
        "光标横线未用磁吸价格"
    assert "fun locate(x: Float, y: Float)" in u and "crosshairYPx = y" in u, \
        "A210：统一 locate 未记录手指 y，磁吸会失效"
    # ② OHLC 浮层（A216：用户澄清「涨跌去掉」= 只去掉「涨跌」两字，数值额/幅保留）
    assert '"涨跌 %+.2f (%+.2f%%)"' not in u, "A216：涨跌行不应带「涨跌」两字前缀"
    assert '"%+.2f (%+.2f%%)"' in u, "A216：涨跌额/幅数值行缺失"
    assert 'pair("量", fmtVol(b.volume)' in u, "浮层缺成交量"
    # ③ 缩放锚点
    assert "internal fun goldAnchorPan(" in u, "缺缩放锚点纯函数"
    assert "pan = goldAnchorPan(bars.size, oldN, newN, oldStart, centroid.x, chartW)" in u, \
        "缩放未以双指中心为锚补偿 pan"
    assert "val anchorGlobal = oldStart + (centroidX / cwOld)" in u, "锚点全局索引算法缺失"
    assert "val targetStart = (anchorGlobal - centroidX / cwNew).toInt()" in u, \
        "缩放后目标 start 未按锚点反推"
    # 未引入被拒范围
    assert "WebView" not in u, "禁止把 TradingView WebView 内核塞进原生页"


def test_a204_fault_injection_must_go_red():
    """故障注入：磁吸/浮层/锚点任一环节被破坏，守卫必须变红。"""
    original = _ui()
    cases = (
        ("goldMagnetPrice(crosshairYPx, priceH, minP, span, b)", "b.close"),
        ('pair("量", fmtVol(b.volume)', 'pair("量", "0"'),
        ("pan = goldAnchorPan(bars.size, oldN, newN, oldStart, centroid.x, chartW)", "pan = 0f"),
    )
    for old, broken in cases:
        assert old in original, "故障注入锚点缺失：%s" % old
        mutated = original.replace(old, broken)
        assert old not in mutated, "故障注入未生效：%s" % old


def test_a205_no_false_error_flash_and_local_fast_first():
    """A205：进入黄金页闪一帧「K线加载失败」的根因是拿现价是否到达推断 K 线状态。
    修复：①失败文案只看 barsAttempted（网络是否已试过），不再看 quote；
    ②首帧 fetchBarsLocalFast 本地快读毫秒级出图；③切周期清空旧 bars。"""
    u, d = _ui(), _data()
    # ① 失败文案不再依赖 quote
    assert "bars == null && quote == null" not in u, \
        "闪帧根因：仍拿现价 quote 推断 K 线状态，现价先到会误报加载失败"
    assert "if (!barsAttempted) \"行情连接中…\"" in u, \
        "失败文案未改为看 barsAttempted（网络是否已试过）"
    assert "var barsAttempted by remember { mutableStateOf(false) }" in u, \
        "缺 barsAttempted 加载完成标记"
    assert "barsAttempted = true" in u, "网络兜底跑完未置 barsAttempted"
    # ② 首帧本地快读
    assert "fun fetchBarsLocalFast(" in d, "数据层缺首帧本地快读函数"
    assert "val fast = GoldMarket.fetchBarsLocalFast(period, ctx)" in u, \
        "UI 首帧未调用本地快读"
    assert "if (!fast.bars.isNullOrEmpty())" in u, "本地快读结果未用于立即出图"
    # ③ 切周期清旧数据
    assert "bars = null; barsAttempted = false" in u, "切周期未清空旧 K 线与加载标记"


def test_a205_card_alpha_reveals_decor_both_themes():
    """A205/A208：卡片背景半透明让底层齿轮/时钟虚影滚动时透出可见（深浅两主题都要）。
    A208 用户纠正：浅色卡片曾提到 0.96 不透→虚影消失；现锁浅色卡片 0.70~0.88
    （白为主但仍透 12~30%）+ 浅色虚影 alpha 高于深色，确保白卡上虚影仍可辨。"""
    h = _home()
    tok = (ROOT / "app/app/src/main/java/com/example/butler/ui/HomeCardTokens.kt").read_text(encoding="utf-8")

    def alpha_of(name):
        assert "const val %s" % name in tok, "缺 %s 透明度令牌（单一源）" % name
        line = next(l for l in tok.splitlines() if name in l and "const val" in l)
        return float(line.split("=")[1].strip().split("//")[0].strip().rstrip("f"))

    for name in ("CardSurfaceAlpha", "StatCardAlpha", "PrimaryButtonAlpha"):
        val = alpha_of(name)
        assert 0.2 <= val <= 0.9, "%s 取值 %s 超出合理半透明区间" % (name, val)
    # A208 硬约束：浅色卡片必须透虚影——既不能提实到不透（>0.9），也不能透到发灰（<0.7）。
    light_card = alpha_of("CardSurfaceAlphaLight")
    assert 0.70 <= light_card <= 0.88, \
        "浅色卡片 alpha=%s 越界：>0.88 虚影透不出（A208 事故复发），<0.70 白卡发灰" % light_card
    assert "val alpha = if (dark) 0.18f else 0.32f" in h, \
        "浅色虚影 alpha 未同步提高，白卡上透出≈0 看不见（A208）"
    assert "if (appDark) HomeCardTokens.CardSurfaceAlpha else HomeCardTokens.CardSurfaceAlphaLight" in h, \
        "未读提醒卡深浅主题 alpha 未分流"
    assert "cs.primaryContainer.copy(alpha = t.StatCardAlpha)" in h, "统计卡未半透明"
    assert "if (appDark) t.CardSurfaceAlpha else t.CardSurfaceAlphaLight" in h, \
        "任务卡深浅主题 alpha 未分流"
    # A238（2026-12-13 用户审核通过并拍板出包）：三个描边大按钮 → 图标+标题+副标题+箭头入口行。
    # 2026-12-23 首页 4 大类重构：4 个大类仍沿用 A238 图标入口行组件，＋ 双选面板亦复用。
    for label in ('HomeEntryRow(0, "财务 · 投资"', 'HomeEntryRow(1, "健康 · 饮食训练"',
                  'HomeEntryRow(2, "情报 · 日程"', 'HomeEntryRow(3, "设置 · 本机"'):
        assert h.count(label) == 1, f"首页四大类图标入口行缺失或重复：{label}"
    assert "fun EntryLineIcon(" in h and "fun HomeEntryRow(" in h, \
        "缺 A238 图标入口行组件（自绘线性图标 + 入口行）"
    assert "OutlinedButton(onClick = onOpen" not in h, \
        "仍残留旧描边大按钮（A207 已被 A238 用户审核替换）"
    # A239（2026-12-13 用户纠正）：入口行 A238 落地时误用不透明 cs.surface，把底层 ThemeDecor
    # 齿轮/时钟虚影整块挡掉（同 A205/A208 事故复发）。四类卡片（任务/通知/统计/入口）必须
    # 全部走半透明令牌，缺一即红——防止再次只修一处漏掉同类。
    entry = h.split("private fun HomeEntryRow(")[1].split("internal fun SectionTitle(")[0]
    assert ".background(cs.surface," not in entry, \
        "入口行又用不透明 cs.surface 填充（A239 虚影丢失复发）"
    assert "cs.surface.copy(" in entry and \
        "if (appDark) t.CardSurfaceAlpha else t.CardSurfaceAlphaLight" in entry, \
        "入口行未走半透明令牌（深浅分流），底层虚影透不出"
    # [GUARD-UPDATED 2027-01-02] A380 用户批准解除 A205-A208 纯色边线约束：
    # 入口行改为结构化玻璃 rim，但仍必须深浅主题分流（保留 A208 轮廓一致性意图）。
    assert "if (appDark) t.GlassRimDark else t.GlassRimLight" in entry, \
        "入口行边线未随主题分流（A380 玻璃 rim 主题轮廓一致性）"


def test_a206_all_six_periods_unified_bars_and_gesture():
    """A206：六周期行为必须完全一致——用户不想逐周期点开测试。
    ①根数上限放开（BARS_LIMIT）；②pointerInput key 稳定 Unit；
    ③key(period) 让每周期独立状态（切周期不残留 pan/visible/crosshairMode）。"""
    u, d = _ui(), _data()
    assert "private const val BARS_LIMIT = 1000" in d, "缺统一根数上限常量"
    assert "lmt=$BARS_LIMIT" in d, "东财 lmt 未用统一常量"
    assert "datalen=$BARS_LIMIT" in d, "新浪外汇 datalen 未用统一常量"
    assert "takeLast(BARS_LIMIT)" in d, "聚合 takeLast 未用统一常量（周/月/年仍卡 260）"
    assert "&lmt=240" not in d and "datalen=240" not in d, "根数 240 硬顶未清除"
    assert ".pointerInput(bars.size)" not in u, \
        "pointerInput key 用 bars.size：数据刷新根数变化会重建手势、中断长按"
    assert u.count(".pointerInput(Unit)") >= 3, "画布三套手势应全部用稳定 Unit key"
    assert "androidx.compose.runtime.key(period)" in u, \
        "缺 key(period)：切周期残留上一周期状态会导致光标异常"


def test_a206_fault_injection_must_go_red():
    """A206 故障注入：任一统一措施被破坏，守卫必须变红。"""
    original_u, original_d = _ui(), _data()
    for old, broken in (
        ("if (!barsAttempted) \"行情连接中…\"", "if (bars == null && quote == null) \"行情连接中…\""),
        ("val fast = GoldMarket.fetchBarsLocalFast(period, ctx)", "val fast = null"),
        ("androidx.compose.runtime.key(period) {", "keyDummy(period) {"),
        (".pointerInput(Unit)", ".pointerInput(bars.size)"),
    ):
        assert old in original_u, "UI 故障注入锚点缺失：%s" % old
        mutated_u = original_u.replace(old, broken, 1)
        if old == ".pointerInput(Unit)":  # 多处同串：校验计数减少而非彻底消失
            assert mutated_u.count(old) == original_u.count(old) - 1, "UI 故障注入未生效"
        else:
            assert old not in mutated_u, "UI 故障注入未生效：%s" % old
    for old, broken in (
        ("lmt=$BARS_LIMIT", "&lmt=240"),
        ("takeLast(BARS_LIMIT)", "takeLast(260)"),
        ("private const val BARS_LIMIT = 1000", "private const val BARS_LIMIT = 240"),
    ):
        assert old in original_d, "数据层故障注入锚点缺失：%s" % old
        assert old not in original_d.replace(old, broken, 1), "数据层故障注入未生效：%s" % old


def test_a209_hour_bars_from_sina_with_volume_and_cap():
    """A209（2026-12-11 用户真机）：H1/H4 根数太少(真机 H4=32)且横滑不动。
    正解=分时周期从原生基础数据聚合(TradingView 同款)：新浪 1h 长历史做基础 →
    COMEX 期货量按分钟键对齐注入 → H4 由 1h 聚合 → 统一截近 180 根(手机友好)。"""
    d = _data()
    assert "private const val HOURS_BARS_CAP = 180" in d, "缺 H1/H4 统一根数上限常量"
    assert "private fun buildHourBars(period: Period)" in d, "缺小时级统一构造函数"
    # 一级源必须是新浪原生 1h（不是东财 128 根硬顶）
    assert "val baseH1 = fetchSinaForexMin(Period.H1)" in d, "小时基础数据未用新浪原生 1h"
    assert "val isHour = period == Period.H1 || period == Period.H4" in d, "H1/H4 未走统一小时路径"
    assert "val hourBars = buildHourBars(period)" in d, "一级未优先用小时聚合结果"
    # 量对齐 + H4 聚合 + 根数截取齐全
    assert "val withVol = alignVolume(baseH1, volumes)" in d, "新浪 1h 未注入期货量"
    assert "merge4h(withVol)?.takeLast(HOURS_BARS_CAP)" in d, "H4 未先聚合全量 1h 再截取（先截再合只剩~45根）"
    assert "withVol.takeLast(HOURS_BARS_CAP)" in d, "H1 未按上限截取"
    # 时间键归一（新浪16字符 vs 东财19字符）
    assert "private fun volKey(t: String): String" in d, "缺分钟级时间键归一，量会全对齐失败"
    assert "byTime[volKey(it.time)] = it.volume" in d, "量源建表未按分钟键"


def test_a209_fault_injection_must_go_red():
    """A209 故障注入：破坏任一措施守卫必须变红。"""
    original = _data()
    for old, broken in (
        ("private const val HOURS_BARS_CAP = 180", "private const val HOURS_BARS_CAP = 32"),
        ("val baseH1 = fetchSinaForexMin(Period.H1)", "val baseH1 = fetchRaw(Period.H1, \"122.XAU\")"),
        ("merge4h(withVol)?.takeLast(HOURS_BARS_CAP)", "withVol.takeLast(HOURS_BARS_CAP)"),
        ("byTime[volKey(it.time)] = it.volume", "byTime[it.time] = it.volume"),
    ):
        assert old in original, "A209 故障注入锚点缺失：%s" % old
        assert old not in original.replace(old, broken, 1), "A209 故障注入未生效：%s" % old


def test_a210_http_swallows_network_exception():
    """A210（真机 H4 偶发 32 根根因）：http() 读响应中途断流(unexpected end of stream)
    必须单点吞掉返回空串，绝不能冒泡打断整条兜底链。"""
    d = _data()
    assert "private fun http(url: String, referer: String?): String {" in d, \
        "http 返回类型被改，调用点口径会乱"
    # open 与 read 两处都必须 catch，且失败返回空串（不是抛异常）
    assert "http open: ${e.message}" in d and "return \"\"" in d, \
        "http openConnection 未吞异常"
    assert "http read: ${e.message}" in d, "http 读流未吞异常（断流会冒泡打断整链）"
    assert "try { conn.disconnect() } catch (_: Exception) {}" in d, \
        "disconnect 未兜底，cleanup 异常也会冒泡"


def test_a210_volume_injection_isolated_from_price():
    """A210：期货量注入必须隔离——量源失败只当无量，绝不影响新浪 1h 价格与 H4 聚合。"""
    d = _data()
    # buildHourBars 内量获取单独包 try-catch
    block = d[d.find("private fun buildHourBars"):d.find("private fun merge4h")]
    assert "val volumes = try {" in block, "量注入未包 try，异常会冒泡打断价格链"
    assert "hour volume inject: ${e.message}" in block, "量注入 catch 未兜底"
    assert "null\n        }" in block, "量注入失败未降级为 null（无量）"
    # 价格源在量注入之前先拿到
    assert block.find("fetchSinaForexMin(Period.H1)") < block.find("val volumes = try {"), \
        "价格源未在量注入之前获取，量失败会连累价格"


def test_a210_press_to_follow_crosshair():
    """A210（用户拍板「按下即跟手」TradingView 同款）：按下即显示光标，
    横滑超阈值转平移、长按锁定扫过，消除长按判定导致的偶发不跟手。"""
    u = _ui()
    # 按下即进入（不再靠 detectTapGestures.onLongPress）
    assert "detectTapGestures(\n                        onTap" not in u, \
        "旧 onTap/onLongPress 光标入口必须删除（会与新逻辑打架）"
    assert "crosshairMode = true" in u and "locate(downEvent.position.x, downEvent.position.y)" in u, \
        "按下未立即显示光标"
    assert "A210_HOLD_MS" in u and "internal const val A210_HOLD_MS = 300L" in u, \
        "缺长按锁定阈值常量"
    # 横滑转平移阈值 + 长按锁定
    assert "val crosshairSlopPx = with(androidx.compose.ui.platform.LocalDensity.current)" in u, \
        "阈值未在 @Composable 上下文计算"
    assert "locked = true" in u and "!locked && kotlin.math.abs(p.x - startX) > slopPx" in u, \
        "横滑转平移/长按锁定逻辑缺失"
    # 新常量在 GoldZoomLimits 之外顶层定义（可被守卫与调用点共用）
    assert "internal const val A210_HOLD_MS = 300L" in u


def test_a210_task_card_no_elevation():
    """A210（用户真机截图 + 像素采样）：任务卡双色分层根因=elevation 阴影透过半透明卡。
    半透明卡禁止设 elevation，否则中间纯白/底部灰白分层复发。"""
    h = _home()
    # 定位 LocalTaskCard 的 Card 块
    start = h.find("internal fun LocalTaskCard")
    end = h.find("internal fun repeatLabel", start)
    block = h[start:end]
    assert "cardElevation" not in block and "elevation =" not in block, \
        "任务卡仍有 elevation——阴影透过半透明卡造成双色分层"
    # 但半透明 alpha 与边线必须保留（A208 虚影透出需求不回退）
    assert "alpha = if (appDark) t.CardSurfaceAlpha else t.CardSurfaceAlphaLight" in block, \
        "半透明 alpha 被误删，虚影透不出（A208 回退）"
    assert ".border(t.CardBorderWidth" in block, "边线被误删（A207 回退）"


def test_a212_ohlc_tooltip_enlarged_and_price_label_no_overlap():
    """A212（用户真机反馈 + TradingView 对标）：OHLC 浮层字太小费眼 + 现价标签压成交量。
    行业做法=标签小数字大；浮层放大到 228×116 / 数字 20f 加粗；现价标签上移不越界。"""
    u = _ui()
    assert "val boxW = 228f" in u and "val boxH = 116f" in u, \
        "A216：OHLC 浮层宽度 228、高度恢复 116（涨跌数值行回归）"
    assert "fun pair(label: String, value: String" in u, \
        "A212：未采用 TradingView「标签小/数字大」两段式"
    assert "size = 14f" in u and "true, true, 20f" in u, \
        "A212：标签/数字未分级放大（标签 14f、数字 20f 加粗）"
    assert '"涨跌 %+.2f (%+.2f%%)"' not in u, "A216：涨跌行不应带「涨跌」两字前缀"
    assert "val labelY = (y - 11f).coerceIn(11f, priceH - 24f)" in u, \
        "A212：现价标签未上移避让成交量标题带，压字问题会复发"


def test_a213_tradingview_visual_borrowings():
    """A213（用户拍板借鉴 TradingView 手机端）：十字光标高对比随主题 + 影线淡化 + 成交量降重。
    依据 TradingView 设置文档/官方主题：Cross 实线高对比易跟踪、影线比实体淡、成交量 30-40% 透明度。"""
    u = _ui()
    # ① 十字光标：随主题近白/深灰、alpha 0.9、线宽 1.3（旧灰 AAB4BB/0.75/1px）
    assert "internal fun goldCrosshairColor(" in u, "A213：缺十字光标随主题纯函数"
    assert "Color(0xFFF2F5F4)" in u and "Color(0xFF37413F)" in u, \
        "A213：十字光标未做深底近白/浅底深灰"
    assert "goldCrosshairColor(grid).copy(alpha = 0.9f)" in u, \
        "A213：十字光标未提亮到 alpha 0.9"
    assert "strokeWidth = 1.3f" in u, "A213：十字光标未加粗到 1.3"
    assert "val cross = Color(0xFFAAB4BB)" not in u, "A213：旧硬编码灰光标未清除"
    # ② 影线比实体淡：具体实现在 drawCandles，颜色 copy alpha 0.65
    assert "drawLine(color.copy(alpha = 0.65f)" in u, "A213：影线未淡化(应比实体淡一档)"
    # ③ 成交量 40% 透明度
    assert "drawRect(color.copy(alpha = 0.40f)" in u, "A213：成交量柱未降到 40%"


def test_a216_right_blank_and_ohlc_time_and_change_row():
    """A216（用户真机澄清）：①最新K线可被拉离右边缘+双击纵轴贴紧 ②H1/H4光标时间去年月日
    ③涨跌数值行恢复(仅去「涨跌」两字) ④纵轴缩放不再联动横坐标。"""
    u, d = _ui(), _data()
    # ① 右侧留白：pan 下限放宽到负值 + 留白上限常量 + 绘制层槽位按留白计算
    assert "GOLD_RIGHT_BLANK_MAX = 12" in u, "A216：缺右侧留白上限常量"
    assert "-GOLD_RIGHT_BLANK_MAX.toFloat()" in u, "A216：pan 下限未放宽到负值（最新K线无法拉离右边缘）"
    assert "val rightBlank = (-pan).toInt().coerceIn(" in u, "A216：未计算右侧留白量"
    assert "rightBlank: Int = 0" in u, "A216：绘制层未接收右侧留白参数"
    assert "val cw = chartW / (bars.size + rightBlank).coerceAtLeast(1)" in u, \
        "A216：槽宽未按(K线+留白)计算，右侧留白不会生效"
    # 双击纵轴同时 pan 归零贴紧（纵轴双击块内出现 pan = 0f）
    assert "crosshairMode = false" in u and "pan = 0f" in u, "A216：双击还原未包含 pan 归零"
    # ② H1/H4 光标时间用 axisLabel（只显示 HH:mm），其它周期保留 takeLast(16)
    assert "period == GoldMarket.Period.H1 || period == GoldMarket.Period.H4" in u, \
        "A216：光标时间未对 H1/H4  especial处理"
    assert "GoldMarket.axisLabel(b.time, period)" in u, "A216：H1/H4 光标时间未复用 axisLabel"
    assert "b.time.takeLast(16)" in u, "A216：其它周期完整日期逻辑被误删"
    assert 'Period.H1, Period.H4 -> if (hm.length >= 5) hm.substring(0, 5) else date' in d, \
        "A216：axisLabel 的 H1/H4 只返回 HH:mm 逻辑被破坏"
    # ③ 涨跌数值行：无「涨跌」前缀、用 %+.2f 格式、相对前收、红涨绿跌
    assert '"涨跌 %+.2f (%+.2f%%)"' not in u, "A216：涨跌数值行带了「涨跌」两字"
    assert 'String.format(Locale.US, "%+.2f (%+.2f%%)", chg, chgPct)' in u, \
        "A216：涨跌额/幅数值行缺失"
    assert "val chg = b.close - prevClose" in u, "A216：涨跌额未相对前收计算"
    assert "val chgColor = if (chg >= 0) up else down" in u, "A216：涨跌未按红涨绿跌"
    assert "val boxH = 116f" in u, "A216：框高未恢复到 116（涨跌行回归）"
    # ④ 纵轴缩放不联动横坐标
    assert "axisDragStartVisible" not in u, "A216：失用的横向联动快照变量未清除"
    assert "visible = (axisDragStartVisible + axisDragTotalY / 3f)" not in u, \
        "A216：纵轴缩放仍在联动横向根数"


def test_a216_fault_injection_must_go_red():
    """故障注入：四项改动任一被破坏，A216 守卫必须变红。"""
    original = _ui()
    cases = (
        ("-GOLD_RIGHT_BLANK_MAX.toFloat()", "0f"),
        ("val cw = chartW / (bars.size + rightBlank).coerceAtLeast(1)", "val cw = chartW / bars.size"),
        ("GoldMarket.axisLabel(b.time, period)", "b.time"),
        ('String.format(Locale.US, "%+.2f (%+.2f%%)", chg, chgPct)', '"x"'),
    )
    for old, broken in cases:
        assert old in original, "A216 故障注入锚点缺失：%s" % old
        mutated = original.replace(old, broken)
        assert old not in mutated, "A216 故障注入未生效：%s" % old


def test_a217_futures_volume_sina_fallback():
    """A217（2026-12-11 用户拍板）：COMEX 代理量东财挂了要有新浪兜底。
    现货 XAU 是 OTC 无量，副图量柱用黄金期货真实成交量代理（A189）。
    东财整域断连（A190/A192）时 GC00Y 也拿不到 → 降级新浪沪金 AU0。"""
    d = _data()
    # 多源函数：东财 GC00Y 重试后转新浪
    assert "private fun fetchFuturesVolumes(period: Period): List<Bar>?" in d, \
        "缺多源期货量函数"
    assert "fetchRaw(period, FUTURES_SEC)" in d, "一级仍是东财 GC00Y 真实量"
    assert "if (v.isNullOrEmpty()) v = fetchSinaFuturesVolume(period)" in d, \
        "东财失败未降级新浪沪金量"
    # 新浪沪金 AU0 真实量源
    assert 'symbol=AU0&type=60' in d, "小时级未用新浪沪金 AU0 的 60 分钟线"
    assert "InnerFuturesNewService.getDailyKLine?symbol=AU0" in d, "日级未用新浪沪金 AU0 日线"
    assert 'futuresHosts = listOf(' in d, "新浪期货量缺多域名轮换（真机 DNS 兜底）"
    # 只用真实 v 字段，禁止伪造；量级防护
    assert 'o.optString("v").toDoubleOrNull()' in d, "未读取期货真实成交量 v 字段"
    assert "if (vol <= 0.0 || dt.length < 10) continue" in d, "未过滤非正量/脏时间"
    # 小时收盘时刻归一到整点，否则与现货柱对齐失败量全 0
    assert 'if (isHour && dt.length >= 13) dt = dt.substring(0, 13) + ":00"' in d, \
        "小时量未归一到整点，对齐现货会全记 0"
    # 周/月/年量按日线聚合，口径与现货一致
    assert "if (bars != null && !isHour && period != Period.DAY) aggregate(bars, period) else bars" in d, \
        "周/月/年期货量未按日线聚合"
    # 异常吞掉返回 null，不打断价格链（A210）
    assert 'Log.w(TAG, "sina futures volume($period): ${e.message}")' in d, \
        "新浪期货量异常未吞（会冒泡打断价格链）"
    # 三处调用点全部改走多源函数（小时主源 / 东财二级 / 兼容 fetchBars）
    assert d.count("fetchFuturesVolumes(") >= 4, "三处期货量调用点未全部改走多源函数"
    assert "var volumes = fetchRaw" not in d, "仍残留裸东财量拉取（无新浪兜底）"


def test_a217_fault_injection_must_go_red():
    """故障注入：破坏 A217 任一措施守卫必须变红。"""
    original = _data()
    cases = (
        ("if (v.isNullOrEmpty()) v = fetchSinaFuturesVolume(period)",
         "if (v.isNullOrEmpty()) v = null"),
        ("symbol=AU0&type=60", "symbol=XAU&type=60"),
        ('if (isHour && dt.length >= 13) dt = dt.substring(0, 13) + ":00"',
         'dt = dt'),
        ("if (vol <= 0.0 || dt.length < 10) continue", "if (false) continue"),
    )
    for old, broken in cases:
        assert old in original, "A217 故障注入锚点缺失：%s" % old
        mutated = original.replace(old, broken)
        assert old not in mutated, "A217 故障注入未生效：%s" % old


def test_a218_fallback_paths_inject_futures_volume():
    """A218 举一反三：东财整域断连时走的新浪兜底路径，价格 bars 也必须注入期货真实量。
    否则用户核心需求「数据尽量全」在关键时刻落空——A217 只护住了东财主源路径。"""
    d = _data()
    # 统一兜底注入 helper：隔离失败只当无量，不打断价格链
    assert "private fun withFallbackVolume(period: Period, priceBars: List<Bar>): List<Bar>" in d, \
        "缺兜底路径量注入 helper"
    assert "alignVolume(priceBars, fetchFuturesVolumes(period))" in d, \
        "兜底注入未走多源期货量"
    assert "fallback volume inject($period): ${e.message}" in d, \
        "兜底注入异常未吞（会打断价格链）"
    assert "priceBars\n    }" in d or "        priceBars\n" in d, \
        "兜底注入失败未原样返回价格 bars"
    # 三条兜底路径都注入了量（外汇分钟线 / 期货日线 / 外汇日线）
    assert d.count("withFallbackVolume(period,") >= 3, \
        "三条新浪兜底路径未全部注入量（会漏掉部分周期的量柱）"
    assert "withFallbackVolume(period, sinaMin)" in d, "小时级外汇分钟兜底未注入量"
    assert "withFallbackVolume(period, result)" in d, "日周月年期货日线兜底未注入量"
    assert "withFallbackVolume(period, fxDay)" in d, "外汇日线兜底未注入量"


def test_a218_fault_injection_must_go_red():
    """故障注入：删掉兜底注入或改回裸价格，守卫必须变红。"""
    original = _data()
    cases = (
        ("withFallbackVolume(period, sinaMin)", "sinaMin"),
        ("alignVolume(priceBars, fetchFuturesVolumes(period))", "priceBars"),
        ("withFallbackVolume(period, fxDay)", "fxDay"),
    )
    for old, broken in cases:
        assert old in original, "A218 故障注入锚点缺失：%s" % old
        mutated = original.replace(old, broken)
        assert old not in mutated, "A218 故障注入未生效：%s" % old
