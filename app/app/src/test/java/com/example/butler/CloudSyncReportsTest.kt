package com.example.butler

import android.net.Uri
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.File

/** 真机 v285 回归：返程任务启用时缓存秒开层必须已含 flight_return，不能等手动刷新/通知才出现。 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class CloudSyncReportsTest {
    @Test fun cachedReportsIncludesReturnFlightFromBundledReport() {
        val ctx = RuntimeEnvironment.getApplication()
        val sync = CloudSync(ctx, CoroutineScope(SupervisorJob() + Dispatchers.Unconfined))
        val cached = sync.cachedReports()
        assertEquals(setOf("weather", "etf", "flight", "flight_return"), cached.keys)
        val uri = cached.getValue("flight_return")
        assertTrue("flight_return 应有可加载的本地 file URI，实际为：$uri", uri.startsWith("file:"))
        val file = File(Uri.parse(uri).path!!)
        assertTrue("返程缓存文件应已从内置报告落盘：$file", file.exists() && file.length() > 1000)
        val html = file.readText(Charsets.UTF_8)
        assertTrue("返程报告不应为空壳/占位：len=${html.length}", html.contains("<html") && html.contains("更新时间"))
        val degraded = sync.cachedReports(degraded = true)
        assertEquals(setOf("weather", "etf", "flight", "flight_return"), degraded.keys)
        assertTrue(degraded.getValue("flight_return").startsWith("file:"))
    }
}
