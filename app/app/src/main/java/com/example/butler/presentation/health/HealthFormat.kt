package com.example.butler.presentation.health

import java.math.BigDecimal

/** 健康功能层数值展示格式；界面层旧 trimNum 委托到这里，保持单一实现。 */
internal fun healthTrimNum(v: Double): String = if (!v.isFinite()) "" else BigDecimal.valueOf(v).stripTrailingZeros().toPlainString()

internal fun healthWorkoutWriteError(r: com.example.butler.health.HealthWriteResult): String = when (r) {
    com.example.butler.health.HealthWriteResult.LIMIT_REACHED -> "已达健康记录数量上限，请先整理不用的旧记录"
    else -> "请检查输入后重试"
}
