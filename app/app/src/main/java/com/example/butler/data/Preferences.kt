package com.example.butler.data

import android.content.Context

/** APP 本地状态：GitHub 凭据与已读水位。使用 SharedPreferences 持久化。 */
object Preferences {
    private const val NAME = "butler_prefs"
    private const val KEY_TOKEN = "github_token"
    private const val KEY_REPO = "github_repo"
    private const val KEY_LAST_NOTICE = "last_notice_id"
    // 2026-11-27 漏弹事故：单水位在 fetchNew 里提前推进，轮询被 REPLACE 取消时
    // 通知就永久丢失。改为「每条通知的投递台账」：只有真正 notify 成功才记入。
    private const val KEY_SHOWN_NOTICES = "shown_notice_ids"
    private const val KEY_HIDDEN_NOTICES = "hidden_notice_ids"
    private const val KEY_NOTICE_BASELINE = "notice_baseline"
    private const val KEY_EXACT_ALARM_ASKED = "exact_alarm_asked"
    private const val KEY_PUSH_GUIDE_SHOWN = "push_guide_shown"
    // 2026-11-27 删除失败诊断：写入最近一次云端保存的真实错误，避免"请检查网络"误导
    private const val KEY_LAST_CLOUD_SAVE_ERROR = "last_cloud_save_error"
    // A90（2026-12-01 P0）：云端任务读取失败的真实原因（成功时清空），避免网络正常却提示检查网络
    private const val KEY_LAST_CLOUD_READ_ERROR = "last_cloud_read_error"
    // 2026-11-27 报告旧版霸屏事故：记录已用于报告缓存的 versionCode，升级时抹掉旧缓存，
    // 让 APK 内置的修复版报告立即生效，不被陈旧云端缓存覆盖。
    // 2026-11-28 修正：必须按报告名隔离——三份报告是独立文件，若共用一个 key，
    // 第一份写入版本后其余两份会被误判"已刷新"而跳过，旧缓存继续闪现（P0 事故）。
    private const val KEY_REPORT_CACHE_VERSION = "report_cache_version_v2_"
    // A183：APP 内日/夜主题偏好（"dark"/"light"，空=未设置）。不跟随系统。
    private const val KEY_APP_THEME_DARK = "app_theme_dark"
    private const val KEY_GOLD_MA_LINES = "gold_ma_lines"
    private const val KEY_GOLD_BARS_PREFIX = "gold_bars_"
    // A226：云端任务的自定义时间槽（HH:mm，逗号分隔）。任意时间任务的 APP 端精确闹钟兜底。
    private const val KEY_CLOUD_CUSTOM_SLOTS = "cloud_custom_slots"
    // 2026-12-21 执行记录：按日期存 6 位快照（3 适宜+3 打钩），本地单机、90 天滚动。
    private const val KEY_HABIT_LOG = "habit_log"
    private const val DEFAULT_REPO = "IUA970710/my-butler"
    private const val MAX_HIDDEN = 200

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)

    fun getToken(ctx: Context): String = prefs(ctx).getString(KEY_TOKEN, "").orEmpty()
    fun setToken(ctx: Context, token: String) = prefs(ctx).edit().putString(KEY_TOKEN, token.trim()).apply()

    fun getRepo(ctx: Context): String = prefs(ctx).getString(KEY_REPO, DEFAULT_REPO) ?: DEFAULT_REPO
    fun setRepo(ctx: Context, repo: String) = prefs(ctx).edit().putString(KEY_REPO, repo.trim()).apply()

    fun getLastNoticeId(ctx: Context): String = prefs(ctx).getString(KEY_LAST_NOTICE, "").orEmpty()
    fun setLastNoticeId(ctx: Context, id: String) = prefs(ctx).edit().putString(KEY_LAST_NOTICE, id).apply()

    /** 已成功投递到系统通知栏的 ID 台账（上限 500，避免无限膨胀）。 */
    fun getShownNoticeIds(ctx: Context): Set<String> =
        prefs(ctx).getStringSet(KEY_SHOWN_NOTICES, emptySet()) ?: emptySet()

    fun markNoticeShown(ctx: Context, ids: Collection<String>) {
        if (ids.isEmpty()) return
        val next = (getShownNoticeIds(ctx) + ids).toList().takeLast(500).toSet()
        prefs(ctx).edit().putStringSet(KEY_SHOWN_NOTICES, next).apply()
    }

    /** 本地隐藏的通知 ID 集合：用户滑走/清空的卡片，云端数据不动。 */
    fun getHiddenNoticeIds(ctx: Context): Set<String> =
        prefs(ctx).getStringSet(KEY_HIDDEN_NOTICES, emptySet()) ?: emptySet()

    /** 追加隐藏 ID，超过上限时丢弃最早的一批，避免集合无限膨胀。 */
    fun addHiddenNoticeIds(ctx: Context, ids: Collection<String>) {
        if (ids.isEmpty()) return
        val next = (getHiddenNoticeIds(ctx) + ids).toList().takeLast(MAX_HIDDEN).toSet()
        prefs(ctx).edit().putStringSet(KEY_HIDDEN_NOTICES, next).apply()
    }

    /**
     * 通知基线时间：首次安装时把云端已有通知的时间记为水位，历史不再刷屏；
     * 只有 created_at 严格晚于基线的"新动态"才进执行动态列表。
     */
    fun getNoticeBaseline(ctx: Context): String = prefs(ctx).getString(KEY_NOTICE_BASELINE, "").orEmpty()
    fun setNoticeBaseline(ctx: Context, createdAt: String) =
        prefs(ctx).edit().putString(KEY_NOTICE_BASELINE, createdAt).apply()

    fun isExactAlarmAsked(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_EXACT_ALARM_ASKED, false)
    fun markExactAlarmAsked(ctx: Context) = prefs(ctx).edit().putBoolean(KEY_EXACT_ALARM_ASKED, true).apply()

    /** 保活/通知引导只弹一次；用户点"去设置"或"跳过"后都不再打扰。 */
    fun isPushGuideShown(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_PUSH_GUIDE_SHOWN, false)
    fun markPushGuideShown(ctx: Context) = prefs(ctx).edit().putBoolean(KEY_PUSH_GUIDE_SHOWN, true).apply()

    /** 最近一次云端任务保存/删除失败的真实原因（成功时为空串）。 */
    fun getLastCloudSaveError(ctx: Context): String =
        prefs(ctx).getString(KEY_LAST_CLOUD_SAVE_ERROR, "").orEmpty()
    fun setLastCloudSaveError(ctx: Context, error: String) =
        prefs(ctx).edit().putString(KEY_LAST_CLOUD_SAVE_ERROR, error).apply()

    /** A90：最近一次云端任务读取失败的真实原因（成功时为空串）。 */
    fun getLastCloudReadError(ctx: Context): String =
        prefs(ctx).getString(KEY_LAST_CLOUD_READ_ERROR, "").orEmpty()
    fun setLastCloudReadError(ctx: Context, error: String) =
        prefs(ctx).edit().putString(KEY_LAST_CLOUD_READ_ERROR, error).apply()

    /** 报告缓存对应的 APP versionCode（按报告名隔离）；升级变化后 CloudData 会用内置版原子覆盖重建。
     *  老版本共用单 key 会把"第一份已刷新"误当成"三份都已刷新"，导致 etf/flight 旧缓存继续闪现。 */
    fun getReportCacheVersion(ctx: Context, name: String): Int =
        prefs(ctx).getInt(KEY_REPORT_CACHE_VERSION + name, -1)
    fun setReportCacheVersion(ctx: Context, name: String, code: Int) =
        prefs(ctx).edit().putInt(KEY_REPORT_CACHE_VERSION + name, code).apply()

    /** A183：主题模式。空串=未手动设置（调用方用系统深浅色作默认一次）。 */
    fun getAppTheme(ctx: Context): String = prefs(ctx).getString(KEY_APP_THEME_DARK, "").orEmpty()
    fun setAppTheme(ctx: Context, mode: String) =
        prefs(ctx).edit().putString(KEY_APP_THEME_DARK, mode).apply()

    /** A188：黄金行情 MA 均线参数（周期/开关/颜色），空串=用默认 5/10/20/160/50。 */
    fun getGoldMaLines(ctx: Context): String = prefs(ctx).getString(KEY_GOLD_MA_LINES, "").orEmpty()
    fun setGoldMaLines(ctx: Context, spec: String) =
        prefs(ctx).edit().putString(KEY_GOLD_MA_LINES, spec).apply()

    /** A190：K 线本地快照。格式 "savedAtMillis\nencodedBars"，空串=无缓存。 */
    fun getGoldBars(ctx: Context, period: String): String =
        prefs(ctx).getString(KEY_GOLD_BARS_PREFIX + period, "").orEmpty()
    fun setGoldBars(ctx: Context, period: String, spec: String) =
        prefs(ctx).edit().putString(KEY_GOLD_BARS_PREFIX + period, spec).apply()

    /** A226：云端任务自定义时间槽（逗号分隔 HH:mm）。空串=无自定义时间。 */
    fun getCloudCustomSlots(ctx: Context): String =
        prefs(ctx).getString(KEY_CLOUD_CUSTOM_SLOTS, "").orEmpty()
    fun setCloudCustomSlots(ctx: Context, spec: String) =
        prefs(ctx).edit().putString(KEY_CLOUD_CUSTOM_SLOTS, spec).apply()

    /** A(2026-12-21) 执行记录原始行（date|ok3|done3），每行一天。 */
    fun getHabitLog(ctx: Context): List<String> =
        prefs(ctx).getString(KEY_HABIT_LOG, "")!!.lines().filter { it.isNotBlank() }

    /** 原子替换整个执行记录（调用方负责 prune 到 90 天）。 */
    fun setHabitLog(ctx: Context, lines: List<String>) =
        prefs(ctx).edit().putString(KEY_HABIT_LOG, lines.joinToString("\n")).apply()

    fun isConfigured(ctx: Context): Boolean = getToken(ctx).isNotBlank()

    /** 首次启动时把构建期注入的 token 落到本地，之后以本地配置为准。 */
    fun seedFromBuildConfig(ctx: Context, buildToken: String, buildRepo: String) {
        if (getToken(ctx).isBlank() && buildToken.isNotBlank()) setToken(ctx, buildToken)
        if (buildRepo.isNotBlank()) setRepo(ctx, buildRepo)
    }
}
