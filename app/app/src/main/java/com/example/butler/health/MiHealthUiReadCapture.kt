package com.example.butler.health

import android.content.Context
import android.provider.Settings
import org.json.JSONArray
import org.json.JSONObject

/** 健康专用只读界面捕获的本地落库/合并规则：仅butler_health_v1，默认关闭，不上云、不写其它模块。 */
object MiHealthUiReadCapture {
    private const val PREFS = "butler_health_v1"
    private const val OPT_IN = "mi_health_ui_read_opt_in_v1"
    private const val HEARTS = "mi_health_ui_hearts_v1"
    private const val OVERVIEWS = "mi_health_ui_sleep_overviews_v1"
    private const val SLEEPS = "mi_health_ui_sleep_records_v1"
    private const val LIMIT = 64
    private val LOCK = Any()
    private fun prefs(c: Context) = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    fun isOptedIn(c: Context): Boolean = synchronized(LOCK) { prefs(c).getBoolean(OPT_IN, false) }
    /** 只读系统已启用无障碍列表；不写系统设置，不自动授权。 */
    fun isSystemServiceEnabled(c: Context): Boolean = try { val flat = Settings.Secure.getString(c.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES).orEmpty(); flat.split(':').any { it.endsWith("com.example.butler/.health.MiHealthReadService") || it.endsWith("com.example.butler/com.example.butler.health.MiHealthReadService") } } catch (_: Exception) { false }
    fun setOptedIn(c: Context, on: Boolean): Boolean = synchronized(LOCK) { prefs(c).edit().putBoolean(OPT_IN, on).commit() }
    data class HeartRecord(val measuredAtLabel: String, val topBpm: Int, val rangeMinBpm: Int, val rangeMaxBpm: Int, val avgBpm: Int, val restingBpm: Int, val capturedAtMs: Long)
    data class SleepRecord(val dateLabel: String, val totalMinutes: Int, val awakeCount: Int, val awakeMinutes: Int, val remPercent: String, val remMinutes: Int, val lightPercent: String, val lightMinutes: Int, val deepPercent: String, val deepMinutes: Int, val efficiencyPercent: String, val capturedAtMs: Long)

    private fun readArray(c: Context, key: String): JSONArray = try { JSONArray(prefs(c).getString(key, "[]") ?: "[]") } catch (_: Exception) { JSONArray() }
    private fun writeArray(c: Context, key: String, a: JSONArray): Boolean = prefs(c).edit().putString(key, a.toString()).commit()
    private fun int(o: JSONObject, k: String): Int? = if (o.has(k)) o.optInt(k) else null
    fun heartRecords(c: Context): List<HeartRecord> = synchronized(LOCK) { val a = readArray(c, HEARTS); (0 until a.length()).mapNotNull { i -> try { val o = a.getJSONObject(i); HeartRecord(o.getString("at"), o.getInt("top"), o.getInt("min"), o.getInt("max"), o.getInt("avg"), o.getInt("rest"), o.getLong("cap")) } catch (_: Exception) { null } } }
    fun sleepRecords(c: Context): List<SleepRecord> = synchronized(LOCK) { val a = readArray(c, SLEEPS); (0 until a.length()).mapNotNull { i -> try { val o = a.getJSONObject(i); SleepRecord(o.getString("date"), o.getInt("total"), o.getInt("awake"), o.getInt("awakeMin"), o.getString("remPct"), o.getInt("remMin"), o.getString("lightPct"), o.getInt("lightMin"), o.getString("deepPct"), o.getInt("deepMin"), o.getString("eff"), o.getLong("cap")) } catch (_: Exception) { null } } }
    private fun replaceByKey(a: JSONArray, key: String, value: String, obj: JSONObject): JSONArray { val out = JSONArray(); var replaced = false; for (i in 0 until a.length()) { val old = a.optJSONObject(i) ?: continue; if (old.optString(key) == value) { if (old.optString("cap") == obj.optString("cap") && old.toString() == obj.toString()) return a; if (!replaced) { out.put(obj); replaced = true } } else out.put(old) }; if (!replaced) out.put(obj); while (out.length() > LIMIT) out.remove(0); return out }

    /** 只接受已解析的完整界面摘要；同显示时间幂等更新，不同键保留最近64条，不改其它健康/财务数据。 */
    fun ingest(c: Context, nodes: List<MiHealthUiRules.TextNode>, nowMs: Long): Boolean {
        if (nowMs <= 0L || nodes.isEmpty()) return false
        val hr = MiHealthUiRules.parseHeartDay(nodes).summary
        val overview = MiHealthUiRules.parseSleepDayOverview(nodes).overview
        val date = MiHealthUiRules.visibleSleepDate(nodes)
        val detail = if (date != null) MiHealthUiRules.parseSleepDetail(nodes).detail else null
        if (hr == null && overview == null && detail == null) return false
        synchronized(LOCK) {
            if (!isOptedIn(c)) return false
            var wrote = false
            if (hr != null) { val key = hr.measuredAtLabel; val o = JSONObject().put("key", key).put("at", key).put("top", hr.topBpm).put("min", hr.rangeMinBpm).put("max", hr.rangeMaxBpm).put("avg", hr.avgBpm).put("rest", hr.restingBpm).put("cap", nowMs); val old = readArray(c, HEARTS); val next = replaceByKey(old, "key", key, o); if (next !== old) wrote = writeArray(c, HEARTS, next) || wrote }
            if (overview != null) { val o = JSONObject().put("key", overview.dateLabel).put("date", overview.dateLabel).put("total", overview.totalMinutes).put("src", overview.sourceKind.name).put("cap", nowMs); val old = readArray(c, OVERVIEWS); val next = replaceByKey(old, "key", overview.dateLabel, o); if (next !== old) wrote = writeArray(c, OVERVIEWS, next) || wrote }
            if (detail != null && date != null && overview == null) {
                val saved = readArray(c, OVERVIEWS); var overviewTotal: Int? = null; for (i in 0 until saved.length()) { val ov = saved.optJSONObject(i); if (ov?.optString("key") == date && ov.optString("src") == MiHealthUiRules.SleepSourceKind.XIAOMI_BAND.name) overviewTotal = ov.optInt("total", -1).takeIf { it > 0 } }
                if (overviewTotal != null) { val o = JSONObject().put("key", date).put("date", date).put("total", overviewTotal).put("awake", detail.awakeCount).put("awakeMin", detail.awakeMinutes).put("remPct", detail.rem.percent.toPlainString()).put("remMin", detail.rem.totalMinutes).put("lightPct", detail.light.percent.toPlainString()).put("lightMin", detail.light.totalMinutes).put("deepPct", detail.deep.percent.toPlainString()).put("deepMin", detail.deep.totalMinutes).put("eff", detail.efficiencyPercent.toPlainString()).put("cap", nowMs); val old = readArray(c, SLEEPS); val next = replaceByKey(old, "key", date, o); if (next !== old) wrote = writeArray(c, SLEEPS, next) || wrote }
            }
            return wrote
        }
    }
}