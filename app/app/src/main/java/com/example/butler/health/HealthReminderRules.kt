package com.example.butler.health

/**
 * P5 提醒的用户设置。默认全部关闭，不替用户主动打扰；默认数值只是可恢复的保守起点，
 * 不是医学诊断标准/处方。用户可在APP内调整每个阈值；不引入黑盒自适应。
 * 所有分钟均为本机当地一天内分钟数[0,1439]。
 */
data class HealthReminderConfig(
    val overeatEnabled: Boolean = false,
    val undereatEnabled: Boolean = false,
    val inactivityEnabled: Boolean = false,
    val recoveryEnabled: Boolean = false,
    val undereatAfterMinute: Int = 21 * 60,
    val inactivityDays: Int = 7,
    val recoveryLoadDays: Int = 3,
    val recoveryFatigueThreshold: Int = 7,
    val quietEnabled: Boolean = true,
    val quietStartMinute: Int = 22 * 60,
    val quietEndMinute: Int = 7 * 60,
    val cooldownMinutes: Int = 180,
    val maxPerTypePerDay: Int = 2
) {
    companion object {
        const val EXPLANATION = "默认全部关闭；开启后按你设置的上下限与保守起点提示，只作日常记录参考，不诊断疾病、不替代医生或营养师。可恢复默认。"
    }
}

enum class ReminderDecisionStatus { SEND, SKIP_DISABLED, SKIP_NOT_DUE, SKIP_INSUFFICIENT_DATA, SKIP_NO_TARGET, SKIP_QUIET, SKIP_COOLDOWN, SKIP_DAILY_CAP }
data class ReminderDecision(val type: ReminderType, val status: ReminderDecisionStatus, val reason: String)

/** 引擎只读输入；缺项必须传null/空，不得用0或默认体重/固定摄入填补。 */
data class HealthReminderInput(
    val nowMs: Long,
    val nowMinute: Int,
    val dayKey: String,
    val intake: NutritionFacts?,
    val targets: DailyTargets,
    val lastWorkoutAtMs: Long?,
    val consecutiveTrainingDays: Int?,
    val fatigueScore: Int?,
    val lastFiredAtMs: Map<ReminderType, Long> = emptyMap(),
    val firedCountToday: Map<ReminderType, Int> = emptyMap()
)

object HealthReminderRules {
    fun validate(c: HealthReminderConfig): List<String> = buildList {
        if (c.undereatAfterMinute !in 0..1439) add("少吃提醒的最早时刻须在当天0到1439分钟")
        if (c.quietStartMinute !in 0..1439 || c.quietEndMinute !in 0..1439) add("静默时段须在当天0到1439分钟")
        if (c.quietEnabled && c.quietStartMinute == c.quietEndMinute) add("静默开始与结束不能相同；不想静默请关闭开关")
        if (c.inactivityDays !in 1..60) add("久未训练天数应在1到60天")
        if (c.recoveryLoadDays !in 2..14) add("连续训练天数门槛应在2到14天，不用单日数据下结论")
        if (c.recoveryFatigueThreshold !in 1..10) add("自我疲劳门槛应在1到10")
        if (c.cooldownMinutes !in 0..1440) add("同类提醒间隔应在0到1440分钟")
        if (c.maxPerTypePerDay !in 1..24) add("同类每日提醒次数应在1到24次")
    }

    fun inQuietHours(c: HealthReminderConfig, minute: Int): Boolean {
        if (!c.quietEnabled) return false
        return if (c.quietStartMinute < c.quietEndMinute) minute >= c.quietStartMinute && minute < c.quietEndMinute
        else minute >= c.quietStartMinute || minute < c.quietEndMinute // 跨午夜，例如22:00–07:00
    }

    /**
     * 只计算“此刻是否建议提醒”，不直接发通知、不写存储。
     * 判定顺序：开关→目标/数据是否足够→条件是否达到→静默→同类冷却→每日同类上限。
     * 缺数据不提醒；用户可以关闭单类提醒。未完成当天摄入不用于“吃少”结论，避免上午误催。
     */
fun evaluate(c: HealthReminderConfig, input: HealthReminderInput): List<ReminderDecision> {
        if (validate(c).isNotEmpty()) return listOf(ReminderDecision(ReminderType.OVEREAT, ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, "提醒设置参数无效，本次不提醒"))
        val out = mutableListOf<ReminderDecision>()
        fun gate(type: ReminderType, enabled: Boolean, raw: Pair<ReminderDecisionStatus, String>): ReminderDecision {
            if (!enabled) return ReminderDecision(type, ReminderDecisionStatus.SKIP_DISABLED, "此提醒未开启")
            if (raw.first != ReminderDecisionStatus.SEND) return ReminderDecision(type, raw.first, raw.second)
            if (input.nowMinute !in 0..1439) return ReminderDecision(type, ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, "当前本机时刻无效，不提醒")
            if (inQuietHours(c, input.nowMinute)) return ReminderDecision(type, ReminderDecisionStatus.SKIP_QUIET, "在你的静默时段内，不打扰")
            val last = input.lastFiredAtMs[type]
            if (last != null) {
                val delta = input.nowMs - last
                if (delta < 0) return ReminderDecision(type, ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, "上次提醒时间异常，为安全本次不提醒")
                if (delta < c.cooldownMinutes * 60_000L) return ReminderDecision(type, ReminderDecisionStatus.SKIP_COOLDOWN, "距同类上次提醒未满" + c.cooldownMinutes + "分钟")
            }
            if ((input.firedCountToday[type] ?: 0) >= c.maxPerTypePerDay) return ReminderDecision(type, ReminderDecisionStatus.SKIP_DAILY_CAP, "今天此类提醒已达你设置的上限")
            return ReminderDecision(type, ReminderDecisionStatus.SEND, raw.second)
        }
        // 吃多：只有用户启用目标且当天摄入汇总已知才判断。超过自己设的上限才是“吃多”。
        val t = input.targets
        val validIntake = input.intake != null && listOf(input.intake.kcal, input.intake.carbG, input.intake.proteinG, input.intake.fatG).all { it.isFinite() && it >= 0.0 }
        val anyMax = t.enabled && listOf(t.kcalMax, t.carbMax, t.proteinMax, t.fatMax).any { it > 0.0 && it.isFinite() }
        val anyMin = t.enabled && listOf(t.kcalMin, t.carbMin, t.proteinMin, t.fatMin).any { it > 0.0 && it.isFinite() }
        val over = validIntake && ((t.kcalMax > 0.0 && input.intake!!.kcal > t.kcalMax) || (t.carbMax > 0.0 && input.intake!!.carbG > t.carbMax) || (t.proteinMax > 0.0 && input.intake!!.proteinG > t.proteinMax) || (t.fatMax > 0.0 && input.intake!!.fatG > t.fatMax))
        val under = validIntake && ((t.kcalMin > 0.0 && input.intake!!.kcal < t.kcalMin) || (t.carbMin > 0.0 && input.intake!!.carbG < t.carbMin) || (t.proteinMin > 0.0 && input.intake!!.proteinG < t.proteinMin) || (t.fatMin > 0.0 && input.intake!!.fatG < t.fatMin))
        out += gate(ReminderType.OVEREAT, c.overeatEnabled, when {
            !anyMax -> ReminderDecisionStatus.SKIP_NO_TARGET to "未设置有效热量或宏量上限，不判断吃多"
            !validIntake -> ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA to "当天摄入不完整或未知，不判断吃多"
            over -> ReminderDecisionStatus.SEND to "当天已记录的热量/碳水/蛋白/脂肪中至少一项超过你设置的上限；只是记录提示，不是疾病判断"
            else -> ReminderDecisionStatus.SKIP_NOT_DUE to "尚未超过你设置的热量或宏量上限"
        })
        // 吃少：必须到了用户设定时刻且当天摄入汇总完整已知；不催没记录的人。
        out += gate(ReminderType.UNDEREAT, c.undereatEnabled, when {
            !anyMin -> ReminderDecisionStatus.SKIP_NO_TARGET to "未设置有效热量或宏量下限，不判断吃少"
            !validIntake -> ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA to "当天摄入不完整或未知，不判断吃少"
            input.nowMinute !in 0..1439 || input.nowMinute < c.undereatAfterMinute -> ReminderDecisionStatus.SKIP_NOT_DUE to "还未到你设置的每日核对时刻"
            under -> ReminderDecisionStatus.SEND to "到了你设置的核对时刻，已记录的热量/碳水/蛋白/脂肪中至少一项低于你设置的下限；缺餐记录时不作健康结论"
            else -> ReminderDecisionStatus.SKIP_NOT_DUE to "已记录热量及宏量均未低于你设置的下限"
        })
        // 久未训练：从未记录时不推断“久未”；只从最后一次真实训练算起。
        out += gate(ReminderType.EXERCISE_DUE, c.inactivityEnabled, when {
            input.lastWorkoutAtMs == null -> ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA to "还没有可用的上次训练记录，不推断久未训练"
            input.nowMs <= 0L || input.lastWorkoutAtMs <= 0L || input.lastWorkoutAtMs > input.nowMs -> ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA to "训练时间数据异常，不提醒"
            input.nowMs - input.lastWorkoutAtMs >= c.inactivityDays * 86_400_000L -> ReminderDecisionStatus.SEND to "距上次记录的训练已达到你设置的天数，可自行决定是否活动"
            else -> ReminderDecisionStatus.SKIP_NOT_DUE to "距上次训练还未到你设置的天数"
        })
        // 恢复提醒：至少连续训练天数与主观疲劳两项都达到用户门槛才提示，单日饮食/步数绝不推断。
        out += gate(ReminderType.REST_DUE, c.recoveryEnabled, when {
            input.consecutiveTrainingDays == null || input.fatigueScore == null -> ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA to "连续训练天数或自我疲劳评分缺失，数据不足不判断恢复/过度训练"
            input.consecutiveTrainingDays < 0 || input.fatigueScore !in 0..10 -> ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA to "训练或疲劳数据异常，不判断恢复/过度训练"
            input.consecutiveTrainingDays >= c.recoveryLoadDays && input.fatigueScore >= c.recoveryFatigueThreshold -> ReminderDecisionStatus.SEND to "连续训练天数与自我疲劳都达到你设置的门槛，可考虑休息或降低强度；不是医疗诊断"
            else -> ReminderDecisionStatus.SKIP_NOT_DUE to "尚未同时达到你设置的连续训练天数与自我疲劳门槛"
        })
        return out
    }
}
