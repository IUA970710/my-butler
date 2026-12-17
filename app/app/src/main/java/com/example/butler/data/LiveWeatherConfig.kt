package com.example.butler.data

import android.content.Context
import org.json.JSONObject

/**
 * A262（2026-12-17 用户拍板）：天气实况坐标/密钥改「本机权威」。
 *
 * 公开仓库与 APK 只放城市级占位坐标 + 占位 key，绝无用户住址坐标和真密钥。
 * 真值由用户从本机导入（一个 JSON 文件，字段同云端 weather_secrets.json），
 * 只存手机 SharedPreferences，不上传云端、不进公开仓库。
 *
 * 导入 JSON 格式（可选字段，缺哪个用占位默认）：
 * {
 *   "ride": {"lat": .., "lon": ..},
 *   "home": {"lat": .., "lon": ..},
 *   "ra_ak": "...", "ra_nano": "..."
 * }
 */
object LiveWeatherConfig {
    private const val NAME = "butler_weather_live"
    private const val KEY_HOME_LAT = "home_lat"
    private const val KEY_HOME_LON = "home_lon"
    private const val KEY_RIDE_LAT = "ride_lat"
    private const val KEY_RIDE_LON = "ride_lon"
    private const val KEY_RA_AK = "ra_ak"
    private const val KEY_RA_NANO = "ra_nano"
    private const val KEY_IMPORTED = "imported"

    // 城市级公开占位（惠州市中心，明显非住宅）：无导入时抓同城公开气象，数值仍真实，
    // 但 APK 反编译拿不到住址坐标。真坐标只来自本机导入。
    private const val PLACEHOLDER_LAT = "23.1100"
    private const val PLACEHOLDER_LON = "114.4200"
    private const val PLACEHOLDER_AK = "YOUR_QWEATHER_KEY"
    private const val PLACEHOLDER_NANO = "YOUR_QWEATHER_NANO_ID"

    data class Points(
        val homeLat: String, val homeLon: String,
        val rideLat: String, val rideLon: String,
        val raAk: String, val raNano: String,
        val imported: Boolean
    )

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)

    fun hasImport(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_IMPORTED, false)

    /** 读取生效坐标：有本机导入用真值，否则用城市级占位。 */
    fun current(ctx: Context): Points {
        val p = prefs(ctx)
        val imported = p.getBoolean(KEY_IMPORTED, false)
        fun get(key: String, fallback: String) = if (imported) p.getString(key, fallback) ?: fallback else fallback
        return Points(
            homeLat = get(KEY_HOME_LAT, PLACEHOLDER_LAT),
            homeLon = get(KEY_HOME_LON, PLACEHOLDER_LON),
            rideLat = get(KEY_RIDE_LAT, PLACEHOLDER_LAT),
            rideLon = get(KEY_RIDE_LON, PLACEHOLDER_LON),
            raAk = get(KEY_RA_AK, PLACEHOLDER_AK),
            raNano = get(KEY_RA_NANO, PLACEHOLDER_NANO),
            imported = imported
        )
    }

    /** 从本机 JSON 文本导入真坐标/密钥；格式非法返回 false，绝不部分写入。 */
    fun importJson(ctx: Context, text: String): Boolean {
        return try {
            val o = JSONObject(text)
            val home = o.optJSONObject("home")
            val ride = o.optJSONObject("ride")
            val num = Regex("-?\\d+(\\.\\d+)?")
            val hLat = home?.optString("lat")?.takeIf { it.matches(num) }
            val hLon = home?.optString("lon")?.takeIf { it.matches(num) }
            val rLat = ride?.optString("lat")?.takeIf { it.matches(num) }
            val rLon = ride?.optString("lon")?.takeIf { it.matches(num) }
            if (hLat == null || hLon == null || rLat == null || rLon == null) return false
            prefs(ctx).edit()
                .putString(KEY_HOME_LAT, hLat).putString(KEY_HOME_LON, hLon)
                .putString(KEY_RIDE_LAT, rLat).putString(KEY_RIDE_LON, rLon)
                .putString(KEY_RA_AK, o.optString("ra_ak", PLACEHOLDER_AK))
                .putString(KEY_RA_NANO, o.optString("ra_nano", PLACEHOLDER_NANO))
                .putBoolean(KEY_IMPORTED, true)
                .apply()
            true
        } catch (_: Exception) {
            false
        }
    }

    /** APP 内输入面板直接保存真坐标/密钥；格式非法返回 false，绝不部分写入。 */
    fun savePoints(
        ctx: Context,
        homeLat: String, homeLon: String,
        rideLat: String, rideLon: String,
        raAk: String, raNano: String
    ): Boolean {
        val num = Regex("-?\\d+(\\.\\d+)?")
        val vals = listOf(homeLat, homeLon, rideLat, rideLon).map { it.trim() }
        if (vals.any { !it.matches(num) }) return false
        prefs(ctx).edit()
            .putString(KEY_HOME_LAT, vals[0]).putString(KEY_HOME_LON, vals[1])
            .putString(KEY_RIDE_LAT, vals[2]).putString(KEY_RIDE_LON, vals[3])
            .putString(KEY_RA_AK, raAk.trim().ifBlank { PLACEHOLDER_AK })
            .putString(KEY_RA_NANO, raNano.trim().ifBlank { PLACEHOLDER_NANO })
            .putBoolean(KEY_IMPORTED, true)
            .apply()
        return true
    }

    /** 清除本机导入，恢复公开占位坐标。 */
    fun clear(ctx: Context) = prefs(ctx).edit().clear().apply()
}
