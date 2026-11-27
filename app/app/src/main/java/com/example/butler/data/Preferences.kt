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

    fun isConfigured(ctx: Context): Boolean = getToken(ctx).isNotBlank()

    /** 首次启动时把构建期注入的 token 落到本地，之后以本地配置为准。 */
    fun seedFromBuildConfig(ctx: Context, buildToken: String, buildRepo: String) {
        if (getToken(ctx).isBlank() && buildToken.isNotBlank()) setToken(ctx, buildToken)
        if (buildRepo.isNotBlank()) setRepo(ctx, buildRepo)
    }
}
