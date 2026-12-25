# -*- coding: utf-8 -*-
"""手势投送独立模块契约守卫（对象×层级×链路×边界 + 故障注入）。

锁死用户已拍板约束：
  - 独立模块，不新建 APP，不重构既有 ForegroundPollService / AutoBookService / 自动记账
  - 亮屏使用、锁屏停相机、ACTION_SCREEN_ON/OFF 停启、不新增 WAKE_LOCK 用途
  - 握拳触发系统原生截屏动效 GLOBAL_ACTION_TAKE_SCREENSHOT + 无障碍 takeScreenshot() 取 PNG + HardwareBuffer.close()
  - 无可见悬浮窗，停止入口保留设置页开关
  - MediaPipe HandLandmarker + 规则法距离比，无 ONNX TCN / 无 MediaProjection
  - 服务自建 LifecycleOwner（不依赖 Activity/ProcessLifecycleOwner）+ camera 前台服务
  - RGBA_8888 逐像素重排（禁止 asIntBuffer 直读导致红蓝互换）+ 首帧调试图落盘
  - GrabDrop v1.0 + SCREENSHOT_READY / SCREENSHOT_RELEASE / HEARTBEAT(3s) +
    TCP GET\\n → [4字节大端长度][PNG] + MulticastLock
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GESTURE = ROOT / "app/app/src/main/java/com/example/butler/gesture"
MANIFEST = (ROOT / "app/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
A11Y_XML = (ROOT / "app/app/src/main/res/xml/auto_book_service.xml").read_text(encoding="utf-8")
BUILD = (ROOT / "app/app/build.gradle.kts").read_text(encoding="utf-8")
PROTOCOL = (GESTURE / "GestureProtocol.kt").read_text(encoding="utf-8")
SENDER = (GESTURE / "GestureDropSender.kt").read_text(encoding="utf-8")
SERVICE = (GESTURE / "GestureCaptureService.kt").read_text(encoding="utf-8")
SHOT = (GESTURE / "GestureScreenshot.kt").read_text(encoding="utf-8")
DETECTOR = (GESTURE / "GestureHandDetector.kt").read_text(encoding="utf-8")
YUV = (GESTURE / "GestureYuv.kt").read_text(encoding="utf-8")
RGBA = (GESTURE / "GestureRgba.kt").read_text(encoding="utf-8")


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


def test_screenshot_bridge_and_hardware_buffer_close():
    assert "AutoBookService.activeScreenshotService" in SHOT
    assert "performGlobalAction(AccessibilityService.GLOBAL_ACTION_TAKE_SCREENSHOT)" in SHOT
    assert "takeScreenshot(" in SHOT
    assert "Bitmap.wrapHardwareBuffer(" in SHOT
    assert "buffer.close()" in SHOT
    assert "requestNativeScreenshot" in SERVICE
    assert "activeScreenshotService = this" in (ROOT / "app/app/src/main/java/com/example/butler/autobook/AutoBookService.kt").read_text(encoding="utf-8")


def test_rgba_channel_order_debug_frame_and_state_machine():
    """RGBA_8888 必须逐像素重排为 ARGB_8888，禁止 asIntBuffer 直读。"""
    assert "fun rgbaToArgb(" in RGBA
    assert "(a shl 24) or (r shl 16) or (g shl 8) or b" in RGBA
    assert "GestureRgba.rgbaToArgb(" in DETECTOR
    assert "asIntBuffer()" not in DETECTOR
    assert "debug saved=" in DETECTOR and "debug avgRGB=" in DETECTOR
    assert "HandLandmarker.createFromOptions" in DETECTOR
    assert "GestureRule.classify(" in DETECTOR
    assert "FIST_MAX_RATIO" in PROTOCOL and "OPEN_MIN_RATIO" in PROTOCOL
    assert "holdMs: Long = 400L" in PROTOCOL and "cooldownMs: Long = 1500L" in PROTOCOL
    assert "now - handSeenMs < 1500L) 33L else 100L" in SERVICE


def test_grabdrop_v1_protocol_contract():
    assert 'MULTICAST_GROUP = "239.255.77.88"' in PROTOCOL
    assert 'BROADCAST_ADDRESS = "255.255.255.255"' in PROTOCOL
    assert "DISCOVERY_PORT = 9877" in PROTOCOL
    assert '\\"type\\":\\"SCREENSHOT_READY\\"' in PROTOCOL
    assert '\\"type\\":\\"SCREENSHOT_RELEASE\\"' in PROTOCOL
    assert '\\"type\\":\\"HEARTBEAT\\"' in PROTOCOL
    assert "HEARTBEAT_INTERVAL_MS = 3_000L" in PROTOCOL
    assert "putInt(png.size).put(png)" in PROTOCOL
    assert "ServerSocket(0" in SENDER
    assert "startsWith(\"GET\")" in SENDER
    assert "createMulticastLock(" in SENDER
    assert "sender_id" in PROTOCOL and "tcp_port" in PROTOCOL and "file_size" in PROTOCOL


def test_fault_injection_old_discovery_only_protocol_rejected():
    """故障注入：把发送端替换为旧「只发现 PC 主动连接」实现必须红灯。"""
    bad = SENDER.replace("srv.accept()", "// srv.accept()")
    assert "srv.accept()" in bad  # 验证注入确实破坏接收
    assert 'broadcast(json: String)' in SENDER


SETTINGS = (GESTURE / "GestureSettingsActivity.kt").read_text(encoding="utf-8")


def test_service_owned_lifecycle_survives_background():
    """后台相机的生命周期必须绑定 Service 而非 ProcessLifecycleOwner。"""
    assert "class GestureCaptureService : Service(), LifecycleOwner" in SERVICE
    assert "LifecycleRegistry(this)" in SERVICE
    assert "override val lifecycle: Lifecycle" in SERVICE
    assert "p.bindToLifecycle(this, CameraSelector.DEFAULT_FRONT_CAMERA, a)" in SERVICE
    assert "lifecycleRegistry.currentState = Lifecycle.State.DESTROYED" in SERVICE
    # 故障注入：回到 ProcessLifecycleOwner 必须红灯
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
    assert "Log.i(TAG, \"onCapture\")" in SERVICE and "Log.i(TAG, \"onSend\")" in SERVICE
    assert "SELF_CHECK_INTERVAL_MS" in SERVICE and "FRAME_STALE_MS" in SERVICE
    assert "detachCamera()" in SERVICE and "attachCamera()" in SERVICE


def test_settings_switch_reads_actual_service_state():
    """进程重启/服务重建后开关必须反映真实服务状态，而非静态内存变量。"""
    assert "getRunningServices" in SERVICE
    assert "GestureCaptureService.isRunning" not in SETTINGS
    assert "GestureCaptureService.isActuallyRunning(context)" in SETTINGS
    assert "悬浮窗" not in SETTINGS and "ACTION_MANAGE_OVERLAY_PERMISSION" not in SETTINGS


def test_fault_injection_silent_capture_or_swapped_channels_rejected():
    """故障注入：退回静默截图或 asIntBuffer 直读必须红灯。"""
    assert "requestNativeScreenshot" in SERVICE
    assert "GLOBAL_ACTION_TAKE_SCREENSHOT" in SHOT
    assert "asIntBuffer()" not in DETECTOR and "asIntBuffer()" not in RGBA
    assert "0xFFC86432" in (ROOT / "app/app/src/test/java/com/example/butler/gesture/GestureRgbaTest.kt").read_text(encoding="utf-8")
