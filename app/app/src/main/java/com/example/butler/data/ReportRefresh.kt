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
    // A297（2026-12-20 实测）：flight_both 一次并行重抓去程+返程（两程各查五家航司+共用 chromium），
    // 云端端到端实测 230s（install 40s + 抓数 168s + 盖章提交），远超通用 150s。
    // 超时不足会让 APP 在云端成功前提早放弃、误报"重抓失败"，而戳其实随后前进——体验割裂。
    // 只给 flight_both 单独放宽到 300s（留余量）；weather/etf 单程 150s 够用，不动。
    private const val FLIGHT_BOTH_TIMEOUT_MS = 300_000L
    // A356（2026-12-27 实据）：单程 flight 的真实长尾 = runner 排队/装依赖 + 外部官网失败重试 + 提交。
    // GitHub run 52110730777 dispatch→完成 160s，APP 却在 150s 放弃；此时云端仍成功，报告随后前进。
    // 单程必须用独立的 300s 运行预算（不改 weather/etf 的 150s），且超时前必须按 run id 关联。
    private const val FLIGHT_TIMEOUT_MS = 300_000L
    // A356：run success 后读回必须走新鲜源并确认本地缓存指纹已变，避免 raw max-age=300 把旧报告当新。
    private const val REPORT_FRESH_WAIT_MS = 12_000L
    private const val REPORT_FRESH_POLL_MS = 500L
    // A272：等待时间尽可能短——轮询 1s（原 3s）。GitHub 轮询是轻量 API，
    // 1s 不增加云端负担，但把「run 已完成→用户看到新报告」的滞后从最多 3s 压到 1s。
    private const val POLL_INTERVAL_MS = 1_000L

    // A333（2026-12-24）：避让槽唯一权威 = 云端已启用机票任务（APP 增删改即时生效）。
    // 本常量仅作离线 / 云端读取失败时的兜底，与 force_refresh_contract.json::flight_slots_cst 一致；
    // 不再作为硬编码真相，杜绝「APP 删了任务但避让槽还在」的幽灵槽。
    private val FLIGHT_SLOTS_CST = intArrayOf(390, 960, 1410)
    private const val AVOID_WINDOW_MIN = 20
    private const val SCHEDULED_WORKFLOW = "scheduled.yml"

    /** A271 强制重抓结果：ok=已避开双写并完成/发起；reason=给用户看的 toast 文案。 */
    data class ForceResult(val ok: Boolean, val reason: String)

    /** A333：从云端已启用机票任务动态派生避让槽（CST 分钟）。
     *  与 tasks.json 同源；读取失败或无机票任务时回退合同兜底槽（保守，不放松 A119）。 */
    fun flightAvoidSlots(ctx: Context): IntArray = try {
        val derived = CloudTaskStore.load(ctx)
            .filter { t -> t.enabled && (t.tags.contains("flight") || t.id.startsWith("flight_") || t.name.contains("机票")) }
            .mapNotNull { t -> CloudTaskStore.slotForCron(t.cron).takeIf { it != "自定义" } }
            .map { s -> s.split(":").let { it[0].toInt() * 60 + it[1].toInt() } }
            .distinct().sorted().toIntArray()
        if (derived.isEmpty()) FLIGHT_SLOTS_CST else derived
    } catch (e: Exception) {
        android.util.Log.w("ReportRefresh", "flightAvoidSlots fallback: ${e.message}")
        FLIGHT_SLOTS_CST
    }

    /** A271/A333 纯函数：CST 分钟是否落在任一槽 ±20min 内（环形距离，跨午夜正确）。
     *  槽位默认取合同兜底，实际调用由 flightAvoidSlots 传入云端动态槽。非法输入保守拒绝。 */
    fun inAvoidWindow(cstMinutes: Int, slots: IntArray = FLIGHT_SLOTS_CST): Boolean {
        if (cstMinutes < 0 || cstMinutes > 1439) return true
        for (slot in slots) {
            val d = kotlin.math.abs(cstMinutes - slot)
            if (kotlin.math.min(d, 1440 - d) <= AVOID_WINDOW_MIN) return true
        }
        return false
    }

    /** 下次可抓时刻（CST HH:mm）：取最近一个「槽 + 窗口」结束点。 */
    private fun nextSlotText(cstMinutes: Int, slots: IntArray = FLIGHT_SLOTS_CST): String {
        val ends = slots.map { (it + AVOID_WINDOW_MIN) % 1440 }
        val next = ends.filter { it > cstMinutes }.minOrNull() ?: (ends.minOrNull() ?: 0)
        return "%02d:%02d".format(next / 60, next % 60)
    }

    /** A296：实跑避让（scheduled 正在跑）的下次可重试时刻（CST HH:mm）。
     *  scheduled 单次 run 实测 60–90s，保守取当前 +3 分钟；非法输入回退"稍后"。
     */
    fun retryAfterText(cstMinutes: Int): String {
        if (cstMinutes < 0 || cstMinutes > 1439) return "稍后"
        val t = (cstMinutes + 3) % 1440
        return "%02d:%02d".format(t / 60, t % 60)
    }

    /** A271 实跑检测：scheduled.yml 是否有 in_progress run。null=查询失败（不永久挡用户重抓）。 */
    private fun scheduledRunning(owner: String, repo: String, token: String): Boolean? {
        val url = URL("https://api.github.com/repos/$owner/$repo/actions/workflows/$SCHEDULED_WORKFLOW/runs?status=in_progress&per_page=1")
        val conn = url.openConnection() as HttpURLConnection
        return try {
            conn.requestMethod = "GET"
            conn.connectTimeout = 15_000
            conn.readTimeout = 15_000
            conn.setRequestProperty("Authorization", "Bearer $token")
            conn.setRequestProperty("Accept", ACCEPT)
            if (conn.responseCode !in 200..299) null
            else {
                val txt = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                val runs = JSONObject(txt).optJSONArray("workflow_runs") ?: return null
                runs.length() > 0
            }
        } catch (e: Exception) {
            android.util.Log.w("ReportRefresh", "scheduledRunning failed: ${e.message}")
            null
        } finally {
            conn.disconnect()
        }
    }

    /**
     * A271/A272 机票强制重抓：双保险避让（时间窗 + 实跑检测）→ dispatch flight_both → 轮询完成。
     * 任一避让命中即拒绝、绝不 dispatch（A119 双写治理红线）。在 IO 线程调用。
     * A272：去程/返程统一走 flight_both——云端一次 dispatch 并行重抓两程、
     * 共用已初始化的 Python/chromium 环境，用户一次等待两页都更新，且不发信（B13）。
     * @param reportKey "flight" 或 "flight_return"（仅用于提示文案，重抓任务统一）。
     */
    suspend fun forceRefreshFlight(ctx: Context, reportKey: String = "flight",
                                   slots: IntArray? = null): ForceResult = withContext(Dispatchers.IO) {
        val token = Preferences.getToken(ctx)
        val repo = Preferences.getRepo(ctx)
        val parts = repo.split("/")
        if (token.isBlank() || parts.size != 2) {
            return@withContext ForceResult(false, "未配置云端仓库凭证，无法强制重抓")
        }
        // 避让①：本地 CST 是否在云端已启用机票定时槽 ±20min 内（A333 动态派生）
        val activeSlots = slots ?: flightAvoidSlots(ctx)
        val cal = java.util.Calendar.getInstance(java.util.TimeZone.getTimeZone("Asia/Shanghai"))
        val nowMin = cal.get(java.util.Calendar.HOUR_OF_DAY) * 60 + cal.get(java.util.Calendar.MINUTE)
        if (inAvoidWindow(nowMin, activeSlots)) {
            return@withContext ForceResult(false,
                "正处机票定时抓取窗口（±20分钟），为避免覆盖准点数据已取消；约 ${nextSlotText(nowMin, activeSlots)} 后可重试")
        }
        // 避让②：scheduled.yml 是否正在跑（双写实跑检测）
        if (scheduledRunning(parts[0], parts[1], token) == true) {
            return@withContext ForceResult(false, "云端定时任务正在运行，为避免双写覆盖已取消；约 ${retryAfterText(nowMin)} 可重试")
        }
        // A298（2026-12-20 用户拍板推翻 A272 两程同抓）：去程页只抓去程、返程页只抓返程。
        // A79 去程返程互斥——用户只会启用一程，抓另一程纯属浪费（实测返程 csair 91.5s +
        // loongair 130s）。按 reportKey 单程 dispatch，云端只跑对应一程，耗时减半。
        val taskId = taskIdFor(reportKey)
        val ok = refresh(ctx, taskId)
        val label = if (reportKey == "flight_return") "返程" else "去程"
        ForceResult(ok, if (ok) "${label}报价已重抓，报告已更新" else "重抓失败或超时，已保留原报告")
    }

    /**
     * A292（2026-12-20 用户实机：机票页下拉刷新「已是最新」、更新时间不动）：
     * 下拉机票页改为真正重抓。避让窗口内不 dispatch（定时任务照常跑），
     * 返回 ok=false + reason=窗口提示，由调用方降级为只拉已有报告（秒级、随时可用）。
     * 窗口外走 forceRefreshFlight → 云端重算 → 更新时间前进。
     */
    data class PullResult(val result: ForceResult, val reports: Map<String, String>)

    /** A299：A298 已单程 dispatch，只拉回本程报告（少一次云端往返；空串保护 A88 不回归）。 */
    private suspend fun pullReport(ctx: Context, reportKey: String, requireAdvance: Boolean = true): Map<String, String> {
        val before = CloudData.cachedReportDigest(ctx, reportKey)
        val started = System.currentTimeMillis()
        var html = ""
        while (true) {
            html = withContext(Dispatchers.IO) {
                CloudData.loadReportHtml(ctx, reportKey, preferFresh = true)
            }
            val after = CloudData.cachedReportDigest(ctx, reportKey)
            if (html.isNotBlank() && (before.isBlank() || after != before)) {
                android.util.Log.i("ReportRefresh", "report visible key=$reportKey changed=${before.isNotBlank()} waitMs=${System.currentTimeMillis() - started}")
                return mapOf(reportKey to html)
            }
            if (!requireAdvance || System.currentTimeMillis() - started >= REPORT_FRESH_WAIT_MS) break
            delay(REPORT_FRESH_POLL_MS)
        }
        android.util.Log.w("ReportRefresh", "report not advanced key=$reportKey waitMs=${System.currentTimeMillis() - started}")
        return if (html.isNotBlank()) mapOf(reportKey to html) else emptyMap()
    }

    /** A356：首 key=本次重抓的那程，须确认可见后才算更新；旧合同要求的另一页只新鲜读一次，不白等。 */
    suspend fun pullUpdatedReports(ctx: Context, keys: List<String>): Map<String, String> {
        val out = LinkedHashMap<String, String>()
        keys.forEachIndexed { i, k -> out.putAll(pullReport(ctx, k, requireAdvance = i == 0)) }
        return out
    }

    suspend fun pullFlight(ctx: Context, reportKey: String): PullResult {
        val activeSlots = flightAvoidSlots(ctx)
        val cal = java.util.Calendar.getInstance(java.util.TimeZone.getTimeZone("Asia/Shanghai"))
        val nowMin = cal.get(java.util.Calendar.HOUR_OF_DAY) * 60 + cal.get(java.util.Calendar.MINUTE)
        if (inAvoidWindow(nowMin, activeSlots)) {
            return PullResult(ForceResult(false,
                "定时抓取窗口内，已拉取最新报告；${nextSlotText(nowMin, activeSlots)} 后可强制重抓"), emptyMap())
        }
        val r = forceRefreshFlight(ctx, reportKey, activeSlots)
        return PullResult(r, if (r.ok) pullReport(ctx, reportKey) else emptyMap())
    }

    /** 报告页面 key -> workflow task_id（当前一致，显式映射便于以后调整）。 */
    fun taskIdFor(reportKey: String): String = when (reportKey) {
        "weather" -> "weather"
        "etf" -> "etf"
        "flight" -> "flight"
        "flight_return" -> "flight_return"   // A298：返程单程 dispatch（A79 互斥）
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

        // A356：dispatch 返回 204 不带 run id，改为先取 id 基线、只认新 id。
        // 旧实现按 created_at >= 触发前10s 找最新 run，会把上次仍在跑/刚结束的 run 当成本次。
        val baseline = recentRuns(parts[0], parts[1], token)?.mapNotNull { r ->
            r.optLong("id", 0L).takeIf { it > 0L }
        }?.toSet()
        // 1) dispatch：POST /repos/{owner}/{repo}/actions/workflows/{wf}/dispatches
        val dispatched = dispatch(parts[0], parts[1], token, taskId)
        if (!dispatched) return@withContext false

        // 2) 关联：有基线只认未见过的 id；基线读取失败时保守退回时间窗（仍不会选中历史已完成 run）。
        val since = System.currentTimeMillis() - 10_000L
        val started = System.currentTimeMillis()
        val maxWait = when (taskId) {
            "etf" -> ETF_TIMEOUT_MS
            "flight", "flight_return" -> FLIGHT_TIMEOUT_MS
            "flight_both" -> FLIGHT_BOTH_TIMEOUT_MS
            else -> TIMEOUT_MS
        }
        val deadline = started + maxWait
        var lastState = ""
        while (System.currentTimeMillis() < deadline) {
            delay(POLL_INTERVAL_MS)
            val runs = recentRuns(parts[0], parts[1], token) ?: continue
            val run = runs.firstOrNull { r ->
                val id = r.optLong("id", 0L)
                val created = parseEpoch(r.optString("created_at")) ?: 0L
                if (baseline != null) id > 0L && id !in baseline
                else created >= since
            } ?: continue
            val runId = run.optLong("id", 0L)
            val status = run.optString("status")
            val conclusion = run.optString("conclusion")
            val state = "$runId/$status/$conclusion"
            if (state != lastState) {
                lastState = state
                android.util.Log.i("ReportRefresh", "run=$runId task=$taskId status=$status conclusion=$conclusion elapsedMs=${System.currentTimeMillis() - started}")
            }
            if (status == "completed") {
                val success = conclusion == "success"
                android.util.Log.i("ReportRefresh", "finished run=$runId task=$taskId success=$success elapsedMs=${System.currentTimeMillis() - started}")
                return@withContext success
            }
            // queued / in_progress / waiting / requested：继续等，绝不把仍在运行说成失败。
        }
        android.util.Log.w("ReportRefresh", "run wait budget exhausted task=$taskId elapsedMs=${System.currentTimeMillis() - started} last=$lastState budgetMs=$maxWait")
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

    /** A356：取最近 runs；dispatch 前作 id 基线，dispatch 后只接受不在基线的新 run。 */
    private fun recentRuns(owner: String, repo: String, token: String): List<JSONObject>? {
        val url = URL("https://api.github.com/repos/$owner/$repo/actions/workflows/$WORKFLOW/runs?per_page=20")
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
            (0 until runs.length()).map { runs.getJSONObject(it) }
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
