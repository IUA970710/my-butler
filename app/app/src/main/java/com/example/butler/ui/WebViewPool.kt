package com.example.butler.ui

import android.content.Context
import android.graphics.Color
import android.view.ViewGroup
import android.webkit.WebView
import android.webkit.WebViewClient
import kotlinx.coroutines.sync.withLock
import com.example.butler.ui.HabitBridge
import com.example.butler.ui.HabitInject

/**
 * 报告 WebView 池：三个标签各持有一个 WebView，避免切标签重复 loadUrl 大 HTML
 * （历史问题：单 WebView 每次切 tab 重载 482KB + 未 destroy 导致泄漏）。
 *
 * 生命周期由调用方（ResultsScreen）持有，随结果页 remember / onDispose 统一销毁，
 * 不放 ViewModel 或 object 单例——否则会持有已销毁 Activity，旋屏必崩。
 *
 * 关键设计：
 *  1) loadedUri 用进程内 Map 记录"实际传给 loadUrl 的 uri"，不依赖 web.url 比对。
 *     file://?v= 的 query 可能被 WebView 规范化掉，web.url != uri 会永真导致每次重组重载。
 *  2) 同一个 WebView 不被 attach 到多个 parent；切标签时先 removeAllViews 再 addView。
 *  3) 主题注入统一走 ReportTheme.inject；深浅色切换时对全部已加载 WebView 重新注入。
 */
class WebViewPool(
    private val context: Context,
    /** 首帧渲染完成回调（onPageFinished）。默认 null——结果页三报告不传，行为零改变。
     *  财务页传入用于收起骨架占位：首次打开无缓存时 WebView loadUrl→首帧之间会白屏。 */
    private val onFirstFrame: ((String) -> Unit)? = null
) {

    private val views = mutableMapOf<String, WebView>()
    /** key -> 实际 loadUrl 的 uri；避免依赖 WebView 规范化后的 web.url 比对。 */
    private val loadedUri = mutableMapOf<String, String>()
    /** A361：onPageFinished 已到的 key。重载期间失效，防止实况条注入到即将被替换的旧页面。 */
    private val pageReady = mutableSetOf<String>()
    /** A361：只保留每个 key 最新一次待注入动作；页面就绪后兑现一次即清。 */
    private val pendingPageReady = mutableMapOf<String, (WebView) -> Unit>()
    private var dark = false

    fun configureDark(isDark: Boolean) {
        dark = isDark
        // 已加载且 onPageFinished 已到的才重注入：A361 pageReady 栅栏必须同时覆盖主题与执行概览。
        // 若新报告正在加载，提前注入会在残缺 DOM 上把概览 wrap 追加到 body 顶部，随后报告表格排到它后面；
        // onPageFinished 会按当前 dark 正常注入一次，无需在此抢跑。
        views.forEach { (key, web) ->
            if (loadedUri.containsKey(key) && pageReady.contains(key)) {
                ReportTheme.inject(web, dark)
                // 执行记录概览跟随深浅色重注入（幂等，只更新内容与配色，且校准锚点）。
                if (key == "weather") HabitInject.inject(web, dark)
            }
        }
    }

    /** 取 key 对应的 WebView；uri 变化时（内容更新）才 loadUrl，否则直接复用。 */
    fun get(key: String, uri: String): WebView {
        val web = views.getOrPut(key) { create(key) }
        web.tag = key
        if (uri.isNotBlank() && loadedUri[key] != uri) {
            loadedUri[key] = uri
            pageReady.remove(key)
            web.loadUrl(uri) // onPageFinished 里按 web.tag 找到 key 再注入当前 dark
        }
        return web
    }

    /**
     * A361：页面就绪栅栏。实况条必须画在这一次报告加载完成之后；若新 URI 尚未交给 WebView，
     * 或 onPageFinished 尚未回来，只暂存最新动作，加载完成再兑现，绝不在旧 DOM 上画完即被冲掉。
     * expectedUri 是调用方这一次要显示的报告版本；同一个已就绪页面则立即注入，不改旧路径。
     */
    fun whenPageReady(key: String, expectedUri: String, action: (WebView) -> Unit) {
        val web = views[key] ?: return
        if (pageReady.contains(key) && (expectedUri.isBlank() || loadedUri[key] == expectedUri)) {
            action(web)
            return
        }
        pendingPageReady[key] = action
    }

    /** 只有真正加载过内容的 WebView 才需要预热/注入；空 uri 不产生视图内容。 */
    fun hasLoaded(key: String): Boolean = loadedUri[key]?.isNotBlank() == true

    /** 池级串行预热锁：多个可见 ReportPage 共享同一个池，预热必须全局串行。 */
    private val preloadMutex = kotlinx.coroutines.sync.Mutex()

    /** A332：串行预热其余报告，避免首次进入同时 loadUrl 多份大 HTML
     *  （ETF 466KB + 两份机票 247KB）触发 Chromium tile 内存超限、首屏长时间白屏。 */
    suspend fun preloadSerial(entries: List<Pair<String, String>>, intervalMs: Long = 300L) {
        preloadMutex.withLock {
            entries.forEach { (key, uri) ->
                if (uri.isNotBlank() && loadedUri[key] != uri) {
                    get(key, uri)
                    kotlinx.coroutines.delay(intervalMs)
                }
            }
        }
    }

    private fun create(key: String): WebView = WebView(context).apply {
        settings.javaScriptEnabled = true       // ETF 内嵌 Chart.js 必需
        settings.allowFileAccess = true
        settings.domStorageEnabled = true
        // v20：页面级 pinch 会抢走 ETF 放大图里 Chart.js 的双指缩放（用户复现"偶发无法缩放"）。
        // 报告的 viewport 已写 user-scalable=no，但部分 Android WebView 不遵守，这里兜底钉死。
        settings.setSupportZoom(false)
        settings.builtInZoomControls = false
        setBackgroundColor(Color.TRANSPARENT)
        // A(2026-12-21) 执行记录：仅天气 WebView 注册 JS 桥，其他页零影响。
        if (key == "weather") addJavascriptInterface(HabitBridge(context), "butlerHabit")
        webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView?, url: String?) {
                super.onPageFinished(view, url)
                // 用 tag 记录 key；主题取池当前 dark，保证与系统设置一致。
                view?.let {
                    ReportTheme.inject(it, dark)
                    if (key == "weather") HabitInject.inject(it, dark)
                }
                // A361：先完成主题/习惯注入，再兑现一次实况条；失败只丢弃本次临时提示，不影响页面。
                if (view != null) {
                    pageReady.add(key)
                    pendingPageReady.remove(key)?.let { action -> runCatching { action(view) } }
                }
                // 首帧就绪：财务页据此收起骨架（默认 null，结果页不受影响）。
                onFirstFrame?.invoke(key)
            }
        }
        tag = key
    }

    /** 从宿主容器移除所有 WebView（切标签/离开结果页），避免多 parent 持有。 */
    fun detachFrom(container: ViewGroup) {
        container.removeAllViews()
    }

    /** 结果页销毁时统一释放，杜绝每次切 tab 泄漏一个 WebView。 */
    fun destroyAll() {
        views.values.forEach { web ->
            runCatching {
                (web.parent as? ViewGroup)?.removeView(web)
                web.stopLoading()
                web.clearCache(false)
                web.destroy()
            }
        }
        views.clear()
        loadedUri.clear()
        pageReady.clear()
        pendingPageReady.clear()
    }
}
