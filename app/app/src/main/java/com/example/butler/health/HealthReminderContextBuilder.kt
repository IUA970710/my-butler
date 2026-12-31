package com.example.butler.health

import android.content.Context
import com.example.butler.autobook.AutoBookStore
import java.util.Calendar

/**
 * P5 生产上下文组装（只读健康/账本适配，不写提醒或发通知）。
 * 摄入只用当前有效餐饮支出来源且完整已知的合计；撤销售后孤儿不参与。
 * 上次训练取真实保存日志；连续天数和疲劳只取用户当天亲手填的恢复自述，绝不由手环/步数推断。
 */
object HealthReminderContextBuilder {
    fun build(ctx: Context, nowMs: Long, config: HealthReminderConfig): HealthReminderInput {
        val day = HealthStore.dayKey(nowMs)
        val cal = Calendar.getInstance().apply { timeInMillis = nowMs }
        val minute = cal.get(Calendar.HOUR_OF_DAY) * 60 + cal.get(Calendar.MINUTE)
        val orders = HealthMealSources.fromOrders(AutoBookStore.loadTxns(ctx), HealthStore.mealPortions(ctx))
        val active = orders.map { it.txnId }.toSet()
        val entries = HealthStore.mealEntries(ctx).filter { HealthStore.dayKey(it.ts) == day && (it.txnId == null || it.txnId in active) }
        val summary = HealthIntakeRules.summarize(day, entries, HealthStore.dailyTargets(ctx))
        val intake = if (summary.isComplete) summary.totals else null
        val workoutTimes = HealthStore.workoutLogs(ctx).mapNotNull { it.ts.takeIf { t -> t > 0L && t <= nowMs } }
        val recovery = HealthStore.recoveryCheckInFor(ctx, day)
        val (days, fatigue) = RecoveryCheckInRules.inputFor(recovery)
        val fired = HealthStore.reminderStates(ctx).filter { it.type != ReminderType.SUPPLEMENT && it.firedAt != null && it.firedAt!! > 0L }
        val lastFired = fired.groupBy { it.type }.mapValues { (_, s) -> s.maxOf { it.firedAt!! } }
        val firedToday = fired.filter { HealthStore.dayKey(it.firedAt!!) == day }.groupingBy { it.type }.eachCount()
        return HealthReminderInput(nowMs, minute, day, intake, HealthStore.dailyTargets(ctx), workoutTimes.maxOrNull(), days, fatigue, lastFired, firedToday)
    }
}
