package com.example.butler.data

import android.content.Context

/** APP 本地状态：GitHub 凭据与已读水位。使用 SharedPreferences 持久化。 */
object Preferences {
    private const val NAME = "butler_prefs"
    private const val KEY_TOKEN = "github_token"
    private const val KEY_REPO = "github_repo"
    private const val KEY_LAST_NOTICE = "last_notice_id"
    private const val DEFAULT_REPO = "IUA970710/my-butler"

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)

    fun getToken(ctx: Context): String = prefs(ctx).getString(KEY_TOKEN, "").orEmpty()
    fun setToken(ctx: Context, token: String) = prefs(ctx).edit().putString(KEY_TOKEN, token.trim()).apply()

    fun getRepo(ctx: Context): String = prefs(ctx).getString(KEY_REPO, DEFAULT_REPO) ?: DEFAULT_REPO
    fun setRepo(ctx: Context, repo: String) = prefs(ctx).edit().putString(KEY_REPO, repo.trim()).apply()

    fun getLastNoticeId(ctx: Context): String = prefs(ctx).getString(KEY_LAST_NOTICE, "").orEmpty()
    fun setLastNoticeId(ctx: Context, id: String) = prefs(ctx).edit().putString(KEY_LAST_NOTICE, id).apply()

    fun isConfigured(ctx: Context): Boolean = getToken(ctx).isNotBlank()

    /** 首次启动时把构建期注入的 token 落到本地，之后以本地配置为准。 */
    fun seedFromBuildConfig(ctx: Context, buildToken: String, buildRepo: String) {
        if (getToken(ctx).isBlank() && buildToken.isNotBlank()) setToken(ctx, buildToken)
        if (buildRepo.isNotBlank()) setRepo(ctx, buildRepo)
    }
}
