package com.example.butler.data

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.OutputStream
import java.net.HttpURLConnection
import java.net.URL

/**
 * 报告下拉刷新：触发云端用最新数据源重算报告，等完成后由调用方重新拉回。
 *
 * 对应云端 workflow refresh-report.yml，全程不发信（B13 发信链路冻结）：
 *   weather -> build_report.py（实况/十分钟平均风/柱状图全量重算）
 *   etf     -> daily_update.py --force（重新抓行情）
 *   flight  -> check.py --dry --force（重新查龙江/春秋/南航/海航/长龙五家官网 + travelpayouts）
 *
 * 时序：dispatch（约 1s）→ 云端重算（实测 20-40s）→ 轮询 run 完成 → 回调重拉报告。
 * 转圈一次完成，用户体感 25-40 秒。任一环节失败都会回调，绝不把用户晾在转圈页。
 */
object ReportRefresh {
    private const val WORKFLOW = "refresh-report.yml"
    private const val ACCEPT = "application/vnd.github+json"
    // 2026-11-28 事故根因：云端重算实测 84-102 秒（每次重装 playwright chromium 150MB），
    // 但超时只有 90/40 秒 → APP 提前放弃、拉到旧报告，云端后来成功了时间戳也没被拉到。
    // 修复①：云端加 chromium 缓存把重算压到 ~40 秒（见 refresh-report.yml）；
    // 修复②：APP 超时放宽到 150 秒覆盖云端最坏情况，确保"云端成功=用户看到时间戳前进"。
    private const val TIMEOUT_MS = 150_000L
    // ETF 与其余统一超时：ETF 境内源在境外 runner 偶发慢，绝不能再 40 秒就放弃——
    // 用户下拉就是等最新数据，提前放弃等于白刷（14:xx 实测时间戳停在 13:35 的根因）。
    private const val ETF_TIMEOUT_MS = 150_000L
    private const val POLL_INTERVAL_MS = 3_000L // 每 3 秒查一次 run 状态

    /** 报告页面 key -> workflow task_id（当前一致，显式映射便于以后调整）。 */
    fun taskIdFor(reportKey: String): String = when (reportKey) {
        "weather" -> "weather"
        "etf" -> "etf"
        "flight" -> "flight"
        else -> reportKey
    }

    /**
     * 触发重算并等待完成。在 IO 线程调用。
     * @return true=云端重算成功完成；false=失败/超时（调用方仍应重拉一次缓存，避免转圈）。
     */
    suspend fun refresh(ctx: Context, reportKey: String): Boolean = withContext(Dispatchers.IO) {
        val token = Preferences.getToken(ctx)
        val repo = Preferences.getRepo(ctx)
        val parts = repo.split("/")
        if (token.isBlank() || parts.size != 2) return@withContext false
        val taskId = taskIdFor(reportKey)

        // 1) dispatch：POST /repos/{owner}/{repo}/actions/workflows/{wf}/dispatches
        val dispatched = dispatch(parts[0], parts[1], token, taskId)
        if (!dispatched) return@withContext false

        // 2) 轮询该 workflow 最近一次 run，等到 completed。
        //    dispatch 返回 204 不携带 run id，故按「触发后 created_at >= 触发时刻」锁定本次 run。
        val since = System.currentTimeMillis() - 10_000L   // 留 10s 时钟余量
        val maxWait = if (taskId == "etf") ETF_TIMEOUT_MS else TIMEOUT_MS
        val deadline = System.currentTimeMillis() + maxWait
        while (System.currentTimeMillis() < deadline) {
            delay(POLL_INTERVAL_MS)
            val run = latestRun(parts[0], parts[1], token) ?: continue
            val created = parseEpoch(run.optString("created_at")) ?: continue
            if (created < since) continue                    // 上一次的旧 run，忽略
            val status = run.optString("status")
            if (status == "completed") {
                return@withContext run.optString("conclusion") == "success"
            }
            // in_progress / queued / waiting：继续等
        }
        false   // 超时：调用方仍会重拉一次，不至于卡死
    }

    private fun dispatch(owner: String, repo: String, token: String, taskId: String): Boolean {
        val url = URL("https://api.github.com/repos/$owner/$repo/actions/workflows/$WORKFLOW/dispatches")
        val conn = url.openConnection() as HttpURLConnection
        return try {
            conn.requestMethod = "POST"
            conn.connectTimeout = 15_000
            conn.readTimeout = 15_000
            conn.setRequestProperty("Authorization", "Bearer $token")
            conn.setRequestProperty("Accept", ACCEPT)
            conn.setRequestProperty("Content-Type", "application/json")
            conn.doOutput = true
            val body = "{\"ref\":\"master\",\"inputs\":{\"task_id\":\"$taskId\"}}"
            val os: OutputStream = conn.outputStream
            os.write(body.toByteArray(Charsets.UTF_8)); os.flush(); os.close()
            val code = conn.responseCode
            android.util.Log.d("ReportRefresh", "dispatch $taskId -> HTTP $code")
            code in 200..299
        } catch (e: Exception) {
            android.util.Log.w("ReportRefresh", "dispatch failed: ${e.message}")
            false
        } finally {
            conn.disconnect()
        }
    }

    /** 取该 workflow 最近一次 run（不按 event 过滤，靠 created_at 锁定本次）。 */
    private fun latestRun(owner: String, repo: String, token: String): JSONObject? {
        val url = URL("https://api.github.com/repos/$owner/$repo/actions/workflows/$WORKFLOW/runs?per_page=3")
        val conn = url.openConnection() as HttpURLConnection
        return try {
            conn.requestMethod = "GET"
            conn.connectTimeout = 15_000
            conn.readTimeout = 15_000
            conn.setRequestProperty("Authorization", "Bearer $token")
            conn.setRequestProperty("Accept", ACCEPT)
            if (conn.responseCode !in 200..299) return null
            val txt = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            val runs = JSONObject(txt).optJSONArray("workflow_runs") ?: return null
            if (runs.length() == 0) null else runs.getJSONObject(0)
        } catch (e: Exception) {
            android.util.Log.w("ReportRefresh", "poll failed: ${e.message}")
            null
        } finally {
            conn.disconnect()
        }
    }

    /** ISO-8601 (2026-11-28T04:35:12Z) -> epoch millis。
     *  minSdk 24 无 java.time（项目既有约束），用 SimpleDateFormat 解析，避免
     *  NoClassDefFoundError 在低版本真机崩溃。 */
    private fun parseEpoch(iso: String): Long? = try {
        val fmt = java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", java.util.Locale.US)
        fmt.timeZone = java.util.TimeZone.getTimeZone("UTC")
        fmt.parse(iso)?.time
    } catch (_: Exception) {
        null
    }
}
