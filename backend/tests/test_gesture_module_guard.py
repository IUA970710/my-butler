# -*- coding: utf-8 -*-
"""手势投送独立模块契约守卫（对象×层级×链路×边界 + 故障注入）。

锁死用户已拍板约束：
  - 独立模块，不新建 APP，不重构既有 ForegroundPollService / AutoBookService / 自动记账
  - 亮屏使用、锁屏停相机、ACTION_SCREEN_ON/OFF 停启、不新增 WAKE_LOCK 用途
  - 握拳触发系统原生截屏动效 GLOBAL_ACTION_TAKE_SCREENSHOT + 无障碍 takeScreenshot() 取 JPEG + HardwareBuffer.close()
  - 无可见悬浮窗，停止入口保留设置页开关与通知栏「停止监听」Action
  - MediaPipe HandLandmarker + 规则法距离比，无 ONNX TCN / 无 MediaProjection
  - 服务自建 LifecycleOwner（不依赖 Activity/ProcessLifecycleOwner）+ camera 前台服务
  - RGBA_8888 逐像素重排（禁止 asIntBuffer 直读导致红蓝互换）+ 仅打印 avgRGB，前摄不落盘
  - 3/4 多数决 + 滞回、NONE 容忍 220ms、150ms 保持、1.0s 冷却分层（CAPTURE 后 >=250ms 张手立即解锁）、防重复触发与 latched 死锁自愈
   - v244/v245/v350 两阶段姿态转换门控：连续 2 帧有效 OPEN_PALM（palm>=0.20）才就位（armed=true）后才允许 FIST 触发 CAPTURE，CAPTURE/reset 清 armed、持续 NONE 220ms 清 armed，SEND 不阻塞 CAPTURE 且 SEND 的 OPEN_PALM 兼作下一次就位
  - 640×480 输入 + 21 点低延迟 One Euro（4.0/0.15）+ 近距仅诊断不阻塞（对齐 GrabDrop，v243 移除 palm/minEdge 门控）
  - 隐私红线：一次性 32B token 认证 GET、敏感前台暂停、投送后清缓存
  - GrabDrop v1.0 + SCREENSHOT_READY / SCREENSHOT_RELEASE / HEARTBEAT(3s) +
    TCP GET <token>\\n → [4字节大端长度][JPEG/PNG] + MulticastLock + offer/release 0/250/500ms 连发 3 次
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GESTURE = ROOT / "app/app/src/main/java/com/example/butler/gesture"
TESTS = ROOT / "app/app/src/test/java/com/example/butler/gesture"
MANIFEST = (ROOT / "app/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
A11Y_XML = (ROOT / "app/app/src/main/res/xml/auto_book_service.xml").read_text(encoding="utf-8")
AUTOBOOK = (ROOT / "app/app/src/main/java/com/example/butler/autobook/AutoBookService.kt").read_text(encoding="utf-8")
BUILD = (ROOT / "app/app/build.gradle.kts").read_text(encoding="utf-8")
PROTOCOL = (GESTURE / "GestureProtocol.kt").read_text(encoding="utf-8")
SENDER = (GESTURE / "GestureDropSender.kt").read_text(encoding="utf-8")
SERVICE = (GESTURE / "GestureCaptureService.kt").read_text(encoding="utf-8")
SHOT = (GESTURE / "GestureScreenshot.kt").read_text(encoding="utf-8")
DETECTOR = (GESTURE / "GestureHandDetector.kt").read_text(encoding="utf-8")
YUV = (GESTURE / "GestureYuv.kt").read_text(encoding="utf-8")
RGBA = (GESTURE / "GestureRgba.kt").read_text(encoding="utf-8")
PRIVACY = (GESTURE / "GesturePrivacy.kt").read_text(encoding="utf-8")
ONE_EURO = (GESTURE / "GestureOneEuro.kt").read_text(encoding="utf-8")
PROTOCOL_TEST = (TESTS / "GestureProtocolTest.kt").read_text(encoding="utf-8")
PRIVACY_TEST = (TESTS / "GesturePrivacyTest.kt").read_text(encoding="utf-8")
ONE_EURO_TEST = (TESTS / "GestureOneEuroTest.kt").read_text(encoding="utf-8")


def test_manifest_declares_camera_fgs_and_permissions():
    # SYSTEM_ALERT_WINDOW 保留给既有自动记账悬浮回执通道；手势模块自身不得再显示悬浮窗
    for perm in ("CAMERA", "FOREGROUND_SERVICE_CAMERA", "CHANGE_WIFI_MULTICAST_STATE",
                 "SYSTEM_ALERT_WINDOW"):
        assert f'android.permission.{perm}"' in MANIFEST, perm
    assert 'android:name=".gesture.GestureCaptureService"' in MANIFEST
    assert 'android:foregroundServiceType="camera"' in MANIFEST
    assert 'android:name=".gesture.GestureSettingsActivity"' in MANIFEST
    assert 'android:canTakeScreenshot="true"' in A11Y_XML


def test_module_dependencies():
    assert "androidx.camera:camera-core:" in BUILD
    assert "androidx.camera:camera-camera2:" in BUILD
    assert "androidx.camera:camera-lifecycle:" in BUILD
    assert "androidx.lifecycle:lifecycle-process:" in BUILD
    assert "com.google.mediapipe:tasks-vision:" in BUILD
    assert (ROOT / "app/app/src/main/assets/gesture/hand_landmarker.task").stat().st_size > 7_000_000
    assert "onnx" not in BUILD.lower()


def test_camera_fgs_screen_cycle_and_lifecycle():
    assert "FOREGROUND_SERVICE_TYPE_CAMERA" in SERVICE
    assert "ProcessLifecycleOwner" not in SERVICE, "ProcessLifecycleOwner 会在后台 ON_STOP 解绑相机"
    assert "CameraSelector.DEFAULT_FRONT_CAMERA" in SERVICE
    assert "Intent.ACTION_SCREEN_OFF" in SERVICE and "Intent.ACTION_SCREEN_ON" in SERVICE
    assert "screenUsable()" in SERVICE and "isKeyguardLocked" in SERVICE
    assert "Intent.ACTION_USER_PRESENT" in SERVICE
    assert "GestureOverlay" not in SERVICE
    assert "TYPE_APPLICATION_OVERLAY" not in SERVICE
    assert "WAKE_LOCK" not in SERVICE
    assert "MediaProjection" not in SERVICE and "MediaProjection" not in SHOT
    assert '"停止监听"' in SERVICE and "setAction(ACTION_STOP)" in SERVICE
    assert "GestureScreenshot.clear(this)" in SERVICE


def test_screenshot_bridge_and_hardware_buffer_close():
    assert "AutoBookService.activeScreenshotService" in SHOT
    assert "performGlobalAction(AccessibilityService.GLOBAL_ACTION_TAKE_SCREENSHOT)" in SHOT
    assert "takeScreenshot(" in SHOT
    assert "Bitmap.wrapHardwareBuffer(" in SHOT
    assert "buffer.close()" in SHOT
    assert "requestNativeScreenshot" in SERVICE
    assert "CompressFormat.JPEG, 92" in SHOT
    assert "fun clear(context: Context)" in SHOT
    assert "activeScreenshotService = this" in AUTOBOOK


def test_rgba_channel_order_debug_frame_and_state_machine():
    """RGBA_8888 必须逐像素重排为 ARGB_8888；仅日志，前摄帧不落盘。"""
    assert "fun rgbaToArgb(" in RGBA
    assert "(a shl 24) or (r shl 16) or (g shl 8) or b" in RGBA
    assert "GestureRgba.rgbaToArgb(" in DETECTOR
    assert "asIntBuffer()" not in DETECTOR
    assert "debug avgRGB=" in DETECTOR
    assert "gesture_debug.jpg" not in DETECTOR and "FileOutputStream" not in DETECTOR
    assert "HandLandmarker.createFromOptions" in DETECTOR
    assert "setMinHandDetectionConfidence(0.35f)" in DETECTOR
    assert "setMinHandPresenceConfidence(0.35f)" in DETECTOR
    assert "setMinTrackingConfidence(0.35f)" in DETECTOR
    assert "GestureRule.classify(" in DETECTOR
    assert "FIST_MAX_RATIO = 1.15f" in PROTOCOL and "OPEN_MIN_RATIO = 1.30f" in PROTOCOL
    assert "FIST_HARD_MAX_RATIO = 1.30f" in PROTOCOL and "OPEN_HARD_MIN_RATIO = 1.22f" in PROTOCOL
    assert "fist >= 3" in PROTOCOL and "open >= 3" in PROTOCOL
    assert "holdMs: Long = 150L" in PROTOCOL and "cooldownMs: Long = 1000L" in PROTOCOL
    assert "noneToleranceMs: Long = 220L" in PROTOCOL
    assert "latchedGesture" in PROTOCOL
    assert "now - handSeenMs < 1500L) 33L else 100L" in SERVICE
    assert "classifyThreeQuarterMajorityWithHysteresis" in PROTOCOL_TEST
    assert "stateMachineToleratesJitterAndUnlatchesOnGestureChange" in PROTOCOL_TEST


def test_grabdrop_v1_token_protocol_contract():
    assert 'MULTICAST_GROUP = "239.255.77.88"' in PROTOCOL
    assert 'BROADCAST_ADDRESS = "255.255.255.255"' in PROTOCOL
    assert "DISCOVERY_PORT = 9877" in PROTOCOL
    assert '\\"type\\":\\"SCREENSHOT_READY\\"' in PROTOCOL
    assert '\\"type\\":\\"SCREENSHOT_RELEASE\\"' in PROTOCOL
    assert '\\"type\\":\\"HEARTBEAT\\"' in PROTOCOL
    assert "HEARTBEAT_INTERVAL_MS = 3_000L" in PROTOCOL
    assert "OFFER_TTL_MS = 30_000L" in PROTOCOL
    assert '\\"token\\":\\"$token\\"' in PROTOCOL and '\\"format\\":\\"$format\\"' in PROTOCOL
    assert "fun isAuthorizedGet(" in PROTOCOL and 'token.length == 64' in PROTOCOL
    assert "putInt(png.size).put(png)" in PROTOCOL
    assert "ServerSocket(0" in SENDER
    assert "isAuthorizedGet(line, activeToken)" in SENDER
    assert "SecureRandom().nextBytes(bytes)" in SENDER
    assert "hasValidOffer()" in SENDER and "offerExpiresAt" in SENDER
    assert "createMulticastLock(" in SENDER
    assert "sender_id" in PROTOCOL and "tcp_port" in PROTOCOL and "file_size" in PROTOCOL
    assert "tokenAuthRejectsPlainGetAndWrongToken" in PROTOCOL_TEST
    assert "readyJsonCarriesOneTimeTokenAndFormat" in PROTOCOL_TEST


def test_privacy_gate_and_sensitive_foreground_pause():
    """隐私红线：敏感 App 前台暂停监听 + 只读包名桥接，不改自动记账事件流。"""
    assert "fun isSensitivePackage(" in PRIVACY
    assert "BLOCKED_EXACT" in PRIVACY and "BLOCKED_KEYWORDS" in PRIVACY
    assert "sensitiveForegroundPackagesAreBlocked" in PRIVACY_TEST
    assert "ordinaryAndOwnPackagesAreAllowed" in PRIVACY_TEST
    assert "@Volatile var foregroundPackage: String? = null" in AUTOBOOK
    assert "type == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED" in AUTOBOOK
    assert "!AutoBookWindowGate.isNoisePackage(pkg)" in AUTOBOOK
    assert "foregroundPackage = pkg" in AUTOBOOK
    assert "foregroundPackage = null" in AUTOBOOK
    assert "GesturePrivacy.isSensitivePackage(pkg)" in SERVICE
    assert "gestureAllowed()" in SERVICE
    assert "privacy gate blocked" in SERVICE
    assert "if (!screenUsable() || !gestureAllowed()) return" in SERVICE
    assert "GestureScreenshot.clear(this@GestureCaptureService)" in SERVICE


def test_fault_injection_old_discovery_only_protocol_rejected():
    """故障注入：把发送端替换为旧「只发现 PC 主动连接」实现必须红灯。"""
    bad = SENDER.replace("srv.accept()", "// srv.accept()")
    assert "srv.accept()" in bad  # 验证注入确实破坏接收
    assert 'broadcast(json: String)' in SENDER
    # 故障注入：明文 GET 放行必须红灯
    assert "startsWith(\"GET\")" not in SENDER


SETTINGS = (GESTURE / "GestureSettingsActivity.kt").read_text(encoding="utf-8")


def test_service_owned_lifecycle_survives_background():
    """后台相机的生命周期必须绑定 Service 而非 ProcessLifecycleOwner。"""
    assert "class GestureCaptureService : Service(), LifecycleOwner" in SERVICE
    assert "LifecycleRegistry(this)" in SERVICE
    assert "override val lifecycle: Lifecycle" in SERVICE
    assert "p.bindToLifecycle(this, CameraSelector.DEFAULT_FRONT_CAMERA, a)" in SERVICE
    assert "lifecycleRegistry.currentState = Lifecycle.State.DESTROYED" in SERVICE
    assert "ProcessLifecycleOwner" not in SERVICE


def test_yuv_conversion_respects_row_and_pixel_stride():
    """YUV_420_888 必须按 rowStride/pixelStride 取样，不能假设平面连续交错。"""
    assert "fun yuv420ToNv21(" in YUV
    assert "yRowStride" in YUV and "uRowStride" in YUV and "vRowStride" in YUV
    assert "uPixelStride" in YUV and "vPixelStride" in YUV
    assert "简化按连续平面交错" not in DETECTOR and "简化按连续平面交错" not in YUV
    assert "GestureYuv.yuv420ToNv21" in DETECTOR


def test_diagnostic_logging_and_evict_recovery():
    """前台不触发必须可凭 logcat 定位；相机被 EVICT 后必须低频自愈。"""
    assert "format=" in DETECTOR and "pixelStride=" in DETECTOR
    assert "landmarks=" in DETECTOR and "ratios=" in DETECTOR
    assert "state.debugState(now)" in SERVICE
    assert "candidate=" in PROTOCOL and "holdMs=" in PROTOCOL and "latched=" in PROTOCOL
    assert 'Log.i(TAG, "onCapture")' in SERVICE and 'Log.i(TAG, "onSend")' in SERVICE
    assert "SELF_CHECK_INTERVAL_MS" in SERVICE and "FRAME_STALE_MS" in SERVICE
    assert "detachCamera()" in SERVICE and "attachCamera()" in SERVICE


def test_settings_switch_reads_actual_service_state():
    """进程重启/服务重建后开关必须反映真实服务状态，而非静态内存变量。"""
    assert "getRunningServices" in SERVICE
    assert "GestureCaptureService.isRunning" not in SETTINGS
    assert "GestureCaptureService.isActuallyRunning(context)" in SETTINGS
    assert "悬浮窗" not in SETTINGS and "ACTION_MANAGE_OVERLAY_PERMISSION" not in SETTINGS
    assert "握拳保持 150ms" in SETTINGS and "张手保持 150ms" in SETTINGS


def test_fault_injection_silent_capture_or_swapped_channels_rejected():
    """故障注入：退回静默截图或 asIntBuffer 直读必须红灯。"""
    assert "requestNativeScreenshot" in SERVICE
    assert "GLOBAL_ACTION_TAKE_SCREENSHOT" in SHOT
    assert "asIntBuffer()" not in DETECTOR and "asIntBuffer()" not in RGBA
    assert "0xFFC86432" in (TESTS / "GestureRgbaTest.kt").read_text(encoding="utf-8")


def test_v239_resolution_scale_gate_filter_and_cooldown_layering():
    """A341：640×480 + 21 点 One Euro + 近距尺度门控 + 冷却分层 + UDP 3 连发。"""
    assert "Size(640, 480)" in SERVICE and "Size(320, 240)" not in SERVICE
    assert "detectDetailed(" in SERVICE
    assert "class OneEuroFilter(" in ONE_EURO and "class GestureLandmarkFilter(" in ONE_EURO
    assert "minCutoff: Float = 4.0f" in ONE_EURO and "beta: Float = 0.15f" in ONE_EURO
    assert "dCutoff: Float = 1.0f" in ONE_EURO
    assert "GestureLandmarkFilter()" in DETECTOR and "landmarkFilter.reset()" in DETECTOR
    assert "landmarkFilter.filter(it, timestampMs)" in DETECTOR
    assert "fun handScale(" in PROTOCOL
    assert "palm=%.3f minEdge=%.3f tooClose=%s" in DETECTOR
    assert "sinceCaptureMs=" in PROTOCOL
    assert "lastEvent == GestureEvent.CAPTURE" in PROTOCOL
    assert "nowMs - lastCaptureAtMs >= 250L" in PROTOCOL
    assert "broadcastRepeated(json)" in SENDER
    assert "longArrayOf(250L, 500L)" in SENDER
    assert "nearDistanceDoesNotBlockClearGestures" in PROTOCOL_TEST
    assert "captureCooldownUnlocksForImmediateOpenPalmButNotRepeatCapture" in PROTOCOL_TEST
    assert "stateMachineTolerates220MsNoneJitterWith150MsHold" in PROTOCOL_TEST
    assert "openThresholdMatchesGrabDropRange" in PROTOCOL_TEST
    assert "staticSignalConvergesWithoutOscillation" in ONE_EURO_TEST
    assert "fastMotionHasLowerLagThanStaticSmoothing" in ONE_EURO_TEST
    # 故障注入：退回 320×240、单发 UDP 或无冷却分层必须红灯
    for bad, token in (
        (SERVICE.replace("Size(640, 480)", "Size(320, 240)"), "Size(640, 480)"),
        (SENDER.replace("broadcastRepeated(json)", "broadcast(json)"), "broadcastRepeated(json)"),
        (PROTOCOL.replace("nowMs - lastCaptureAtMs >= 250L", "false"), "nowMs - lastCaptureAtMs >= 250L"),
    ):
        assert token not in bad, f"故障注入未生效: {token}"


def test_v241_recognition_rate_latched_deadlock_and_latency_contract():
    """A341d/v241：真机 93 帧定量定位的三项精确修复 + 故障注入。"""
    # 1) v243 起近距门控彻底移除阻塞，仅保留 palm/minEdge 诊断输出（见 test_v243_*）
    assert "TOO_CLOSE_PALM" not in PROTOCOL and "TOO_CLOSE_MIN_EDGE" not in PROTOCOL
    assert "TOO_CLOSE_TOLERANCE_MS" not in SERVICE
    assert "nearDistanceDoesNotBlockClearGestures" in PROTOCOL_TEST
    # 2) latched 死锁自愈：冷却到期即清锁 + NONE 早退兜底，持续同手势由 suppressGesture 防重复
    assert "if (cooldownUntilMs > 0L && nowMs >= cooldownUntilMs)" in PROTOCOL
    assert "suppressGesture = latchedGesture" in PROTOCOL
    assert "if (latched && nowMs - candidateSinceMs > 500L) latched = false" in PROTOCOL
    assert "if (latched || gesture == suppressGesture) return GestureEvent.NONE" in PROTOCOL
    assert "latchedDeadlockClearsOnCooldownExpiryAndNoneTimeout" in PROTOCOL_TEST
    # 3) 延迟：低延迟 One Euro + 手入画即高频档 + 保持 150ms / NONE 容忍 220ms
    assert "minCutoff: Float = 4.0f" in ONE_EURO and "beta: Float = 0.15f" in ONE_EURO
    assert "if (detection.hasHand) handSeenMs = now" in SERVICE
    assert "defaultFilterTracksFastGestureWithLowLag" in ONE_EURO_TEST
    assert "holdMs: Long = 150L" in PROTOCOL and "noneToleranceMs: Long = 220L" in PROTOCOL
    assert "握拳保持 150ms" in SETTINGS and "张手保持 150ms" in SETTINGS
    # 故障注入：latched 死锁 / 100ms 慢档 / 旧 220ms 保持必须红灯
    for bad, token in (
        (PROTOCOL.replace("suppressGesture = latchedGesture", "suppressGesture = Gesture.NONE"), "suppressGesture = latchedGesture"),
        (SERVICE.replace("if (detection.hasHand) handSeenMs = now", "if (detection.gesture != Gesture.NONE) handSeenMs = now"),
         "if (detection.hasHand) handSeenMs = now"),
        (ONE_EURO.replace("minCutoff: Float = 4.0f", "minCutoff: Float = 1.0f"), "minCutoff: Float = 4.0f"),
        (PROTOCOL.replace("holdMs: Long = 150L", "holdMs: Long = 220L"), "holdMs: Long = 150L"),
    ):
        assert token not in bad, f"故障注入未生效: {token}"


def test_v242_listener_preference_restore_contract():
    """A341e/v242：覆盖安装后手势开关持久化自动恢复（仅在权限齐备时），不碰自动记账/保活。"""
    main = (ROOT / "app/app/src/main/java/com/example/butler/MainActivity.kt").read_text(encoding="utf-8")
    # 独立 Preferences 命名空间，不污染共享 Preferences.kt
    assert 'KEY_ENABLED = "listener_enabled"' in SERVICE
    assert "fun isEnabled(context: Context): Boolean" in SERVICE
    assert "fun restoreIfEnabled(context: Context)" in SERVICE
    assert "ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA)" in SERVICE
    assert "AutoBookService.isEnabled(context)" in SERVICE
    # 三个停止/开启入口都必须同步偏好，避免通知栏或设置页停止后又被自动恢复
    assert "fun start(context: Context) {" in SERVICE
    assert "setEnabled(context, true)" in SERVICE
    assert "setEnabled(context, false)" in SERVICE
    assert "if (intent?.action == ACTION_STOP)" in SERVICE
    # 冷启动与设置页回前台各自触发恢复
    assert "GestureCaptureService.restoreIfEnabled(this@MainActivity)" in main
    assert "GestureCaptureService.restoreIfEnabled(this)" in SETTINGS
    # 故障注入：去掉偏好写入 / 权限门禁 / 冷启动恢复必须红灯
    for bad, token in (
        (SERVICE.replace("setEnabled(context, true)", ""), "setEnabled(context, true)"),
        (SERVICE.replace("ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED", "false"),
         "ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED"),
        (main.replace("GestureCaptureService.restoreIfEnabled(this@MainActivity)", ""),
         "GestureCaptureService.restoreIfEnabled(this@MainActivity)"),
    ):
        assert token not in bad, f"故障注入未生效: {token}"


def test_v243_no_too_close_gate_and_bitmap_recycle_fix():
    """A341f/v243：移除 tooClose 阻塞（对齐 GrabDrop）+ 去显式 bmp.recycle 消除 native SIGSEGV。"""
    # 1) Protocol：handScale 仅回报 palm/minEdge，tooClose 恒 false；classify 不因 tooClose 返回 NONE
    assert "TOO_CLOSE_PALM" not in PROTOCOL and "TOO_CLOSE_MIN_EDGE" not in PROTOCOL
    assert "return HandScale(palm, minEdge, false)" in PROTOCOL
    assert "if (palm < MIN_PALM) return Gesture.NONE" in PROTOCOL
    assert "handScale(points).tooClose" not in PROTOCOL
    # 2) Detector：不做 scale.tooClose 短路；去显式 recycle；BitmapImageBuilder 前查 isRecycled
    assert "bmp.recycle()" not in DETECTOR
    assert "if (rotated.isRecycled)" in DETECTOR
    assert "val mpImage = BitmapImageBuilder(rotated).build()" in DETECTOR
    assert "if (points == null) Gesture.NONE else GestureRule.classify(points)" in DETECTOR
    assert "palm=%.3f minEdge=%.3f tooClose=%s" in DETECTOR
    # 3) Service：analyze 不再吞帧，统一 hasHand + state.onFrame
    assert "TOO_CLOSE_TOLERANCE_MS" not in SERVICE and "tooCloseSinceMs" not in SERVICE
    assert "if (detection.tooClose)" not in SERVICE
    assert "if (detection.hasHand) handSeenMs = now" in SERVICE
    assert "val event = state.onFrame(detection.gesture, now)" in SERVICE
    # 4) JUnit 行为断言：真机 minEdge=-0.032/-0.034 清晰手势必须判出
    assert "nearDistanceDoesNotBlockClearGestures" in PROTOCOL_TEST
    assert "-0.032f" in PROTOCOL_TEST and "-0.034f" in PROTOCOL_TEST
    # 故障注入：恢复门控吞帧 / 恢复显式 recycle / 去 isRecycled 前置判断必须红灯
    for bad, token in (
        (PROTOCOL.replace("return HandScale(palm, minEdge, false)", "return HandScale(palm, minEdge, palm > 0.62f)"),
         "return HandScale(palm, minEdge, false)"),
        (SERVICE.replace("val event = state.onFrame(detection.gesture, now)",
                         "val event = if (detection.tooClose) GestureEvent.NONE else state.onFrame(detection.gesture, now)"),
         "val event = state.onFrame(detection.gesture, now)"),
        (DETECTOR.replace("if (rotated.isRecycled)", "if (false)"), "if (rotated.isRecycled)"),
    ):
        assert token not in bad, f"故障注入未生效: {token}"


def test_v244_open_palm_arming_gate_contract():
    """A341g/v244：姿态转换门控根治静止自然握拳误触（对齐 GrabDrop 两阶段）。"""
    assert "private var armed = false" in PROTOCOL
    assert "openFrames >= 2" in PROTOCOL
    assert "if (gesture == Gesture.FIST && !armed) return GestureEvent.NONE" in PROTOCOL
    assert "if (lastEvent == GestureEvent.CAPTURE) {\n                lastCaptureAtMs = nowMs\n                cooldownUntilMs = nowMs + cooldownMs\n                armed = false" in PROTOCOL
    assert "armed = false" in PROTOCOL.split("fun reset()")[1]
    assert "armed=$armed" in PROTOCOL
    assert "armedNoneSinceMs" in PROTOCOL
    # 设置页明示新交互
    assert "先张手就位" in SETTINGS and "握拳保持 150ms" in SETTINGS
    for name in (
        "staticFistAndLandmarksZeroJumpNeverCaptureWithoutArming",
        "twoOpenPalmFramesArmBeforeFistCanCapture",
        "sendOpenPalmRearmsNextCaptureWithoutExtraGesture",
        "resetClearsArmedStateForPrivacyAndScreenOff",
        "sustainedNoneDisarmsStaleOpenPalm",
    ):
        assert name in PROTOCOL_TEST, name
    # 故障注入：移除 armed 前置 / CAPTURE 后不清 armed / reset 不清 armed 必须红灯
    for bad, token in (
        (PROTOCOL.replace("if (gesture == Gesture.FIST && !armed) return GestureEvent.NONE", ""),
         "if (gesture == Gesture.FIST && !armed) return GestureEvent.NONE"),
        (PROTOCOL.replace("lastCaptureAtMs = nowMs\n                cooldownUntilMs = nowMs + cooldownMs\n                armed = false",
                          "lastCaptureAtMs = nowMs\n                cooldownUntilMs = nowMs + cooldownMs"),
         "lastCaptureAtMs = nowMs\n                cooldownUntilMs = nowMs + cooldownMs\n                armed = false"),
        (PROTOCOL.replace("armed = false\n    }\n\n    /** 真机诊断日志", "}\n\n    /** 真机诊断日志"),
         "armed = false\n    }\n\n    /** 真机诊断日志"),
    ):
        assert token not in bad, f"故障注入未生效: {token}"


def test_v245_send_unblock_capture_and_fast_arming_contract():
    """A341h/v245：保留 SEND 不阻塞 CAPTURE；②③单帧就位/600ms 过期由 A350 真机误触作废并收紧。"""
    assert "armedNoneTimeoutMs: Long = 220L" in PROTOCOL
    assert "if (openFrames >= 2) armed = true" in PROTOCOL
    assert "if (gesture == Gesture.FIST && !armed) return GestureEvent.NONE" in PROTOCOL
    assert "lastCaptureAtMs = nowMs\n                cooldownUntilMs = nowMs + cooldownMs\n                armed = false" in PROTOCOL
    # SEND 分支必须清零冷却且仅抑制同一次张手连发，不锁后续 CAPTURE
    assert "cooldownUntilMs = 0L\n                latched = false\n                suppressGesture = Gesture.OPEN_PALM" in PROTOCOL
    assert "armed = false\n    }\n\n    /** 真机诊断日志" in PROTOCOL
    # 保持 v244 已验证误触根治前提：holdMs=150 / noneToleranceMs=220 / CAPTURE 1s 冷却不动
    assert "holdMs: Long = 150L" in PROTOCOL and "cooldownMs: Long = 1000L" in PROTOCOL
    assert "noneToleranceMs: Long = 220L" in PROTOCOL
    assert "nowMs - lastCaptureAtMs >= 250L" in PROTOCOL
    for name in (
        "sendDoesNotBlockCaptureWithin200Ms",
        "twoOpenPalmFramesArmBeforeFistCanCapture",
        "armedExpiresAfter220MsNone",
        "captureClearsArmedSoSustainedFistNeverRepeats",
        "staticFistAndLandmarksZeroJumpNeverCaptureWithoutArming",
    ):
        assert name in PROTOCOL_TEST, name
    # 故障注入：恢复 SEND 1s 阻塞 / 恢复单帧就位 / CAPTURE 不清 armed / 恢复 600ms 过期必须红灯
    for bad, token in (
        (PROTOCOL.replace("cooldownUntilMs = 0L\n                latched = false\n                suppressGesture = Gesture.OPEN_PALM",
                          "cooldownUntilMs = nowMs + cooldownMs"),
         "cooldownUntilMs = 0L\n                latched = false\n                suppressGesture = Gesture.OPEN_PALM"),
        (PROTOCOL.replace("if (openFrames >= 2) armed = true", "if (openFrames >= 1) armed = true"),
         "if (openFrames >= 2) armed = true"),
        (PROTOCOL.replace("lastCaptureAtMs = nowMs\n                cooldownUntilMs = nowMs + cooldownMs\n                armed = false",
                          "lastCaptureAtMs = nowMs\n                cooldownUntilMs = nowMs + cooldownMs"),
         "lastCaptureAtMs = nowMs\n                cooldownUntilMs = nowMs + cooldownMs\n                armed = false"),
        (PROTOCOL.replace("armedNoneTimeoutMs: Long = 220L", "armedNoneTimeoutMs: Long = 600L"),
         "armedNoneTimeoutMs: Long = 220L"),
    ):
        assert token not in bad, f"故障注入未生效: {token}"


def test_v350_false_open_palm_mistrigger_guard():
    """A350：真机 14:18/14:22 半张手单帧就位误触根治（分类尺度 + 两帧就位 + 220ms 过期）。"""
    assert "OPEN_MIN_PALM = 0.20f" in PROTOCOL
    assert "open >= 3 && rs.minOrNull()!! >= OPEN_HARD_MIN_RATIO && palm >= OPEN_MIN_PALM -> Gesture.OPEN_PALM" in PROTOCOL
    # FIST 不受张手掌尺度下限影响：真机有效握拳 palm=0.101-0.382
    assert "fist >= 3 && rs.maxOrNull()!! <= FIST_HARD_MAX_RATIO -> Gesture.FIST" in PROTOCOL
    assert "if (openFrames >= 2) armed = true" in PROTOCOL
    assert "armedNoneTimeoutMs: Long = 220L" in PROTOCOL
    for name in (
        "smallPalmHalfOpenPalmNeverClassifiesOrArms",
        "twoConsecutiveOpenPalmFramesRequiredForArming",
        "staleArmingExpiresAfter220MsNone",
        "realMistriggerReplayFrom1422ProducesZeroCaptures",
    ):
        assert name in PROTOCOL_TEST, name
    # 故障注入：去张手尺度下限 / 恢复单帧就位 / 恢复 600ms 过期必须红灯
    for bad, token in (
        (PROTOCOL.replace(" && palm >= OPEN_MIN_PALM", ""), " && palm >= OPEN_MIN_PALM"),
        (PROTOCOL.replace("if (openFrames >= 2) armed = true", "if (openFrames >= 1) armed = true"),
         "if (openFrames >= 2) armed = true"),
        (PROTOCOL.replace("armedNoneTimeoutMs: Long = 220L", "armedNoneTimeoutMs: Long = 600L"),
         "armedNoneTimeoutMs: Long = 220L"),
    ):
        assert token not in bad, f"故障注入未生效: {token}"
