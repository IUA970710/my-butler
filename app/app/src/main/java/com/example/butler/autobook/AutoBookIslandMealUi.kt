package com.example.butler.autobook

/** 识别按钮的三个可见阶段；失败只影响按钮短提示，不代表已有识别结果失效。 */
enum class IslandScanButtonState { READY, BUSY, FAILED }

/**
 * 正式灵动岛的餐饮展示状态机（纯 JVM，无 I/O）。
 * 自动 DeliveryEta 只提供订单键和配送进度；店名/菜品只能由按钮点击后的可信识别结果写入。
 * 换单清空；同单进度保持；迟到/未点击的结果与失败回调均拒绝，避免串单或自动写卡。
 */
data class AutoBookIslandMealUi(
    val orderKey: String = "",
    private val buttonState: IslandScanButtonState = IslandScanButtonState.READY,
    private val failureLabel: String = "",
    val shop: String = "",
    val dish: String = "",
    val status: String = "",
    val detailsExpanded: Boolean = false
) {
    val isBusy: Boolean get() = buttonState == IslandScanButtonState.BUSY
    val buttonLabel: String get() = when (buttonState) {
        IslandScanButtonState.READY -> "识别明细"
        IslandScanButtonState.BUSY -> "识别中…"
        IslandScanButtonState.FAILED -> failureLabel
    }
    val hasRecognizedDetails: Boolean get() = shop.isNotBlank() && dish.isNotBlank()
    val detailsText: String get() = if (hasRecognizedDetails) "店铺：$shop\n菜品：$dish" else EMPTY_DETAILS_HINT

    /**
     * 自动进度刷新调用：真正新订单清空旧结果与忙碌态；同单修正预计时间保留稳定会话键、已识别店菜与展开态。
     * 无稳定键的旧调用仍以pkg+当前ETA作键，保持旧行为。
     */
    fun forOrder(pkg: String, etaAtMs: Long, stableOrderKey: String = ""): AutoBookIslandMealUi {
        val key = stableOrderKey.ifBlank { "$pkg|$etaAtMs" }
        return if (key == orderKey) this else AutoBookIslandMealUi(orderKey = key)
    }

    /** 只允许用户点击且当前不忙时进入识别中；空订单键不得发起。 */
    fun beginRecognition(): AutoBookIslandMealUi? {
        if (orderKey.isBlank() || buttonState == IslandScanButtonState.BUSY) return null
        return copy(buttonState = IslandScanButtonState.BUSY, failureLabel = "")
    }

    /** 成功必须来自本次点击代次且同时具备可信店名与菜品；updated 为真实回填结果，绝不推断。 */
    fun recognitionSucceeded(key: String, shop: String, dish: String, updated: Boolean): AutoBookIslandMealUi? {
        val s = shop.trim()
        val d = dish.trim()
        if (buttonState != IslandScanButtonState.BUSY || key != orderKey || s.isBlank() || d.isBlank()) return null
        return copy(
            buttonState = IslandScanButtonState.READY, failureLabel = "", shop = s, dish = d,
            status = if (updated) "已识别，明细已更新" else "已识别，本次未更新流水",
            detailsExpanded = true
        )
    }

    /** 本屏未识别/识别未完成：不写店名或菜品，不改旧 status，不自动展开；由视图短暂显示按钮文案。 */
    fun recognitionFailed(key: String, label: String = "未识别"): AutoBookIslandMealUi? {
        val clean = label.trim().take(6)
        if (buttonState != IslandScanButtonState.BUSY || key != orderKey || clean.isBlank()) return null
        return copy(buttonState = IslandScanButtonState.FAILED, failureLabel = clean)
    }

    /** 服务中断销毁在途识别：只把忙碌按钮恢复可点，不碰已有可信明细/状态/展开态。 */
    fun cancelBusy(): AutoBookIslandMealUi {
        if (!isBusy) return this
        return copy(buttonState = IslandScanButtonState.READY, failureLabel = "")
    }

    /** 仅相同订单且仍显示同一条短暂失败时复位；不会误清掉新一次识别或另一种提示。 */
    fun failureExpired(key: String, label: String): AutoBookIslandMealUi? {
        if (buttonState != IslandScanButtonState.FAILED || key != orderKey || failureLabel != label) return null
        return copy(buttonState = IslandScanButtonState.READY, failureLabel = "")
    }

    fun toggleDetails(): AutoBookIslandMealUi {
        if (buttonState == IslandScanButtonState.BUSY) return this
        return copy(detailsExpanded = !detailsExpanded)
    }

    companion object {
        const val EMPTY_DETAILS_HINT = "点上方「识别明细」查看店铺与菜品"
    }
}