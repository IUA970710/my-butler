package com.example.butler.data

import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

// 现货黄金（伦敦金 XAU/USD）实时行情数据层。
// 数据源（2026-12-10 实测，国内直连免 Key）：
//  - 实时价：东方财富 push2 单只快照 secid=122.XAU，~180ms，f86 秒级时间戳；
//    失败兜底新浪 hq.sinajs.cn hf_XAU（~77ms，需 Referer）。
//  - K 线：东方财富 push2his kline/get，1h(60)/日(101)/周(102)/月(103)/年(104) 原生；
//    4h 实测 klt=240 返回空，故由 1h K 线本地每 4 根合成。
// P0 铁律：任何网络/解析异常一律返回 null，由 UI 降级展示，绝不抛到主线程。
// 价格与涨跌一律来自接口，禁止硬编码；标注来源 + 时点。
object GoldMarket {
    private const val TAG = "GoldMarket"

    /** K 线周期。klt 为东财周期码；H4 走 H1 合成。 */
    enum class Period(val label: String, val klt: Int) {
        H1("1小时", 60), H4("4小时", 240), DAY("日线", 101),
        WEEK("周线", 102), MONTH("月线", 103), YEAR("年线", 104);

        val need合成: Boolean get() = this == H4
    }

    /** 实时报价快照。change/changePct 由接口给出或据昨收计算。 */
    data class Quote(
        val price: Double, val change: Double, val changePct: Double,
        val high: Double, val low: Double, val open: Double, val prevClose: Double,
        val timeText: String, val source: String
    )

    /** 一根 K 线。epochSec 为周期起点（北京时间解析），用于 4h 分组。 */
    data class Bar(
        val time: String, val epochSec: Long,
        val open: Double, val high: Double, val low: Double, val close: Double,
        val volume: Double
    )

    private val cnTz = TimeZone.getTimeZone("Asia/Shanghai")

    /**
     * A291（2026-12-20 用户实机：周日休市仍显示「东方财富价」误导为实时）：
     * 休市判据——东财行情时间戳 f86 距今超过 STALE_QUOTE_MS 视为停更（周末/节假日）。
     * 休市时不再用东财的陈旧收盘价冒充实时，改走新浪完整快照（新浪自带交易日 12-19
     * 与收盘时刻 05:54），source 明确标「休市收盘」，杜绝「周日 11 点显示 04:44 实时价」。
     * 开市时行为不变：东财现价 + 新浪昨收融合（A289）。
     */
    private const val STALE_QUOTE_MS = 10 * 60_000L

    /** 实时价：东财（开市）/新浪收盘快照（休市）/新浪兜底。IO 线程调用。 */
    suspend fun fetchQuote(): Quote? = withContext(Dispatchers.IO) {
        fromEastmoney() ?: fromSina()
    }

    /** A291：行情是否停更（休市/节假日）。f86 为秒级 epoch，距今超阈值即停更。 */
    internal fun isQuoteStale(epochSec: Long, nowMs: Long = System.currentTimeMillis()): Boolean {
        if (epochSec <= 0L) return true
        return nowMs - epochSec * 1000L > STALE_QUOTE_MS
    }

    // A289（2026-12-20 用户拍板）：现价用东财（实时好），昨收用新浪 f[1]（更准、与金十口径接近）。
    // 1 秒轮询下昨收若每次都拉新浪会让请求翻倍，故 60s 缓存；日切后最多延迟 60s 才切换。
    // 新浪昨收失败一律回退东财 f60——绝不让昨收源抖动打断现价链（A210 隔离铁律）。
    private data class PrevCache(val value: Double, val atMs: Long)
    @Volatile private var prevCache: PrevCache? = null
    private const val PREV_TTL_MS = 60_000L

    private fun sinaPrevClose(): Double? {
        val c = prevCache
        val now = System.currentTimeMillis()
        if (c != null && now - c.atMs < PREV_TTL_MS) return c.value
        return try {
            val txt = http("https://hq.sinajs.cn/list=hf_XAU", referer = "https://finance.sina.com.cn")
            val body = txt.substringAfter('"').substringBefore('"')
            val v = body.split(",").getOrNull(1)?.toDoubleOrNull()
            if (v != null && v > 0.0) {
                prevCache = PrevCache(v, now)
                v
            } else null
        } catch (e: Exception) {
            Log.w(TAG, "sina prevClose: ${e.message}")
            null
        }
    }

    private fun fromEastmoney(): Quote? = run labeled@ {
        try {
        val url = "https://push2.eastmoney.com/api/qt/stock/get?secid=122.XAU" +
            "&fields=f43,f44,f45,f46,f60,f169,f170,f86,f57,f58"
        val txt = http(url, referer = null)
        val d = JSONObject(txt).optJSONObject("data") ?: return@labeled null
        val ts = d.optLong("f86", 0L)
        // A291：休市（f86 距今 >10min）时东财价是陈旧收盘价，不冒充实时——
        // 返回 null 让主链降级到新浪完整快照（带交易日），source 明确标休市。
        if (isQuoteStale(ts)) {
            Log.d(TAG, "eastmoney quote stale (${fmtClock(ts)}), fallback sina closed snapshot")
            return@labeled null
        }
        val price = d.optDouble("f43", Double.NaN) / 100.0
        if (!price.isFinite() || price <= 0.0) return@labeled null
        val emPrev = d.optDouble("f60", Double.NaN) / 100.0
        val sinaPrev = sinaPrevClose()
        // 昨收取新浪（更准），失败回退东财；涨跌额/幅统一按同一昨收重算，
        // 绝不出现「现价东财、涨跌幅东财、昨收新浪」三口径打架（A289）。
        val prev = if (sinaPrev != null && sinaPrev > 0.0) sinaPrev else emPrev
        val chg = if (prev > 0.0) price - prev else Double.NaN
        Quote(
            price = price,
            high = d.optDouble("f44", Double.NaN) / 100.0,
            low = d.optDouble("f45", Double.NaN) / 100.0,
            open = d.optDouble("f46", Double.NaN) / 100.0,
            prevClose = prev,
            change = chg,
            changePct = if (prev > 0.0) chg / prev * 100.0 else Double.NaN,
            timeText = fmtClock(d.optLong("f86", 0L)),
            source = if (sinaPrev != null) "东方财富价·新浪昨收" else "东方财富"
        )
        } catch (e: Exception) {
            Log.w(TAG, "eastmoney quote: ${e.message}")
            null
        }
    }

    private fun fromSina(): Quote? = run labeled@ {
        try {
        // 新浪外盘字段：0现价 1昨收 4最高 5最低 6时间 8今开。GBK 中文尾部忽略，仅取数字段。
        val txt = http("https://hq.sinajs.cn/list=hf_XAU", referer = "https://finance.sina.com.cn")
        val body = txt.substringAfter('"').substringBefore('"')
        val f = body.split(",")
        if (f.size < 9) return@labeled null
        val price = f[0].toDoubleOrNull() ?: return@labeled null
        val prev = f[1].toDoubleOrNull() ?: return@labeled null
        if (price <= 0.0 || prev <= 0.0) return@labeled null
        val chg = price - prev
        // A291：新浪自带交易日 f[12]（如 2026-12-19）与收盘时刻 f[6]（05:54:00）。
        // 走新浪说明开市东财停更（休市）或东财断连——统一标注「收盘快照」+ 交易日，
        // 绝不把周末/节假日的静态收盘价伪装成「实时」。
        val clock = f.getOrNull(6) ?: "--:--:--"
        val tradeDate = f.getOrNull(12).orEmpty()
        val label = if (tradeDate.isNotBlank()) "$tradeDate $clock" else clock
        Quote(
            price = price, high = f.getOrNull(4)?.toDoubleOrNull() ?: price,
            low = f.getOrNull(5)?.toDoubleOrNull() ?: price,
            open = f.getOrNull(8)?.toDoubleOrNull() ?: prev, prevClose = prev,
            change = chg, changePct = chg / prev * 100.0,
            timeText = label, source = "新浪财经·收盘快照"
        )
        } catch (e: Exception) {
            Log.w(TAG, "sina quote: ${e.message}")
            null
        }
    }

    // A189：现货黄金(XAU)是 OTC 品种，东财/新浪现货 K 线成交量字段实测全为 0，
    // 副图画不出柱。真实成交量改用有集中撮合的 COMEX 黄金期货(GC00Y)作代理
    // （业内标准做法），按时间对齐注入现货 K 线，UI 明确标注来源，绝不伪造数字。
    private const val FUTURES_SEC = "101.GC00Y"

    // A217：东财整域断连时 GC00Y 也拿不到，降级新浪沪金期货 AU0（上期所，集中撮合真实量）。
    private val futuresHosts = listOf(
        "stock2.finance.sina.com.cn", "vip.stock.finance.sina.com.cn"
    )

    /**
     * A217（2026-12-11 用户拍板）：COMEX 代理量的多源兜底——东财 GC00Y → 新浪沪金 AU0。
     * 现货 XAU 是 OTC 无量（A189），副图量柱一律用有集中撮合的黄金期货真实成交量代理。
     * 东财整域断连（A190/A192）时连 GC00Y 也拿不到，故降级上期所沪金期货 AU0（v=真实手数）。
     * 任一级失败/异常只当「这一级无量」继续下一级，全失败返回 null → UI 标「量源暂不可用」，
     * 绝不伪造数字、绝不打断价格链（A189/A210）。
     */
    private fun fetchFuturesVolumes(period: Period): List<Bar>? {
        // 一级：东财 COMEX 期货（大响应偶发截流，重试一次）；异常只当无量
        var v = try { fetchRaw(period, FUTURES_SEC) } catch (_: Exception) { null }
        if (v.isNullOrEmpty()) v = try { fetchRaw(period, FUTURES_SEC) } catch (_: Exception) { null }
        // 二级（A217）：新浪沪金 AU0 真实量兜底
        if (v.isNullOrEmpty()) v = fetchSinaFuturesVolume(period)
        return v
    }

    /**
     * A217：新浪沪金期货 AU0 真实成交量。小时级用原生 60 分钟线并把收盘时刻
     * （09:30/10:45/22:00）归一到小时起点，与现货整点柱对齐；日/周/月/年用 AU0 日线，
     * 周/月/年按与现货相同的 aggregate 规则聚合。只用 time+volume，其余字段填 0，
     * alignVolume 只取这两项。任何异常/空数据返回 null。
     */
    private fun fetchSinaFuturesVolume(period: Period): List<Bar>? = try {
        val isHour = period == Period.H1 || period == Period.H4
        val svc = if (isHour)
            "InnerFuturesNewService.getFewMinLine?symbol=AU0&type=60"
        else
            "InnerFuturesNewService.getDailyKLine?symbol=AU0"
        var body = ""
        for (host in futuresHosts) {
            val txt = http("https://$host/futures/api/jsonp.php/var%20_T=/$svc",
                referer = "https://finance.sina.com.cn")
            val b = txt.substringAfter("=(", "").substringBeforeLast(")")
            if (b.trimStart().startsWith("[")) { body = b; break }
        }
        if (body.isBlank()) {
            null
        } else {
            val arr = org.json.JSONArray(body)
            val out = ArrayList<Bar>(arr.length())
            for (i in 0 until arr.length()) {
                val o = arr.optJSONObject(i) ?: continue
                var dt = o.optString("d")
                val vol = o.optString("v").toDoubleOrNull() ?: continue
                if (vol <= 0.0 || dt.length < 10) continue
                // 小时线收盘时刻归一到小时起点，与现货整点柱对齐（否则量全记 0）
                if (isHour && dt.length >= 13) dt = dt.substring(0, 13) + ":00"
                out.add(Bar(dt, parseEpoch(dt), 0.0, 0.0, 0.0, 0.0, vol))
            }
            val bars = if (out.isEmpty()) null else out
            if (bars != null && !isHour && period != Period.DAY) aggregate(bars, period) else bars
        }
    } catch (e: Exception) {
        Log.w(TAG, "sina futures volume($period): ${e.message}")
        null
    }

    /** A193：K 线结果带来源 + 自检诊断，UI 明确标注来源、绝不假装实时。 */
    data class BarsResult(
        val bars: List<Bar>?, val source: String, val cached: Boolean,
        val diag: String = ""
    )

    /**
     * A193 六级兜底 + 自检诊断：东财 → 新浪外汇分钟线 → 新浪期货日线 → 新浪外汇日线
     * → 本地缓存 → APK 内置离线种子。任一级成功即写缓存；每级结果写入 diag 供 UI 显示。
     * 2026-12-11 根因：真机现价显示"新浪财经"但六周期 K 线全空，本机无法复现真机网络，
     * 故加 ①诊断行（一次截图定位真机究竟哪个源失败）②内置真实 K 线种子（保证永不空白、
     * 明确标注"离线快照"绝不假装实时）。东财整域断连、新浪外盘无免费分钟线的结论见 A190/A192。
     */
    suspend fun fetchBarsWithFallback(period: Period, ctx: android.content.Context): BarsResult =
        withContext(Dispatchers.IO) {
            val diag = StringBuilder()
            fun mark(s: String) { diag.append(s).append(" "); Log.d(TAG, "diag[$period] $s") }
            fun nRoot(list: List<Bar>?): String = if (list.isNullOrEmpty()) "空" else "${list.size}根"
            try {
                val isHour = period == Period.H1 || period == Period.H4
                // A209 一级（仅 H1/H4）：新浪原生 1h 长历史 + COMEX 期货量对齐，H4 由 1h 聚合。
                // 解决真机 H4 仅 32 根（东财 128 根 1h 硬顶 ÷4）——新浪原生近千根，取近 180 根。
                if (isHour) {
                    val hourBars = buildHourBars(period)
                    mark("小时聚合:${nRoot(hourBars)}")
                    if (!hourBars.isNullOrEmpty()) {
                        saveBars(ctx, period, hourBars)
                        return@withContext BarsResult(hourBars, "新浪财经", false, diag.toString())
                    }
                }
                val src = if (period.need合成) Period.H1 else period
                // 二级：东财现货 + COMEX 期货量（小时级此处降为兜底；日/周/月/年仍是主源）
                val spot = fetchRaw(src, "122.XAU")
                mark("东财:${nRoot(spot)}")
                if (!spot.isNullOrEmpty()) {
                    // A217：期货代理量走多源兜底（东财 GC00Y → 新浪沪金 AU0），任一级失败只当无量
                    val volumes = fetchFuturesVolumes(src)
                    val result = if (period.need合成) merge4h(alignVolume(spot, volumes)) else alignVolume(spot, volumes)
                    if (!result.isNullOrEmpty()) {
                        saveBars(ctx, period, result)
                        return@withContext BarsResult(result, "东方财富", false, diag.toString())
                    }
                }
                // 三级：新浪外汇分钟线（小时级再兜一层原生柱；日/周/月/年此路本就返回 null）
                val sinaMin = fetchSinaForexMin(period)
                mark("外汇分:${nRoot(sinaMin)}")
                if (!sinaMin.isNullOrEmpty()) {
                    // A218：兜底价格也注入期货真实量（隔离失败只当无量）
                    val withVol = withFallbackVolume(period, sinaMin)
                    saveBars(ctx, period, withVol)
                    return@withContext BarsResult(withVol, "新浪财经", false, diag.toString())
                }
                // 三级：新浪期货日线（日/周/月/年由日线聚合）
                if (!period.need合成) {
                    val daily = fetchSinaDaily()
                    val result = if (daily.isNullOrEmpty()) null else aggregate(daily, period)
                    mark("期货日:${nRoot(result)}")
                    if (!result.isNullOrEmpty()) {
                        val withVol = withFallbackVolume(period, result)
                        saveBars(ctx, period, withVol)
                        return@withContext BarsResult(withVol, "新浪财经", false, diag.toString())
                    }
                    // 四级：新浪外汇日线（CN 接口族外的另一路，日线保底）
                    val fxDay = fetchSinaForexDay(period)
                    mark("外汇日:${nRoot(fxDay)}")
                    if (!fxDay.isNullOrEmpty()) {
                        val withVol = withFallbackVolume(period, fxDay)
                        saveBars(ctx, period, withVol)
                        return@withContext BarsResult(withVol, "新浪财经", false, diag.toString())
                    }
                }
                // 五级：本地缓存
                val cached = loadBars(ctx, period)
                mark("缓存:${nRoot(cached)}")
                if (!cached.isNullOrEmpty())
                    return@withContext BarsResult(cached, "本地缓存", true, diag.toString())
                // 六级：APK 内置离线种子（真实数据快照，明确非实时）
                val seed = loadSeedBars(ctx, period)
                mark("种子:${nRoot(seed)}")
                if (!seed.isNullOrEmpty())
                    return@withContext BarsResult(seed, "离线快照", true, diag.toString())
                BarsResult(null, "", false, diag.toString())
            } catch (e: Exception) {
                Log.w(TAG, "bars fallback ${period.label}: ${e.message}")
                mark("异常:${e.message}")
                val cached = try { loadBars(ctx, period) } catch (_: Exception) { null }
                if (!cached.isNullOrEmpty()) return@withContext BarsResult(cached, "本地缓存", true, diag.toString())
                val seed = try { loadSeedBars(ctx, period) } catch (_: Exception) { null }
                if (!seed.isNullOrEmpty()) return@withContext BarsResult(seed, "离线快照", true, diag.toString())
                BarsResult(null, "", false, diag.toString())
            }
        }

    /**
     * A205：首帧本地快读——只读本地缓存 + APK 内置种子，不联网，毫秒级返回。
     * 供 GoldScreen 进入/切周期时立即出图；网络拉取在后台异步覆盖。
     * 从根上杜绝「现价先到、K 线未到」时误判的「K 线加载失败，请重试」闪帧。
     * 来源照旧标注（本地缓存/离线快照），绝不假装实时。
     */
    fun fetchBarsLocalFast(period: Period, ctx: android.content.Context): BarsResult {
        val cached = loadBars(ctx, period)
        if (!cached.isNullOrEmpty()) return BarsResult(cached, "本地缓存", true)
        val seed = loadSeedBars(ctx, period)
        if (!seed.isNullOrEmpty()) return BarsResult(seed, "离线快照", true)
        return BarsResult(null, "", false)
    }

    /**
     * A192 新浪外汇 K 线（东财断连时的小时线主力兜底）。
     * 实测 NewForexService.getMinKline?symbol=fx_sxauusd&scale=60|240&datalen=N
     * 返回 [{"d":"yyyy-MM-dd HH:mm:ss","o","l","h","c"}]，价格字段为美元价/10000
     * （0.3737→3737），已与 hf_XAU 现价交叉验证一致，故 ×10000 校准。
     * 仅供小时线(H1→scale=60、H4→scale=240)：长周期交给下一级新浪日线源（量级天然正确、
     * 按日聚合更准），避免把 4h 柱误当 1 根日线。小时线为原生柱，不再本地合成。
     * 成交量：现货 OTC 无统一量，本源 volume 记 0（UI 已标注 COMEX 期货代理量规则）。
     */
    // A193：新浪外汇域名轮换。真机现价走 hq.sinajs.cn 可达、vip.stock 可能 DNS/链路不通，
    // 故同一接口在多子域上轮流试；任一成功即返回，全部失败才返回 null。
    private val forexHosts = listOf(
        "vip.stock.finance.sina.com.cn",
        "stock2.finance.sina.com.cn",
        "hq.sinajs.cn",
        "finance.sina.com.cn"
    )

    private fun fetchSinaForexMin(period: Period): List<Bar>? {
        if (period != Period.H1 && period != Period.H4) return null
        val scale = if (period == Period.H1) 60 else 240
        for (host in forexHosts) {
            val out = try {
                val url = "https://$host/forex/api/jsonp.php/var%20_t=/" +
                    "NewForexService.getMinKline?symbol=fx_sxauusd&scale=$scale&datalen=$BARS_LIMIT"
                val txt = http(url, referer = "https://finance.sina.com.cn")
                val body = txt.substringAfter("=(", "").substringBeforeLast(")")
                if (!body.trimStart().startsWith("[")) continue
                val arr = org.json.JSONArray(body)
                val parsed = ArrayList<Bar>(arr.length())
                for (i in 0 until arr.length()) {
                    val obj = arr.optJSONObject(i) ?: continue
                    val dt = obj.optString("d")
                    // 反爬/接口漂移防护：字段量级须落在合理金价区间，否则跳过，绝不喂脏数据。
                    val o = obj.optDouble("o", Double.NaN) * 10_000.0
                    val h = obj.optDouble("h", Double.NaN) * 10_000.0
                    val l = obj.optDouble("l", Double.NaN) * 10_000.0
                    val c = obj.optDouble("c", Double.NaN) * 10_000.0
                    if (dt.length < 16) continue
                    if (!o.isFinite() || !c.isFinite() || o < 100.0 || o > 100_000.0) continue
                    parsed.add(Bar(dt.substring(0, 16), parseEpoch(dt), o, h, l, c, 0.0))
                }
                parsed
            } catch (e: Exception) {
                Log.w(TAG, "sina forex min($period) @$host: ${e.message}")
                null
            }
            if (!out.isNullOrEmpty()) return out
        }
        return null
    }

    /** 新浪外汇日线（日/周/月/年兜底）：NewForexService.getDayKLine，返回 CSV 串，价格已是美元量级。 */
    private fun fetchSinaForexDay(period: Period): List<Bar>? = try {
        val url = "https://vip.stock.finance.sina.com.cn/forex/api/jsonp.php/var%20_t=/" +
            "NewForexService.getDayKLine?symbol=fx_sxauusd"
        val txt = http(url, referer = "https://finance.sina.com.cn")
        val body = txt.substringAfter('"', "").substringBefore('"')
        val out = ArrayList<Bar>()
        body.split("|").forEach { row ->
            // 每行: yyyy-MM-dd,open,close,high,low,（空）
            val f = row.split(",")
            if (f.size < 5) return@forEach
            val op = f[1].toDoubleOrNull() ?: return@forEach
            if (op < 100.0 || op > 100_000.0) return@forEach
            out.add(Bar(f[0], parseEpoch(f[0]), op,
                f[3].toDoubleOrNull() ?: op, f[4].toDoubleOrNull() ?: op,
                f[2].toDoubleOrNull() ?: op, 0.0))
        }
        if (out.isEmpty()) null else aggregate(out, period)
    } catch (e: Exception) {
        Log.w(TAG, "sina forex day($period): ${e.message}")
        null
    }

    /** 新浪外盘日线 JSONP：取最近 limit 根，字段同东财 OHLC（量恒 0，由期货量另注入）。 */
    private fun fetchSinaDaily(limit: Int = BARS_LIMIT): List<Bar>? = try {
        val url = "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_XAU=/" +
            "GlobalFuturesService.getGlobalFuturesDailyKLine?symbol=XAU"
        val txt = http(url, referer = "https://finance.sina.com.cn")
        val body = txt.substringAfter("=(", "").substringBeforeLast(");")
        val arr = org.json.JSONArray(body)
        val out = ArrayList<Bar>(arr.length())
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val dt = o.optString("date")
            val op = o.optString("open").toDoubleOrNull() ?: continue
            val cl = o.optString("close").toDoubleOrNull() ?: continue
            val hi = o.optString("high").toDoubleOrNull() ?: continue
            val lo = o.optString("low").toDoubleOrNull() ?: continue
            out.add(Bar(dt, parseEpoch(dt), op, hi, lo, cl, 0.0))
        }
        if (out.size > limit) out.takeLast(limit) else out
    } catch (e: Exception) {
        Log.w(TAG, "sina daily: ${e.message}")
        null
    }

    /** 日线聚合为周/月/年：首开/最高/最低/末收；日线原样返回。 */
    private fun aggregate(daily: List<Bar>, period: Period): List<Bar> {
        if (period == Period.DAY) return daily
        val keyOf: (Bar) -> String = when (period) {
            Period.WEEK -> { b -> "W" + (b.epochSec / 604_800L) }
            Period.MONTH -> { b -> b.time.substring(0, minOf(7, b.time.length)) }
            Period.YEAR -> { b -> b.time.substring(0, minOf(4, b.time.length)) }
            else -> { b -> b.time }
        }
        val buckets = LinkedHashMap<String, MutableList<Bar>>()
        daily.forEach { buckets.getOrPut(keyOf(it)) { ArrayList() }.add(it) }
        return buckets.values.map { list ->
            val sorted = list.sortedBy { it.epochSec }
            Bar(sorted.first().time, sorted.first().epochSec,
                sorted.first().open, sorted.maxOf { it.high },
                sorted.minOf { it.low }, sorted.last().close,
                sorted.sumOf { it.volume })
        }.takeLast(BARS_LIMIT)
    }

    /** 缓存编码：每行 time|epoch|o|h|l|c|v；首行是保存时刻毫秒。 */
    private fun encodeBars(bars: List<Bar>): String =
        System.currentTimeMillis().toString() + "\n" + bars.joinToString(";") { b ->
            listOf(b.time, b.epochSec.toString(), b.open, b.high, b.low, b.close, b.volume)
                .joinToString("|")
        }

    private fun saveBars(ctx: android.content.Context, period: Period, bars: List<Bar>) {
        try {
            Preferences.setGoldBars(ctx, period.name, encodeBars(bars))
        } catch (e: Exception) {
            Log.w(TAG, "save bars cache: ${e.message}")
        }
    }

    private fun loadBars(ctx: android.content.Context, period: Period): List<Bar>? = try {
        val spec = Preferences.getGoldBars(ctx, period.name)
        if (spec.isBlank()) null else {
            val body = spec.substringAfter('\n', "")
            val out = ArrayList<Bar>()
            body.split(';').forEach { row ->
                val f = row.split('|')
                if (f.size >= 7) out.add(Bar(f[0], f[1].toLongOrNull() ?: 0L,
                    f[2].toDoubleOrNull() ?: return@forEach,
                    f[3].toDoubleOrNull() ?: return@forEach,
                    f[4].toDoubleOrNull() ?: return@forEach,
                    f[5].toDoubleOrNull() ?: return@forEach,
                    f[6].toDoubleOrNull() ?: 0.0))
            }
            if (out.isEmpty()) null else out
        }
    } catch (e: Exception) {
        Log.w(TAG, "load bars cache: ${e.message}")
        null
    }

    /** A193：APK 内置离线 K 线种子（assets/gold_seed.json，真实历史快照）。
     *  仅在所有网络源 + 本地缓存全失败时启用，UI 标注"离线快照"，绝不假装实时。 */
    @Volatile
    private var seedCache: Map<String, List<Bar>>? = null

    private fun loadSeedBars(ctx: android.content.Context, period: Period): List<Bar>? {
        try {
            if (seedCache == null) {
                val txt = ctx.assets.open("gold_seed.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
                val root = JSONObject(txt)
                val all = root.optJSONObject("bars") ?: return null
                val map = HashMap<String, List<Bar>>()
                for (key in listOf("H1", "H4", "DAY", "WEEK", "MONTH", "YEAR")) {
                    val arr = all.optJSONArray(key) ?: continue
                    val bars = ArrayList<Bar>(arr.length())
                    for (i in 0 until arr.length()) {
                        val r = arr.optJSONArray(i) ?: continue
                        if (r.length() < 5) continue
                        // 种子数组顺序: [time, open, high, low, close, volume]
                        bars.add(Bar(r.optString(0), parseEpoch(r.optString(0)),
                            r.optDouble(1), r.optDouble(2), r.optDouble(3), r.optDouble(4),
                            if (r.length() > 5) r.optDouble(5) else 0.0))
                    }
                    map[key] = bars
                }
                seedCache = map
            }
            return seedCache?.get(period.name)?.takeIf { it.isNotEmpty() }
        } catch (e: Exception) {
            Log.w(TAG, "load seed bars($period): ${e.message}")
            return null
        }
    }

    /** K 线：H4 由 1h 合成；其余直接用东财周期码。成交量用 COMEX 期货真实量对齐注入。 */
    suspend fun fetchBars(period: Period): List<Bar>? = withContext(Dispatchers.IO) {
        try {
            val src = if (period.need合成) Period.H1 else period
            val spot = fetchRaw(src, "122.XAU") ?: return@withContext null
            // 期货量：失败只降级为 0（UI 标注"量源暂不可用"），绝不影响现货 K 线主链。
            // A217：东财 GC00Y 重试后仍失败 → 新浪沪金 AU0 兜底，全程吞异常不打断价格链。
            val volumes = fetchFuturesVolumes(src)
            val withVol = alignVolume(spot, volumes)
            if (period.need合成) merge4h(withVol) else withVol
        } catch (e: Exception) {
            Log.w(TAG, "bars ${period.label}: ${e.message}")
            null
        }
    }

    /** A206：根数上限统一常量。放开本地默认 240 根硬顶，六周期一致拉满，
     *  缩放能看到的历史由数据本身根数决定，不再人为截断。 */
    private const val BARS_LIMIT = 1000

    /** A209（2026-12-11 用户："根数不需要太多，手机不好显示"）：
     *  H1/H4 从新浪原生长历史里只取近 HOURS_BARS_CAP 根——比真机旧包 H4=32 根多约 5 倍、
     *  又不像原生近千根那样在手机上铺满看不清；配合缩放（初始可见 60 根）横滑看历史足够。
     *  单一源常量，守卫锁定，避免 H1/H4 各写一个数漂移。 */
    private const val HOURS_BARS_CAP = 180

    private fun fetchRaw(period: Period, secid: String): List<Bar>? {
        val url = "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=$secid" +
            "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61" +
            "&klt=${period.klt}&fqt=0&end=20500101&lmt=$BARS_LIMIT" +
            "&ut=fa5fd1943c7b386f172d6893dbfba10b"
        val txt = http(url, referer = null)
        val arr = JSONObject(txt).optJSONObject("data")?.optJSONArray("klines") ?: return null
        val out = ArrayList<Bar>(arr.length())
        for (i in 0 until arr.length()) {
            // klines 每行：时间,开盘,收盘,最高,最低,成交量,成交额,振幅,涨跌幅,涨跌额,换手率
            val f = arr.optString(i).split(",")
            if (f.size < 6) continue
            val dt = f[0]
            val epoch = parseEpoch(dt)
            val o = f[1].toDoubleOrNull() ?: continue
            val c = f[2].toDoubleOrNull() ?: continue
            val h = f[3].toDoubleOrNull() ?: continue
            val l = f[4].toDoubleOrNull() ?: continue
            val v = f.getOrNull(5)?.toDoubleOrNull() ?: 0.0
            out.add(Bar(dt, epoch, o, h, l, c, v))
        }
        return if (out.isEmpty()) null else out
    }

    /** 时间键归一到分钟：新浪 "yyyy-MM-dd HH:mm"（16 字符）与东财 "yyyy-MM-dd HH:mm:ss"
     *  （19 字符）必须对齐，否则量按整串匹配会全部记 0（A209 实测坑）。 */
    private fun volKey(t: String): String = if (t.length >= 16) t.substring(0, 16) else t

    /** 按时间字符串把期货真实量对齐到现货 K 线；找不到对应时间的柱量记 0。 */
    private fun alignVolume(spot: List<Bar>, futures: List<Bar>?): List<Bar> {
        if (futures.isNullOrEmpty()) return spot
        val byTime = HashMap<String, Double>(futures.size)
        futures.forEach { byTime[volKey(it.time)] = it.volume }
        return spot.map { b -> b.copy(volume = byTime[volKey(b.time)] ?: 0.0) }
    }

    /**
     * A218 举一反三：兜底路径（新浪价格 bars）也要注入期货真实量，否则东财整域断连时
     * 日/周/月/年走新浪日线、H1/H4 走新浪外汇分钟 → 量柱全空。仅注入量、失败原样返回
     * 价格 bars（A210 隔离），绝不因量源抖动打断已拿到手的 K 线价格链。
     */
    private fun withFallbackVolume(period: Period, priceBars: List<Bar>): List<Bar> = try {
        alignVolume(priceBars, fetchFuturesVolumes(period))
    } catch (e: Exception) {
        Log.w(TAG, "fallback volume inject($period): ${e.message}")
        priceBars
    }

    /** A209：H1/H4 统一走新浪原生 1h 长历史 + COMEX 期货量对齐注入。
     *  TradingView 的分时周期全部由 1 分钟基础数据聚合——这里等价地由 1h 基础数据聚合：
     *  ① 价格取新浪 fx_sxauusd scale=60（真机约 1000 根，远多于东财 128 根硬顶）；
     *  ② 量取东财 COMEX 期货 GC00Y 的 1h 真实量，按分钟时间键对齐（近段覆盖、早期记 0）；
     *  ③ H4 由这批已注入量的 1h 柱 merge4h 合成——OHLC 与量时间桶完全自洽；
     *  ④ 统一截取近 HOURS_BARS_CAP 根，手机友好。
     *  任何一级失败只降级（量为 0 / 用东财源），绝不影响出图。 */
    private fun buildHourBars(period: Period): List<Bar>? {
        val baseH1 = fetchSinaForexMin(Period.H1) ?: return null
        if (baseH1.isEmpty()) return null
        // A210：量注入是「锦上添花」，必须隔离——期货源抖动/解析失败只当这几根柱无量，
        // 绝不能像真机那样冒泡打断新浪 1h 价格链（→ 偶发落旧缓存 H4=32 根、diag 无源标记）。
        val volumes = try {
            // A217：东财 GC00Y → 新浪沪金 AU0 多源兜底；任一级异常只当无量，不打断新浪 1h 价格链
            fetchFuturesVolumes(Period.H1)
        } catch (e: Exception) {
            Log.w(TAG, "hour volume inject: ${e.message}")
            null
        }
        val withVol = alignVolume(baseH1, volumes)
        // 先对全量 1h 聚合、再截取：若先截 180 根再合成，H4 只剩 ~45 根（仍太少）。
        return if (period == Period.H4)
            merge4h(withVol)?.takeLast(HOURS_BARS_CAP)
        else
            withVol.takeLast(HOURS_BARS_CAP)
    }

    /** 每 4 根 1h 合成一根 4h：OHLC 取首开/最高/最低/末收，成交量求和。 */
    private fun merge4h(hours: List<Bar>): List<Bar>? {
        if (hours.isEmpty()) return null
        val buckets = LinkedHashMap<Long, MutableList<Bar>>()
        for (b in hours) {
            val key = b.epochSec / 14_400L // 4h 块；epoch 为北京时间解析的秒
            buckets.getOrPut(key) { ArrayList() }.add(b)
        }
        val out = ArrayList<Bar>(buckets.size)
        for ((_, list) in buckets) {
            val sorted = list.sortedBy { it.epochSec }
            out.add(
                Bar(
                    time = sorted.first().time, epochSec = sorted.first().epochSec,
                    open = sorted.first().open, close = sorted.last().close,
                    high = sorted.maxOf { it.high }, low = sorted.minOf { it.low },
                    volume = sorted.sumOf { it.volume }
                )
            )
        }
        return if (out.isEmpty()) null else out
    }

    // ===== A188：时间轴刻度 + 主图指标（MA / BOLL）纯计算 =====

    /** 按周期把 K 线时间格式化为横轴刻度：时分/日/月/年，随拖动刷新。 */
    fun axisLabel(time: String, period: Period): String {
        val date = time.substringBefore(' ')
        val hm = time.substringAfter(' ', "")
        return when (period) {
            // 1h/4h 只显示时分：横轴 6 刻度密度下带日期会重叠，日期见顶部数据时刻。
            Period.H1, Period.H4 -> if (hm.length >= 5) hm.substring(0, 5) else date
            Period.DAY, Period.WEEK -> if (date.length >= 10) date.substring(5) else date
            Period.MONTH -> if (date.length >= 7) date.substring(2, 7) else date
            Period.YEAR -> if (date.length >= 4) date.substring(0, 4) else date
        }
    }

    /** 简单移动平均：返回与 closes 等长，前 n-1 项为 null。周期非法返回全 null。 */
    fun ma(closes: List<Double>, n: Int): List<Double?> {
        if (n <= 0 || n > closes.size) return List(closes.size) { null }
        val out = arrayOfNulls<Double>(closes.size)
        var sum = 0.0
        for (i in closes.indices) {
            sum += closes[i]
            if (i >= n) sum -= closes[i - n]
            if (i >= n - 1) out[i] = sum / n
        }
        return out.toList()
    }

    /** 布林带：中轨 20 日均线，上下轨 ±2 倍总体标准差。 */
    fun boll(closes: List<Double>, n: Int = 20, k: Double = 2.0): Boll {
        val mid = ma(closes, n)
        val up = arrayOfNulls<Double>(closes.size)
        val low = arrayOfNulls<Double>(closes.size)
        for (i in closes.indices) {
            val m = mid[i] ?: continue
            val from = i - n + 1
            var variance = 0.0
            for (j in from..i) variance += (closes[j] - m) * (closes[j] - m)
            val sd = kotlin.math.sqrt(variance / n)
            up[i] = m + k * sd
            low[i] = m - k * sd
        }
        return Boll(up.toList(), mid, low.toList())
    }

    data class Boll(val up: List<Double?>, val mid: List<Double?>, val low: List<Double?>)

    /** A210：真机偶发java.io.IOException(unexpected end of stream)——移动网络读响应中途断流。
     *  原来 http() 只 finally 不 catch，异常冒泡贯穿 fetchRaw→buildHourBars→整个兜底链，
     *  直接落外层 catch 返回旧缓存（H4 偶发 32 根、diag 无任何源标记的根因）。
     *  改为单点吞掉返回 null：任何一级网络失败只当「这一级没数据」，继续下一级兜底，
     *  绝不让一次抖动打断整条链。 */
    private fun http(url: String, referer: String?): String {
        val conn = try {
            URL(url).openConnection() as HttpURLConnection
        } catch (e: Exception) {
            Log.w(TAG, "http open: ${e.message}")
            return ""
        }
        return try {
            conn.requestMethod = "GET"
            // A193：真机移动网络下 2s/3s 过短易超时，放宽到 6s/10s（多级兜底仍可控）。
            conn.connectTimeout = 6_000
            conn.readTimeout = 10_000
            conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Android)")
            if (referer != null) conn.setRequestProperty("Referer", referer)
            if (conn.responseCode !in 200..299) throw IllegalStateException("HTTP ${conn.responseCode}")
            conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
        } catch (e: Exception) {
            Log.w(TAG, "http read: ${e.message}")
            ""
        } finally {
            try { conn.disconnect() } catch (_: Exception) {}
        }
    }

    private fun parseEpoch(dt: String): Long = try {
        val fmt = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA).apply { timeZone = cnTz }
        fmt.parse(dt)?.time?.div(1000L) ?: 0L
    } catch (e: Exception) { 0L }

    private fun fmtClock(epochSec: Long): String {
        if (epochSec <= 0L) return "--:--:--"
        val fmt = SimpleDateFormat("HH:mm:ss", Locale.CHINA).apply { timeZone = cnTz }
        return fmt.format(Date(epochSec * 1000L))
    }

    /** 供 UI 显示"数据时刻"：把报价里的秒级时钟补上日期语义。 */
    fun clockLabel(q: Quote): String = "${q.timeText} · ${q.source}"
}
