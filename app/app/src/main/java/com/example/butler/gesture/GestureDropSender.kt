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
import java.util.UUID
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * GrabDrop v1.0 手机端：
 * - 3s 一次 HEARTBEAT 组播/广播到 239.255.77.88:9877 与 255.255.255.255:9877
 * - 握拳截图后启随机端口 TCP Server，广播 SCREENSHOT_READY；收到 GET\n 回 [4字节大端长度][PNG]
 * - 张手时广播 SCREENSHOT_RELEASE，PC 据此下载最近 10s 内未过期 offer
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

    /** 握拳截图后调用：启动 TCP Server 并广播 SCREENSHOT_READY。 */
    fun offer(png: ByteArray): Int {
        if (png.isEmpty()) return 0
        closeServer()
        val payload = GrabDropProtocol.frame(png)
        val srv = ServerSocket(0, 8, InetAddress.getByName("0.0.0.0"))
        server = srv
        frame = payload
        tcpPort = srv.localPort
        serverExecutor.execute {
            val expireAt = System.currentTimeMillis() + GrabDropProtocol.OFFER_TTL_MS + 3000L
            try {
                srv.soTimeout = 1000
                while (!closed.get() && System.currentTimeMillis() < expireAt && !srv.isClosed) {
                    val client = try { srv.accept() } catch (_: java.net.SocketTimeoutException) { continue }
                    serverExecutor.execute { serve(client, payload) }
                }
            } catch (e: Exception) {
                Log.d(TAG, "server loop ended: ${e.message}")
            } finally {
                if (server === srv) closeServer()
            }
        }
        val json = GrabDropProtocol.screenshotReadyJson(senderId, senderName, tcpPort, png.size)
        broadcast(json)
        Log.i(TAG, "offer port=$tcpPort size=${png.size}")
        return tcpPort
    }

    /** 张手投送：广播 SCREENSHOT_RELEASE，PC 连接最近未过期 offer。 */
    fun release() {
        broadcast(GrabDropProtocol.screenshotReleaseJson(senderId))
        Log.i(TAG, "release sender=$senderId")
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

    private fun serve(client: Socket, payload: ByteArray) {
        try {
            client.soTimeout = 2000
            val line = BufferedReader(InputStreamReader(client.getInputStream(), Charsets.UTF_8)).readLine()
            if (line == null || !line.trim().uppercase().startsWith("GET")) {
                Log.w(TAG, "unexpected request: $line")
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
    }

    companion object {
        private const val TAG = "GestureDrop"
        private const val PREFS = "hengxu_gesture"
        private const val KEY_ID = "sender_id"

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
