package com.example.butler.health

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import com.example.butler.MainActivity
import com.example.butler.R

/** P5 系统通知的固定文案：不把热量/疲劳原始数值放到通知里，不做医疗诊断。 */
data class HealthRuleMessage(val title: String, val text: String)

/**
 * P5 一次到期检查与真实投递（由 HealthReminderWorker 调用，也可直接由测试驱动）。
 * 仅用户已保存且开启的规则、通知权限可用、上下文完整、冷却/静默/日上限允许才行动。
 * 先持久化本次投递意图再调用系统通知；系统排队/被拦截/进程中断不保证用户实际看见，不重试以免重复打扰。
 */
object HealthReminderDelivery {
    private const val CHANNEL = "butler_health_rule_checks"
    fun messageFor(type: ReminderType): HealthRuleMessage? = when (type) {
        ReminderType.OVEREAT -> HealthRuleMessage("衡序 · 饮食规则提醒", "按你设置的上限，今天已记录的摄入偏多。可回到记录页核对；仅按账面规则提示，不是医疗诊断。")
        ReminderType.UNDEREAT -> HealthRuleMessage("衡序 · 饮食规则提醒", "已到你设置的核对时刻，今天已记录的摄入低于你的下限。未记录不代表没吃；请按实际需要决定，不替代医疗建议。")
        ReminderType.EXERCISE_DUE -> HealthRuleMessage("衡序 · 活动规则提醒", "按你设置的间隔，距离上次记录的训练已有一段时间。可考虑按自己的状态安排活动，不必勉强。")
        ReminderType.REST_DUE -> HealthRuleMessage("衡序 · 恢复规则提醒", "连续训练天数和你的主观疲劳都达到了自设门槛。可考虑休息或降低强度；这是规则提醒，不是疾病诊断。")
        else -> null
    }
    fun progressText(ctx: Context): String {
        val allowed = SupplementReminderScheduler.notificationsAllowed(ctx)
        return if (allowed) "后台检查已安排（由系统调度，可能延迟；只在你开启的规则命中时尝试发系统通知，不保证准点，不表示已经提醒过）。已触发记录会参与冷却与每日上限；失败/权限收回/缺数据不补发或造数。"
        else "后台检查已入队，但系统通知权限未授权或通知已关闭，目前不会发通知；去系统设置允许后无需重新勾选，下一次系统调度才可能提醒。"
    }
    private fun systemPoster(ctx: Context, type: ReminderType, key: String, msg: HealthRuleMessage, nowMs: Long): Boolean {
        if (!SupplementReminderScheduler.notificationsAllowed(ctx)) return false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            if (nm.getNotificationChannel(CHANNEL) == null) nm.createNotificationChannel(NotificationChannel(CHANNEL, "健康规则提醒", NotificationManager.IMPORTANCE_DEFAULT).apply { description = "你主动开启的饮食、训练与恢复规则；默认关闭，可在系统设置关闭" })
        }
        val open = Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        val tap = PendingIntent.getActivity(ctx, 0x4837, open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val n = NotificationCompat.Builder(ctx, CHANNEL).setSmallIcon(R.drawable.ic_stat_hengxu).setContentTitle(msg.title).setContentText(msg.text).setStyle(NotificationCompat.BigTextStyle().bigText(msg.text)).setPriority(NotificationCompat.PRIORITY_DEFAULT).setVisibility(NotificationCompat.VISIBILITY_PRIVATE).setAutoCancel(true).setContentIntent(tap).build()
        return try { NotificationManagerCompat.from(ctx).notify(key.hashCode(), n); true } catch (_: SecurityException) { false } catch (_: Exception) { false }
    }
    /**
     * @return 本次提交投递意图的条数（不等于系统展示/用户已读）。读取异常向外抛给Worker决定重试；没有副作用前可重试。
     */
    fun deliverDue(ctx: Context, nowMs: Long, poster: (Context, ReminderType, String, HealthRuleMessage, Long) -> Boolean = { c, t, k, m, n -> systemPoster(c, t, k, m, n) }): Int {
        if (nowMs <= 0L) return 0
        val config = HealthStore.healthReminderConfig(ctx)
        if (!(config.overeatEnabled || config.undereatEnabled || config.inactivityEnabled || config.recoveryEnabled)) return 0
        if (!SupplementReminderScheduler.notificationsAllowed(ctx)) return 0
        val input = HealthReminderContextBuilder.build(ctx, nowMs, config)
        var committed = 0
        for (decision in HealthReminderRules.evaluate(config, input)) {
            if (decision.status != ReminderDecisionStatus.SEND) continue
            val msg = messageFor(decision.type) ?: continue
            // 再确认权限：系统设置可能在上下文组装期间变化，不允许在权限已收回时写“已尝试”。
            if (!SupplementReminderScheduler.notificationsAllowed(ctx)) return committed
            if (HealthStore.recordHealthRuleFired(ctx, decision.type, nowMs) != HealthWriteResult.OK) continue
            committed++
            val key = "health-rule:" + decision.type.name + ":" + input.dayKey + ":" + nowMs
            // 提交后投递失败也保留意图，至多尝试一次，下一轮由冷却/次数约束，不循环重试轰炸。
            try { poster(ctx, decision.type, key, msg, nowMs) } catch (_: Exception) { }
        }
        return committed
    }
}
