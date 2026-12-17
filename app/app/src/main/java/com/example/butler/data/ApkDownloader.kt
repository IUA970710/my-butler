package com.example.butler.data

import android.content.Context
import java.io.File
import java.io.RandomAccessFile
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicLong
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withContext

/**
 * APK 双源下载（A19/B10，2026-11-27）：
 *  - Gitee 国内源：单连接流式下载，1.4MB/s 实测 11MB 仅 7.8 秒。附件不支持 Range（返回 200 非 206），
 *    故不分段；按字节实时刷新进度（不再每段完成才跳一格）。
 *  - GitHub 回退源：8 段 Range 并发（48 秒 → 实测 43 秒），签名 blob URL 不带 Authorization，
 *    否则 401（与 tools/fetch_apk.py 同坑）。
 * 两源统一：SHA256 校验、任一段失败整体失败、绝不拼出坏包。
 */
object ApkDownloader {
    private const val PARTS = 8

    /**
     * @param segmented true=GitHub 走 8 段 Range 并发；false=Gitee 走单连接流式下载。
     */
    suspend fun download(
        ctx: Context,
        url: String,
        info: UpdateInfo,
        onProgress: (Int) -> Unit,
        segmented: Boolean = true
    ): File? = withContext(Dispatchers.IO) {
        val total = if (info.size > 0) info.size else probeSize(url)
        if (total <= 0) return@withContext null

        val target = File(ctx.filesDir, "update.apk")
        if (target.exists() && !target.delete()) return@withContext null

        val ok = if (segmented) downloadSegmented(url, total, target, onProgress)
                else downloadStream(url, total, target, onProgress)
        if (!ok) return@withContext null
        if (info.sha256.isNotBlank() && sha256(target) != info.sha256.lowercase()) return@withContext null
        target
    }

    /** Gitee 单连接：流式写入 + 按字节实时进度。 */
    private fun downloadStream(url: String, total: Long, target: File, onProgress: (Int) -> Unit): Boolean {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.requestMethod = "GET"
        conn.connectTimeout = 20000
        conn.readTimeout = 30000
        return try {
            if (conn.responseCode !in 200..299) return false
            var written = 0L
            var lastPercent = -1
            target.outputStream().use { out ->
                conn.inputStream.use { input ->
                    val buf = ByteArray(16 * 1024)
                    while (true) {
                        val n = input.read(buf)
                        if (n <= 0) break
                        out.write(buf, 0, n)
                        written += n
                        val percent = (written * 100 / total).toInt().coerceIn(0, 100)
                        if (percent != lastPercent) {
                            onProgress(percent)
                            lastPercent = percent
                        }
                    }
                }
            }
            written == total
        } catch (e: Exception) {
            false
        } finally {
            conn.disconnect()
        }
    }

    /** GitHub 8 段 Range 并发：每段独立写入，按累计字节实时进度。 */
    private suspend fun downloadSegmented(
        url: String,
        total: Long,
        target: File,
        onProgress: (Int) -> Unit
    ): Boolean {
        val part = (total + PARTS - 1) / PARTS
        val written = AtomicLong(0L)
        var lastPercent = -1
        val failed = java.util.concurrent.atomic.AtomicBoolean(false)

        coroutineScope {
            val jobs = (0 until PARTS).map { idx ->
                async {
                    val start = idx * part
                    val end = minOf(start + part - 1, total - 1)
                    if (start > end) return@async
                    val conn = URL(url).openConnection() as HttpURLConnection
                    conn.requestMethod = "GET"
                    conn.setRequestProperty("Range", "bytes=$start-$end")
                    conn.connectTimeout = 20000
                    conn.readTimeout = 30000
                    try {
                        if (conn.responseCode !in 200..299) {
                            failed.set(true)
                            return@async
                        }
                        RandomAccessFile(target, "rw").use { raf ->
                            raf.seek(start)
                            conn.inputStream.use { input ->
                                val buf = ByteArray(16 * 1024)
                                while (true) {
                                    val n = input.read(buf)
                                    if (n <= 0) break
                                    raf.write(buf, 0, n)
                                    val percent = (written.addAndGet(n.toLong()) * 100 / total).toInt().coerceIn(0, 100)
                                    if (percent != lastPercent) {
                                        onProgress(percent)
                                        lastPercent = percent
                                    }
                                }
                            }
                        }
                    } catch (e: Exception) {
                        failed.set(true)
                    } finally {
                        conn.disconnect()
                    }
                }
            }
            jobs.awaitAll()
        }

        return !failed.get() && written.get() == total
    }

    private fun probeSize(url: String): Long = try {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.requestMethod = "HEAD"
        conn.connectTimeout = 15000
        val len = conn.getHeaderFieldLong("Content-Length", -1L)
        conn.disconnect()
        len
    } catch (e: Exception) {
        -1L
    }

    private fun sha256(file: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buf = ByteArray(8192)
            while (true) {
                val n = input.read(buf)
                if (n <= 0) break
                md.update(buf, 0, n)
            }
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }
}
