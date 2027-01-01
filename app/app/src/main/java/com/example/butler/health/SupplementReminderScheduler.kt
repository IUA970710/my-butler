package com.example.butler.health

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.example.butler.ui.SupplementIntakeActivity
import com.example.butler.R

/** P3真实通道组件；已由送达hook调用协调器，但默认关闭，只有用户明确开启且授权后才注册。 */
object SupplementReminderScheduler {
    const val ACTION_FIRE = "com.example.butler.health.action.SUPPLEMENT_REMINDER"
    const val EXTRA_KEY = "reminder_key"
    private const val CHANNEL = "butler_health_supplement"
    private fun manager(ctx: Context) = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager
    private fun pi(ctx: Context, key: String): PendingIntent {
        val intent = Intent(ctx, SupplementReminderReceiver::class.java).setAction(ACTION_FIRE)
            .setData(Uri.Builder().scheme("hengxu-health").authority("supplement-reminder").appendPath(key).build())
        return PendingIntent.getBroadcast(ctx, 0x5355, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    }
    fun canScheduleExact(ctx: Context): Boolean = Build.VERSION.SDK_INT < Build.VERSION_CODES.S || manager(ctx).canScheduleExactAlarms()
    /** 不降级为不精确闹钟假装准点；权限缺失/系统拒绝返回false，由调用方保留pending并如实提示。 */
    fun schedule(ctx: Context, state: ReminderState): Boolean {
        if (state.type != ReminderType.SUPPLEMENT || state.scheduledAt <= 0L || state.firedAt != null || state.ackedAt != null) return false
        if (!canScheduleExact(ctx)) return false
        return try { manager(ctx).setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, state.scheduledAt, pi(ctx, state.dedupKey)); true } catch (_: SecurityException) { false } catch (_: Exception) { false }
    }
    fun cancel(ctx: Context, key: String) { try { manager(ctx).cancel(pi(ctx, key)) } catch (_: Exception) {} }
    /** 开机/进程重建后仅重排仍pending的真实状态；计数为成功注册数，不等于已送达。 */
    fun reschedulePending(ctx: Context): Int = HealthStore.reminderStates(ctx).count { it.type == ReminderType.SUPPLEMENT && it.firedAt == null && it.ackedAt == null && it.scheduledAt > 0L && schedule(ctx, it) }
    fun notificationsAllowed(ctx: Context): Boolean = NotificationManagerCompat.from(ctx).areNotificationsEnabled() && (Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(ctx, "android.permission.POST_NOTIFICATIONS") == PackageManager.PERMISSION_GRANTED)
    private fun post(ctx: Context, key: String) {
        if (!notificationsAllowed(ctx)) return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            if (nm.getNotificationChannel(CHANNEL) == null) nm.createNotificationChannel(NotificationChannel(CHANNEL, "补剂提醒", NotificationManager.IMPORTANCE_DEFAULT).apply { description = "送达后按自己的计划打卡，不推荐剂量" })
        }
        val open = Intent(ctx, SupplementIntakeActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        val tap = PendingIntent.getActivity(ctx, 0x5356, open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val n = NotificationCompat.Builder(ctx, CHANNEL).setSmallIcon(R.drawable.ic_stat_hengxu).setContentTitle("补剂提醒").setContentText("外卖已送到一段时间了，记得按自己的计划打卡。").setPriority(NotificationCompat.PRIORITY_DEFAULT).setAutoCancel(true).setContentIntent(tap).build()
        NotificationManagerCompat.from(ctx).notify(key.hashCode(), n)
    }
    /** 先验证当前状态和权限，再把firedAt提交成功，最后发通知；任一前置失败不假装触发。 */
    fun deliver(ctx: Context, key: String, nowMs: Long): Boolean {
        if (!notificationsAllowed(ctx)) return false
        val state = HealthStore.reminderStates(ctx).firstOrNull { it.type == ReminderType.SUPPLEMENT && it.dedupKey == key } ?: return false
        if (SupplementReminderRules.shouldFire(state, key, nowMs) != ReminderFireDecision.DELIVER) return false
        val fired = SupplementReminderRules.markFired(state, key, nowMs) ?: return false
        if (HealthStore.applyReminderChanges(ctx, ReminderTransition(listOf(fired), emptySet(), false)) != HealthWriteResult.OK) return false
        return try { post(ctx, key); true } catch (_: SecurityException) { false } catch (_: Exception) { false }
    }

    /**
     * 「实际到手」投递：只由本机订单送达终态证据触发，不受 ETA+30 计划时刻与 MAX_LATE 窗口限制
     * （提前到手，证据到达即可投；延后到手，证据到达也可投；不谎称准点）。
     * 与 ETA 路径共用同一条真实通道、同一通知 ID 和同一「先落 firedAt 证据再发通知」顺序：
     * firedAt/ackedAt 已存在说明该 capture 已提醒过，直接跳过，保证同一 capture 至多一次、不重复打扰。
     */
    fun deliverOnReceived(ctx: Context, key: String, nowMs: Long): Boolean {
        if (!notificationsAllowed(ctx)) return false
        if (nowMs <= 0L) return false
        val state = HealthStore.reminderStates(ctx).firstOrNull { it.type == ReminderType.SUPPLEMENT && it.dedupKey == key } ?: return false
        if (!SupplementDeliveryRules.isDeliverableState(state, key)) return false
        val fired = state.copy(firedAt = nowMs)
        if (HealthStore.applyReminderChanges(ctx, ReminderTransition(listOf(fired), emptySet(), false)) != HealthWriteResult.OK) return false
        return try { post(ctx, key); true } catch (_: SecurityException) { false } catch (_: Exception) { false }
    }
}

/** 生产事件适配边界；默认关闭时零副作用，开启时才把送达ETA计划落库并注册精确闹钟。 */
object SupplementReminderCoordinator {
    fun onMealDetected(ctx: Context, shop: String, dish: String, pkg: String, etaAtMs: Long, nowMs: Long, stableOrderKey: String? = null): Boolean {
        if (!HealthStore.supplementReminderEnabled(ctx) || pkg.isBlank() || shop.isBlank() || etaAtMs <= 0L) return false
        // 生产必须传自动记账同单稳定的orderKey；ETA修正不能换捕获键，否则旧pending不会被替换。
        val capture = stableOrderKey?.takeIf { it.isNotBlank() } ?: HealthKeys.mealCaptureId(pkg, shop, etaAtMs, nowMs, HealthStore::dayKey)
        val tr = SupplementReminderRules.onDetected(HealthStore.reminderStates(ctx), capture, etaAtMs, nowMs)
        for (key in tr.removeKeys) SupplementReminderScheduler.cancel(ctx, key)
        if (tr.upserts.isEmpty() && tr.removeKeys.isEmpty()) return false
        if (HealthStore.applyReminderChanges(ctx, tr) != HealthWriteResult.OK) return false
        tr.upserts.forEach { SupplementReminderScheduler.schedule(ctx, it) }
        return tr.schedule
    }
    /** 仅明确CANCELED终态调用；只撤同单未触发计划，已触发/确认证据保留，不动其它单。 */
    fun cancelOrder(ctx: Context, stableOrderKey: String): Boolean {
        if (stableOrderKey.isBlank()) return false
        val tr = SupplementReminderRules.onCancelled(HealthStore.reminderStates(ctx), stableOrderKey)
        if (tr.removeKeys.isEmpty()) return false
        if (HealthStore.applyReminderChanges(ctx, tr) != HealthWriteResult.OK) return false
        tr.removeKeys.forEach { SupplementReminderScheduler.cancel(ctx, it) }
        return true
    }
    fun setEnabled(ctx: Context, enabled: Boolean): HealthWriteResult {
        if (enabled && (!SupplementReminderScheduler.canScheduleExact(ctx) || !SupplementReminderScheduler.notificationsAllowed(ctx))) return HealthWriteResult.FAILED
        val r = HealthStore.setSupplementReminderEnabled(ctx, enabled)
        if (r == HealthWriteResult.OK && !enabled) HealthStore.reminderStates(ctx).filter { it.type == ReminderType.SUPPLEMENT && it.firedAt == null && it.ackedAt == null }.forEach { SupplementReminderScheduler.cancel(ctx, it.dedupKey) }
        // A378 P2：补剂提醒开启时一并安排「实际到手」周期检查（独立于 ETA+30 精确闹钟），关闭时一并取消。
        if (r == HealthWriteResult.OK) { try { SupplementDeliveryWorker.sync(ctx) } catch (_: Exception) { } }
        return r
    }
}

class SupplementReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != SupplementReminderScheduler.ACTION_FIRE) return
        val key = intent.data?.lastPathSegment ?: return
        try { SupplementReminderScheduler.deliver(context, key, System.currentTimeMillis()) } catch (_: Exception) {}
    }
}

class SupplementReminderBootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) { try { SupplementReminderScheduler.reschedulePending(context) } catch (_: Exception) {} }
    }
}
