package com.example.butler.advice

import com.example.butler.data.Advice
import com.example.butler.data.BodyProfile
import com.example.butler.data.HealthLog

/**
 * 循证建议引擎接口（预留层，未接入运行时）。
 *
 * 实现约束：每条 Advice 的 evidenceIds 必须非空且全部可解析；
 * 无依据候选必须在实现内丢弃，不允许流向前端。
 */
interface AdviceEngine {
    fun evaluate(
        profile: BodyProfile,
        logs: List<HealthLog>,
        context: Map<String, String>
    ): List<Advice>
}

/**
 * 循证闸门：无依据或依据不可解析的候选一律不输出；无有效候选时静默返回 null。
 * 与后端 butler.health.select_best 保持同一铁律，双端一致。
 */
fun selectBest(candidates: List<Advice>, knownEvidenceIds: Set<String>): Advice? =
    candidates
        .filter { it.evidenceIds.isNotEmpty() && it.evidenceIds.all { id -> id in knownEvidenceIds } }
        .maxByOrNull { it.score }
