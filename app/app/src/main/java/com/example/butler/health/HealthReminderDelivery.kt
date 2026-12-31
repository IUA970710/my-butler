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
 * 仅用户已保存且开启的规则、应用与健康规则渠道通知均可用、上下文完整、冷却/静默/日上限允许才行动。
 * 先持久化本次投递意图再调用系统通知；系统排队/被拦截/进程中断不保证用户实际看见，不重试以免重复打扰。
 */
object HealthReminderDelivery {
    private const val CHANNEL = "butler_health_rule_checks"
    fun messageFor(type: ReminderType): HealthRuleMessage? = when (type) {
        ReminderType.OVEREAT -> HealthRuleMessage("衡序 · 饮食规则提醒", "按你设置的上限，今天已记录的热量或碳水/蛋白/脂肪中至少一项超过上限。可回到记录页核对具体项；仅按账面规则提示，不是医疗诊断。")
        ReminderType.UNDEREAT -> HealthRuleMessage("衡序 · 饮食规则提醒", "已到你设置的核对时刻，今天已记录的热量或碳水/蛋白/脂肪中至少一项低于下限。未记录不代表没吃；请按实际需要决定，不替代医疗建议。")
        ReminderType.EXERCISE_DUE -> HealthRuleMessage("衡序 · 活动规则提醒", "按你设置的间隔，距离上次记录的训练已有一段时间。可考虑按自己的状态安排活动，不必勉强。")
        ReminderType.REST_DUE -> HealthRuleMessage("衡序 · 恢复规则提醒", "连续训练天数和你的主观疲劳都达到了自设门槛。可考虑休息或降低强度；这是规则提醒，不是疾病诊断。")
        else -> null
    }
    /** 创建本应用健康规则专属渠道并确认应用级权限与渠道均未关闭；不读/改系统方向设置等其它状态。 */
    fun notificationsUsable(ctx: Context): Boolean {
        if (!SupplementReminderScheduler.notificationsAllowed(ctx)) return false
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return true
        return try {
            val nm = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            if (nm.getNotificationChannel(CHANNEL) == null) nm.createNotificationChannel(NotificationChannel(CHANNEL, "健康规则提醒", NotificationManager.IMPORTANCE_DEFAULT).apply { description = "你主动开启的饮食、训练与恢复规则；默认关闭，可在系统设置关闭" })
            nm.getNotificationChannel(CHANNEL)?.importance != NotificationManager.IMPORTANCE_NONE
        } catch (_: Exception) { false }
    }
    fun progressText(ctx: Context): String {
        val usable = notificationsUsable(ctx)
        return if (usable) "后台检查已安排（由系统调度，可能延迟；只在你开启的规则命中时尝试发系统通知，不保证准点，不表示已经提醒过）。已触发记录会参与冷却与每日上限；失败/权限收回/缺数据不补发或造数。"
        else "后台检查已入队，但系统通知权限未授权、应用通知已关闭，或健康规则通知渠道被关闭，目前不会发通知；在系统设置允许后无需重新勾选，下一次系统调度才可能提醒。"
    }
    private fun enabledFor(c: HealthReminderConfig, t: ReminderType): Boolean = when (t) {
        ReminderType.OVEREAT -> c.overeatEnabled; ReminderType.UNDEREAT -> c.undereatEnabled; ReminderType.EXERCISE_DUE -> c.inactivityEnabled; ReminderType.REST_DUE -> c.recoveryEnabled; else -> false
    }
    private fun systemPoster(ctx: Context, type: ReminderType, key: String, msg: HealthRuleMessage, nowMs: Long): Boolean {
        if (!notificationsUsable(ctx)) return false
        val open = Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        val tap = PendingIntent.getActivity(ctx, 0x4837, open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val n = NotificationCompat.Builder(ctx, CHANNEL).setSmallIcon(R.drawable.ic_stat_hengxu).setContentTitle(msg.title).setContentText(msg.text).setStyle(NotificationCompat.BigTextStyle().bigText(msg.text)).setPriority(NotificationCompat.PRIORITY_DEFAULT).setVisibility(NotificationCompat.VISIBILITY_PRIVATE).setAutoCancel(true).setContentIntent(tap).build()
        return try {
            // 同类用稳定ID：新的受允许提醒替换旧的同类卡片，不把过去多次提醒堆在通知栏；不同类仍可并存。
            val id = 0x4830 + type.ordinal
            NotificationManagerCompat.from(ctx).notify(id, n); true
        } catch (_: SecurityException) { false } catch (_: Exception) { false }
    }
    /**
     * @param shouldContinue Worker取消/停止检查（测试默认true）。
     * @return 本次提交投递意图的条数（不等于系统展示/用户已读）。读取异常向外抛给Worker决定重试；没有副作用前可重试。
     */
    fun deliverDue(ctx: Context, nowMs: Long, shouldContinue: () -> Boolean = { true }, poster: (Context, ReminderType, String, HealthRuleMessage, Long) -> Boolean = { c, t, k, m, n -> systemPoster(ctx, t, k, m, n) }): Int {
        if (nowMs <= 0L || !shouldContinue()) return 0
        val initial = HealthStore.healthReminderConfig(ctx)
        if (!enabledFor(initial, ReminderType.OVEREAT) && !enabledFor(initial, ReminderType.UNDEREAT) && !enabledFor(initial, ReminderType.EXERCISE_DUE) && !enabledFor(initial, ReminderType.REST_DUE)) return 0
        if (!notificationsUsable(ctx)) return 0
        val input = HealthReminderContextBuilder.build(ctx, nowMs, initial)
        var committed = 0
        for (planned in HealthReminderRules.evaluate(initial, input)) {
            if (planned.status != ReminderDecisionStatus.SEND) continue
            val msg = messageFor(planned.type) ?: continue
            if (!shouldContinue()) break
            // 设置可能在组装/提交之间变了：以最新已保存规则重新判定该类，关闭的、已不满足阈值的、权限或渠道不可用的一律不提交。
            val latest = HealthStore.healthReminderConfig(ctx)
            if (!enabledFor(latest, planned.type) || !notificationsUsable(ctx)) continue
            // 不只复用组装时的旧摄入/自述：提交前重读最新本机记录（例如用户刚清除恢复自述）重新判定。
            val freshInput = HealthReminderContextBuilder.build(ctx, nowMs, latest)
            val decision = HealthReminderRules.evaluate(latest, freshInput).firstOrNull { it.type == planned.type } ?: continue
            if (decision.status != ReminderDecisionStatus.SEND) continue
            // Store在共享锁内再次重读最新记录、复查仍到期并压缩旧健康行；写成功后立刻再查取消，已停止则不投递但保留至多一次意图。
            if (HealthStore.recordHealthRuleFired(ctx, decision.type, nowMs, verifyStillDue = true) != HealthWriteResult.OK) continue
            committed++
            val key = "health-rule:" + decision.type.name + ":" + freshInput.dayKey + ":" + nowMs
            if (!shouldContinue()) continue
            // 提交后投递失败也保留意图，至多尝试一次，下一轮由冷却/次数约束，不循环重试轰炸。
            try { poster(ctx, decision.type, key, msg, nowMs) } catch (_: Exception) { }
        }
        return committed
    }
}
