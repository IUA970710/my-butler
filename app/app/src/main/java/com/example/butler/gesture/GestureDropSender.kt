package com.example.butler.gesture

import android.content.Context
import android.net.wifi.WifiManager
import android.os.Build
import android.util.Log
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.security.SecureRandom
import java.util.Locale
import java.util.UUID
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * GrabDrop v1.0 手机端（一次性 token 加固）：
 * - 3s 一次 HEARTBEAT 组播/广播到 239.255.77.88:9877 与 255.255.255.255:9877
 * - 握拳截图后启随机端口 TCP Server，广播带 32B 随机 token 的 SCREENSHOT_READY；
 *   TCP 仅接受 GET <token>\n，回 [4字节大端长度][JPEG/PNG]
 * - 张手时广播 SCREENSHOT_RELEASE，PC 据此下载 30s 内未过期 offer
 * - 持有 WifiManager.MulticastLock 以便接收组播
 */
class GestureDropSender(context: Context) {
    private val app = context.applicationContext
    val senderId: String = loadOrCreateSenderId(app)
    val senderName: String = Build.MODEL.orEmpty().ifBlank { "HengXu" }

    private val wifi: WifiManager? =
        runCatching { app.getSystemService(Context.WIFI_SERVICE) as WifiManager }.getOrNull()
    private var lock: WifiManager.MulticastLock? = null
    private val udp: DatagramSocket = DatagramSocket().apply { broadcast = true }
    private val heartbeat: ScheduledExecutorService = Executors.newSingleThreadScheduledExecutor()
    private val serverExecutor = Executors.newCachedThreadPool()
    @Volatile private var server: ServerSocket? = null
    @Volatile private var tcpPort = 0
    @Volatile private var frame: ByteArray? = null
    @Volatile private var token: String = ""
    @Volatile private var offerExpiresAt = 0L
    private val closed = AtomicBoolean(false)

    fun start() {
        try {
            lock = wifi?.createMulticastLock("hengxu_gesture")?.apply {
                setReferenceCounted(false)
                acquire()
            }
        } catch (e: Exception) {
            Log.w(TAG, "MulticastLock failed: ${e.message}")
        }
        heartbeat.scheduleAtFixedRate({
            runCatching { broadcast(GrabDropProtocol.heartbeatJson(senderId, senderName, tcpPort)) }
                .onFailure { Log.w(TAG, "heartbeat failed: ${it.message}") }
        }, 0L, GrabDropProtocol.HEARTBEAT_INTERVAL_MS, TimeUnit.MILLISECONDS)
    }

    /** 当前 offer 是否仍有效（未过期、未被清除）。 */
    fun hasValidOffer(): Boolean =
        frame != null && token.length == 64 && System.currentTimeMillis() < offerExpiresAt

    /** 握拳截图后调用：生成一次性 token、启动 TCP Server 并广播 SCREENSHOT_READY。 */
    fun offer(bytes: ByteArray, format: String = "jpeg"): Int {
        if (bytes.isEmpty()) return 0
        closeServer()
        val payload = GrabDropProtocol.frame(bytes)
        val srv = ServerSocket(0, 8, InetAddress.getByName("0.0.0.0"))
        val newToken = randomToken()
        server = srv
        frame = payload
        token = newToken
        offerExpiresAt = System.currentTimeMillis() + GrabDropProtocol.OFFER_TTL_MS
        tcpPort = srv.localPort
        serverExecutor.execute {
            val stopAt = offerExpiresAt + 3000L
            try {
                srv.soTimeout = 1000
                while (!closed.get() && System.currentTimeMillis() < stopAt && !srv.isClosed) {
                    val client = try { srv.accept() } catch (_: java.net.SocketTimeoutException) { continue }
                    serverExecutor.execute { serve(client, payload, newToken) }
                }
            } catch (e: Exception) {
                Log.d(TAG, "server loop ended: ${e.message}")
            } finally {
                if (server === srv) closeServer()
            }
        }
        val json = GrabDropProtocol.screenshotReadyJson(senderId, senderName, tcpPort, bytes.size, newToken, format)
        broadcastRepeated(json)
        Log.i(TAG, "offer port=$tcpPort size=${bytes.size} token=${newToken.take(8)}…")
        return tcpPort
    }

    /** 张手投送：广播 SCREENSHOT_RELEASE，PC 凭 token 连接最近未过期 offer。 */
    fun release() {
        broadcastRepeated(GrabDropProtocol.screenshotReleaseJson(senderId))
        Log.i(TAG, "release sender=$senderId")
    }

    /** 同一 payload 0/250/500ms 连发 3 次抗 UDP 丢包；PC 端 0.5s 去重 + RELEASE 1.0s 幂等。 */
    private fun broadcastRepeated(json: String) {
        broadcast(json)
        for (delayMs in longArrayOf(250L, 500L)) {
            heartbeat.schedule({
                runCatching { broadcast(json) }
                    .onFailure { Log.w(TAG, "repeat broadcast failed: ${it.message}") }
            }, delayMs, TimeUnit.MILLISECONDS)
        }
    }

    fun stop() {
        closed.set(true)
        closeServer()
        heartbeat.shutdownNow()
        serverExecutor.shutdownNow()
        runCatching { udp.close() }
        runCatching { lock?.release() }
        lock = null
    }

    private fun serve(client: Socket, payload: ByteArray, activeToken: String) {
        try {
            client.soTimeout = 2000
            val line = BufferedReader(InputStreamReader(client.getInputStream(), Charsets.UTF_8)).readLine()
            if (!GrabDropProtocol.isAuthorizedGet(line, activeToken)) {
                Log.w(TAG, "unauthorized GET rejected: ${line?.take(16)}")
                return
            }
            client.getOutputStream().use { it.write(payload); it.flush() }
            Log.i(TAG, "served ${payload.size} bytes")
        } catch (e: Exception) {
            Log.w(TAG, "serve failed: ${e.message}")
        } finally {
            runCatching { client.close() }
        }
    }

    private fun broadcast(json: String) {
        val bytes = json.toByteArray(Charsets.UTF_8)
        val targets = listOf(
            InetAddress.getByName(GrabDropProtocol.MULTICAST_GROUP),
            InetAddress.getByName(GrabDropProtocol.BROADCAST_ADDRESS)
        )
        for (addr in targets) {
            runCatching { udp.send(DatagramPacket(bytes, bytes.size, addr, GrabDropProtocol.DISCOVERY_PORT)) }
                .onFailure { Log.w(TAG, "broadcast to ${addr.hostAddress} failed: ${it.message}") }
        }
    }

    private fun closeServer() {
        runCatching { server?.close() }
        server = null
        tcpPort = 0
        frame = null
        token = ""
        offerExpiresAt = 0L
    }

    companion object {
        private const val TAG = "GestureDrop"
        private const val PREFS = "hengxu_gesture"
        private const val KEY_ID = "sender_id"

        private fun randomToken(): String {
            val bytes = ByteArray(32)
            SecureRandom().nextBytes(bytes)
            return bytes.joinToString("") { "%02x".format(Locale.ROOT, it) }
        }

        private fun loadOrCreateSenderId(ctx: Context): String {
            val p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val saved = p.getString(KEY_ID, null)
            if (saved != null && saved.length == 8) return saved
            val id = UUID.randomUUID().toString().replace("-", "").take(8).uppercase()
            p.edit().putString(KEY_ID, id).apply()
            return id
        }
    }
}
