package com.example.butler.data

import android.content.Context
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import kotlin.math.roundToInt
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * 天气实况秒级直抓（2026-11-28 用户拍板）。
 *
 * 背景：下拉刷新走 GitHub Actions 云端重算要 84-102 秒，体验差。
 * 用户新方案：天气实况（气温/湿度/体感/十分钟平均风/AQI）由 APP 直接抓
 * 广东气象 gd121 接口，1-3 秒更新；柱状图等预报数据仍由云端定时重算。
 *
 * 数据源：https://wxc.gd121.cn（广东气象境内节点，HTTPS、无 token、免费）
 * 坐标/密钥（A262 本机权威）：公开 APK 只内置城市级占位坐标；真坐标由用户从本机
 * 导入到 LiveWeatherConfig（只存手机、不上云、不进公开仓库）。未导入时用占位抓同城气象。
 *  - home 点位 → 气温/湿度/体感
 *  - ride 点位 → 风况（A335 对齐缤纷微天气小程序）
 * 返回 JSONP（回调名随请求变化，如 getdata(...) / jsonp(...)），按首个 '(' 到末个 ')' 提取。
 * 任何异常一律返回 null——刷新绝不能让 APP 崩溃（P0 铁律）。
 *
 * A335（2026-12-24 用户拍板）：保留「十分钟平均风 X.X m/s（N 级）」标签与数值，
 * 数值优先与缤纷微天气小程序同源对齐（Ra nowWeather.windSpeed，按骑行点坐标抓），
 * 并列小程序原文 windDirection+windPowerLevel 便于核对；反编译小程序 H5
 * （mp.gd121.cn/scripts/gdqx/main.js）确认其合并逻辑为
 *   sk_w = Ra.nowWeather.windDirection + Ra.nowWeather.windPowerLevel ?? 老 gd121 最近站点 sk_w
 * Ra 异常时回退骑行点坐标最近的 gd121 站点数值（sk_ss_wp → sk_wp，保留 A278/A334 过滤）
 * + 该站点 sk_w 原文（与小程序 JS 同一兜底链）。
 */
object LiveWeather {
    private const val TAG = "LiveWeather"
    private const val BASE =
        "https://wxc.gd121.cn/gdecloud/servlet/servletcityweatherall4" +
        "?DISTRICTCODE=441300&FROM=gd121_441300"

    // A72（2026-12-01 认知翻转）：缤纷微天气小程序同款 Ra 引擎。
    // 反编译小程序 H5（wxc.gd121.cn/main.js）确认：湿度 = nowWeather.humidity（去 %），
    // 不是露点反算。A32 历史"露点反算≈小程序"只是两次巧合；今天 sk_V12310=sk_t → 反算 100%。
    private const val RA_BASE = "https://w.gd121.cn/dmz/pm2/output/getDataInterface"
    // A262：真坐标/真 key 不再硬编码，统一从 LiveWeatherConfig（本机导入）读取。

    // A278：气象缺测哨兵值。gd121 实测 5 位 99999；国标 QX/T 515-2019 通用特征值
    // 999999（缺测）/999998（不观测）/999996（无数据）同样拦截。
    private val SENTINELS = setOf(99999.0, 999999.0, 999998.0, 999996.0,
        -999.0, -9999.0, -99999.0)

    /**
     * A278：数值有效性判定。缺测/哨兵/物理越界一律视为无效。
     * 与 Python weather_gd._num 同口径，保证 APP 秒更条与云端报告一致。
     */
    private fun validDouble(raw: String?, lo: Double, hi: Double): Double? {
        val s = raw?.trim().orEmpty()
        if (s.isEmpty() || s == "null" || s == "NA") return null
        val v = s.toDoubleOrNull() ?: return null
        if (v in SENTINELS || v < lo || v > hi) return null
        return v
    }

    /** 保留接口原字符串（零视觉变化），仅拦截无效值。 */
    private fun validText(raw: String?, lo: Double, hi: Double): String {
        val s = raw?.trim().orEmpty()
        return if (validDouble(s, lo, hi) != null) s else "—"
    }

    /** 小程序同款 Ra 引擎实况（湿度 + 风况）。 */
    private data class RaNow(
        val humidity: String?,
        val windSpeed: Double?,   // nowWeather.windSpeed（m/s）
        val windText: String?     // nowWeather.windDirection + windPowerLevel（小程序原文）
    )

    /** 实况数据快照。 */
    data class Now(
        val homeTemp: String,      // 居家点 气温
        val homeFeel: String,      // 居家点 体感
        val homeRh: String,        // 居家点 湿度
        val rideWind: String,      // 骑行点 风况（小程序同款；异常回退最近站点）
        val windSource: String,    // 风况来源标注（小程序 Ra / 最近站）
        val aqi: String,           // AQI
        val weatherText: String,   // 天气现象
        val obsTime: String,       // 观测时刻
        val stamp: String          // 刷新时刻（北京时间 HH:MM）
    ) {
        /** 用于防呆比较：两次实况内容是否一致。 */
        fun signature(): String = "$homeTemp|$homeFeel|$homeRh|$rideWind|$aqi|$weatherText|$obsTime"
    }

    /**
     * 并发抓两个点位 + 两处 Ra 实况。IO 线程调用。
     * @return 实况快照；任一关键字段缺失或抓失败返回 null。
     */
    suspend fun fetch(ctx: Context): Now? = withContext(Dispatchers.IO) {
        try {
            val cfg = LiveWeatherConfig.current(ctx)
            val home = async { fetchPoint(cfg.homeLat, cfg.homeLon) }
            val ride = async { fetchPoint(cfg.rideLat, cfg.rideLon) }
            val raHome = async { fetchRaNow(cfg.homeLat, cfg.homeLon, cfg.raAk, cfg.raNano) }
            val raRide = async { fetchRaNow(cfg.rideLat, cfg.rideLon, cfg.raAk, cfg.raNano) }
            val h = home.await()
            val r = ride.await()
            if (h == null || r == null) {
                Log.w(TAG, "fetch failed home=${h != null} ride=${r != null}")
                return@withContext null
            }
            // A335：保留「十分钟平均风 X.X m/s（N 级）」主显示，数值优先取小程序 Ra windSpeed，
            // 并列小程序原文 windDirection+windPowerLevel 便于核对；Ra 异常回退骑行点最近
            // gd121 站点数值（sk_ss_wp → sk_wp，A278/A334 过滤仍在）+ 该站点 sk_w 原文。
            val raRideNow = raRide.await()
            val stationWind = nvl(r.optString("sk_w", ""))
            val station = r.optString("sk_name", "").trim().ifBlank { "gd121" }
            val stationMs = formatWind10m(
                r.optString("sk_ss_wp", ""),
                r.optString("sk_wp", "")
            )
            val (rideWind, windSource) = when {
                raRideNow?.windSpeed != null && raRideNow.windText != null ->
                    "${formatWindMs(raRideNow.windSpeed)} · ${raRideNow.windText}" to "小程序 Ra"
                stationWind != "—" ->
                    "$stationMs · $stationWind" to "最近站 $station"
                else -> stationMs to "最近站 $station（风速降级）"
            }
            // A72：湿度以小程序同款 Ra nowWeather.humidity 为准（真正和小程序一致）；
            // Ra 失败回退老 sk_h（与小程序 JS 的 ?? u.sk_h 兜底一致），绝不显示"—"。
            val rhFromRa = raHome.await()?.humidity
            Now(
                // A278：气温/体感/湿度/AQI 全部经有效值过滤，缺测显示 —，不臆造 99999。
                homeTemp = validText(h.optString("sk_t", ""), -90.0, 60.0),
                homeFeel = validText(h.optString("sk_t_feel", ""), -90.0, 60.0),
                homeRh = rhFromRa ?: validText(h.optString("sk_h", ""), 0.0, 100.0),
                rideWind = rideWind,
                windSource = windSource,
                aqi = validText(h.optString("pm_aqi", ""), 0.0, 1000.0),
                weatherText = nvl(h.optString("sk_s", "")),
                obsTime = nvl(h.optString("sk_time", "")),
                stamp = beijingHm()
            )
        } catch (e: Exception) {
            Log.w(TAG, "fetch error: ${e.message}")
            null
        }
    }

    private fun fetchPoint(lat: String, lon: String): JSONObject? {
        val url = URL("$BASE&LNG=$lon&LAT=$lat&jsoncallback=jsonp")
        val conn = url.openConnection() as HttpURLConnection
        return try {
            conn.requestMethod = "GET"
            conn.connectTimeout = 2_000
            conn.readTimeout = 3_000
            conn.setRequestProperty("User-Agent", "Mozilla/5.0")
            if (conn.responseCode !in 200..299) return null
            val txt = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            parseJsonp(txt)?.optJSONArray("rows")?.optJSONObject(0)
        } catch (e: Exception) {
            Log.w(TAG, "point $lat,$lon error: ${e.message}")
            null
        } finally {
            conn.disconnect()
        }
    }

    /** JSONP 回调名随请求变化（getdata/jsonp/...），按首 '(' 末 ')' 提取。 */
    private fun parseJsonp(txt: String): JSONObject? = try {
        val s = txt.indexOf('(')
        val e = txt.lastIndexOf(')')
        if (s < 0 || e <= s) null else JSONObject(txt.substring(s + 1, e))
    } catch (e: Exception) {
        Log.w(TAG, "jsonp parse: ${e.message}")
        null
    }

    /**
     * 十分钟平均风：m/s + 蒲福风力级（与 Python 端口径一致）。
     * A278：ss_wp 缺测时降级瞬时风 sk_wp；两者都无效返回 —。
     * 物理上限 150 m/s（超此值视为缺测，绝不显示 99999 m/s 12 级）。
     */
    private fun formatWind10m(ssRaw: String, wpRaw: String): String {
        val ss = validDouble(ssRaw, 0.0, 150.0)
        val wp = validDouble(wpRaw, 0.0, 150.0)
        // A334（2026-12-24 实测 sk_ss_wp=0 而 sk_wp=2.2、sk_w=西北风2级）：
        // gd121 十分钟平均风偶发填 0 作缺测占位，与同期有效瞬时风矛盾 → 降级瞬时风；
        // 真静风（wp 也=0）仍显示 0.0 m/s（0 级），不误伤。
        val ms = (ss?.takeIf { it > 0.0 }) ?: wp ?: ss ?: return "—"
        return formatWindMs(ms)
    }

    /** m/s → 「X.X m/s（N 级）」，A335 小程序 windSpeed 与最近站点共用同一换算。 */
    private fun formatWindMs(ms: Double): String {
        val level = when {
            ms < 0.3 -> 0
            ms < 1.6 -> 1
            ms < 3.4 -> 2
            ms < 5.5 -> 3
            ms < 8.0 -> 4
            ms < 10.8 -> 5
            ms < 13.9 -> 6
            ms < 17.2 -> 7
            ms < 20.8 -> 8
            ms < 24.5 -> 9
            ms < 28.5 -> 10
            ms < 32.7 -> 11
            else -> 12
        }
        return "%.1f m/s（%d 级）".format(Locale.US, ms, level)
    }

    /**
     * A72 / A335：抓缤纷微天气小程序同款 Ra 引擎 nowWeather（湿度 + 风况）。
     *
     * 反编译小程序 H5（mp.gd121.cn/scripts/gdqx/main.js）确认其合并逻辑：
     *   sk_h = f.nowWeather?.humidity ? 去掉"%" : u.sk_h
     *   sk_w = f.nowWeather.windDirection + f.nowWeather.windPowerLevel ? : u.sk_w
     * 单字段异常只置该字段为 null，由调用方分别回退 sk_h / 最近站点 sk_w（P0 不崩主线程）。
     * Ra 接口参数与小程序一致（ak/nano/encrypted=0），经纬度保留两位小数。
     */
    private fun fetchRaNow(lat: String, lon: String, ak: String, nano: String): RaNow? {
        return try {
            if (ak.startsWith("YOUR_") || nano.startsWith("YOUR_")) return null
            val la = "%.2f".format(Locale.US, lat.toDoubleOrNull() ?: return null)
            val lo = "%.2f".format(Locale.US, lon.toDoubleOrNull() ?: return null)
            val url = URL("$RA_BASE?ak=$ak&nano=$nano&encrypted=0&longitude=$lo&latitude=$la")
            val conn = url.openConnection() as HttpURLConnection
            try {
                conn.requestMethod = "GET"
                conn.connectTimeout = 2_000
                conn.readTimeout = 3_000
                conn.setRequestProperty("User-Agent", "Mozilla/5.0")
                if (conn.responseCode !in 200..299) return null
                val txt = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                val nw = JSONObject(txt).optJSONObject("data")?.optJSONObject("nowWeather")
                    ?: return null
                val hum = nw.optString("humidity", "").replace("%", "").trim()
                    .toDoubleOrNull()?.takeIf { it in 0.0..100.0 }?.roundToInt()?.toString()
                val dir = nw.optString("windDirection", "").trim()
                val lvl = nw.optString("windPowerLevel", "").trim()
                val windText = if (dir.isNotEmpty() && lvl.isNotEmpty()
                    && dir != "null" && lvl != "null") dir + lvl else null
                val windSpeed = validDouble(nw.optString("windSpeed", ""), 0.0, 150.0)
                RaNow(hum, windSpeed, windText)
            } finally {
                conn.disconnect()
            }
        } catch (e: Exception) {
            Log.w(TAG, "Ra now error: ${e.message}")
            null
        }
    }

    private fun nvl(s: String?): String =
        if (s.isNullOrBlank() || s == "null") "—" else s

    private fun beijingHm(): String {
        val f = SimpleDateFormat("HH:mm", Locale.US)
        f.timeZone = TimeZone.getTimeZone("Asia/Shanghai")
        return f.format(Date())
    }
}
