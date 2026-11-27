package com.example.butler.data

import android.content.Context
import java.io.File
import java.io.RandomAccessFile
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withContext

/**
 * APK 分段并发下载。算法移植自已实测的 tools/fetch_apk.py：
 * 8 段 Range 并发（4 分钟 → 约 48 秒），签名 blob URL 不带 Authorization，SHA256 校验。
 */
object ApkDownloader {
    private const val PARTS = 8

    suspend fun download(
        ctx: Context,
        url: String,
        info: UpdateInfo,
        onProgress: (Int) -> Unit
    ): File? = withContext(Dispatchers.IO) {
        val total = if (info.size > 0) info.size else probeSize(url)
        if (total <= 0) return@withContext null

        val target = File(ctx.filesDir, "update.apk")
        if (target.exists() && !target.delete()) return@withContext null

        val part = (total + PARTS - 1) / PARTS
        val done = IntArray(PARTS)
        var failed = false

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
                        val code = conn.responseCode
                        if (code !in 200..299) {
                            failed = true
                            return@async
                        }
                        val bytes = conn.inputStream.use { it.readBytes() }
                        RandomAccessFile(target, "rw").use { raf ->
                            raf.seek(start)
                            raf.write(bytes)
                        }
                        done[idx] = bytes.size
                        val percent = (done.sum() * 100L / total).toInt()
                        onProgress(percent.coerceIn(0, 100))
                    } catch (e: Exception) {
                        failed = true
                    } finally {
                        conn.disconnect()
                    }
                }
            }
            jobs.awaitAll()
        }

        if (failed || done.sum().toLong() != total) return@withContext null
        if (info.sha256.isNotBlank() && sha256(target) != info.sha256.lowercase()) return@withContext null
        target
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
