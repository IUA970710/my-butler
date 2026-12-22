package com.example.butler.notify

/**
 * A316（2026-12-22 用户勾选）：通知展示层统一过滤——单一真源。
 *
 * 用户勾选取消的 5 类噪音（APP 端不展示，云端记录保留审计）：
 *  1. 执行回执：body 含「执行成功（耗时 Ns）」（executor._make_notice 默认正文）
 *  2. 回执详情弹窗：由 1 派生，incomingNotice 命中即不弹
 *  3. 窗口复核：title 含「窗口复核」（注意不误伤「16:00档·复核」机票比价）
 *  4. 巡检告警：title 含「任务巡检」
 *  5. 历史测试串：title 含 测试/联调/自测/修复，或 body 含【测试推送】/【测试2】/
 *     【模拟测试】/【链路验证·非早报】
 *
 * 保留（用户明确勾「保留」）：失败告警、机票低价/比价结论、ETF 核验、保活引导、
 * 三类通知渠道、所有 Toast。识别规则必须不误伤这些，见
 * backend/tests/test_notice_filter_guard.py 故障注入。
 *
 * 源头 executor 不动（A58 云端通知生产链完整 + 审计价值）；只在 APP 展示层过滤。
 * 所有消费点（PollWorker 通知栏 / MainActivity 冷启动弹窗与详情弹窗 /
 * NoticeRepository 首页卡与执行动态）必须调用本对象，禁止各自写正则。
 */
object NoticeFilter {
    /** 执行回执特征：executor 默认正文「XX 执行成功（耗时 X.Xs）」。
     *  机票比价/ETF核验/失败告警的 body 被脚本 NOTICE_BODY 覆盖，不含此串。 */
    private val EXEC_RECEIPT = Regex("执行成功（耗时\\s*[0-9]+(?:\\.[0-9]+)?s）")

    /** 窗口复核：仅 title 精确含「窗口复核」四字；「XX档·复核」是机票比价，保留。 */
    private val WINDOW_RECHECK = Regex("窗口复核")

    /** 巡检告警：title 含「任务巡检」（含「任务巡检告警」「任务巡检·测试告警」）。 */
    private val PATROL = Regex("任务巡检")

    /** 历史测试串：title 关键词。 */
    private val TEST_TITLE = Regex("测试|联调|自测|修复")

    /** 历史测试串：body 关键词（旧推送的实验标记）。 */
    private val TEST_BODY = Regex("【测试推送】|【测试2】|【模拟测试】|【链路验证·非早报】")

    /**
     * 是否应在 APP 展示层隐藏这条通知。
     * @param title 通知标题
     * @param body 通知正文
     */
    fun shouldHide(title: String, body: String): Boolean {
        if (EXEC_RECEIPT.containsMatchIn(body)) return true
        if (WINDOW_RECHECK.containsMatchIn(title)) return true
        if (PATROL.containsMatchIn(title)) return true
        if (TEST_TITLE.containsMatchIn(title)) return true
        if (TEST_BODY.containsMatchIn(body)) return true
        return false
    }
}
