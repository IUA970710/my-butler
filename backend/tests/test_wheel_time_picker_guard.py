import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
# -*- coding: utf-8 -*-
"""守卫 A230：APP 时间设置从手动输入改为 iOS 式滚轮（时/分两列）。

用户 2026-12-13 拍板：所有时间设置统一改滚轮（成熟交互），全网选型后因
版本代差（官方 TimeScroll=1.5.0-alpha / darkokoa v1.5.0 用 Kotlin2.4）不适用，
改为自研——零新依赖 / 零 BOM 升级 / 零 desugaring / minSdk24 不用 java.time。

本守卫锁死四条链路：
  ①两处接入（云端执行时间 + 本地提醒时间）都走 WheelTimePicker，不再手动输入；
  ②HH:mm 契约不破（twoDigits 补零 → parseSlot/cronForSlot 保持原样）；
  ③零依赖膨胀（build.gradle 无 wheel 库 / BOM 未升 / 无 desugaring / 无 java.time）；
  ④无障碍 + 深色对比度（社区库普遍缺，这是自研必须补的）。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui"
DATA = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "data"
TESTS = ROOT / "app" / "app" / "src" / "test" / "java" / "com" / "example" / "butler" / "ui"


def _read(p: Path) -> str:
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def test_wheel_component_exists_with_two_columns_and_wrap():
    """通用滚轮组件存在，时/分两列 + wrap 边界 + 严格补零。"""
    wheel = _read(UI / "WheelTimePicker.kt")
    assert "@Composable" in wheel and "fun WheelTimePicker(" in wheel, "缺通用滚轮组件"
    assert 'label = "时"' in wheel and 'count = 24' in wheel, "小时列缺失或范围非 0..23"
    assert 'label = "分"' in wheel and 'count = 60' in wheel, "分钟列缺失或范围非 0..59"
    # wrap 边界（23 上翻到 0），与成熟 wheel picker 一致，避免滚到边界卡死
    assert "% count + count) % count" in wheel, "滚轮边界未 wrap"


def test_both_time_settings_use_wheel_not_textfield():
    """两处时间设置都改滚轮：云端执行时间 + 本地提醒时间。"""
    cloud = _read(UI / "ScreensCloud.kt")
    assert "WheelTimePicker(" in cloud, "云端任务执行时间未改滚轮"
    assert 'label = { Text("执行时间 HH:mm") }' not in cloud, "云端仍在用手动文本框输入时间"
    # 滚轮回调仍拼回严格 HH:mm 字符串，保存分支不变
    # A379 解耦：HH:mm 拼回上提到 CloudTaskEditorController.updateSlot。
    assert "onTimeChange = { h, m -> editor.updateSlot(h, m) }" in cloud, "滚轮回调未接入控制器"
    cloud += _app_src_mod.read('presentation/cloud/CloudTaskEditorController.kt')
    assert 'slot = "${twoDigits(hour)}:${twoDigits(minute)}"' in cloud, "滚轮值未拼回 HH:mm"

    local = _read(UI / "Screens.kt")
    assert "WheelTimePicker(" in local, "本地提醒时间未改滚轮"
    assert 'label = { Text("时") }' not in local and 'label = { Text("分") }' not in local, \
        "本地提醒仍在用手动文本框输入时/分"
    assert "hour = twoDigits(h); minute = twoDigits(m)" in local, \
        "本地提醒滚轮值未补零回写"


def test_hhmm_contract_unchanged():
    """twoDigits 严格两位补零；parseSlot/cronForSlot 契约保持原样。"""
    wheel = _read(UI / "WheelTimePicker.kt")
    assert '"%02d"' in wheel, "twoDigits 未用 %02d 补零"
    store = _read(DATA / "CloudTaskStore.kt")
    assert "fun parseSlot(" in store and "fun cronForSlot(" in store, \
        "HH:mm 解析/转 cron 契约被破坏"
    assert "0..23" in store and "0..59" in store, "小时/分钟范围校验被破坏"


def test_zero_new_dependency_no_desugaring():
    """零新依赖 / 零 BOM 升级 / 零 desugaring / minSdk24 不用 java.time。"""
    gradle = _read(ROOT / "app" / "app" / "build.gradle.kts")
    assert 'compose-bom:2024.09.02' in gradle, "Compose BOM 被升级（版本链风险）"
    assert "datetime-wheel-picker" not in gradle and "wheel-picker" not in gradle, \
        "引入了第三方滚轮库"
    assert "coreLibraryDesugaringEnabled" not in gradle and "desugar_jdk_libs" not in gradle, \
        "启用了 desugaring（APK +1~3MB、冷启动变慢）"
    assert "minSdk = 24" in gradle, "minSdk 被改动"
    wheel = _read(UI / "WheelTimePicker.kt")
    imports = [ln.strip() for ln in wheel.splitlines() if ln.strip().startswith("import ")]
    assert not any("java.time" in ln for ln in imports), "滚轮组件 import 了 java.time，minSdk24 会崩"


def test_accessibility_and_dark_contrast():
    """无障碍语义（TalkBack）+ 深色对比度：社区库普遍缺，自研必须补。"""
    wheel = _read(UI / "WheelTimePicker.kt")
    assert "contentDescription" in wheel and "stateDescription" in wheel, \
        "缺 TalkBack 列名/当前值语义"
    assert "customActions" in wheel and "CustomAccessibilityAction" in wheel, \
        "缺上/下一项无障碍操作（TalkBack 用户无法调时间）"
    assert "clearAndSetSemantics" in wheel, "未清除逐行散字语义"
    assert "cs.onSurface" in wheel, "选中行未用高对比主文字色"
    assert "cs.surfaceVariant" in wheel, "选中带未用主题色（深色主题跟随）"


def test_snapshot_baseline_recorded():
    """滚轮预览由真实代码渲染，基线入库（内部验证用，不作为交付预览）。"""
    src = _read(TESTS / "HomeCardSnapshotTest.kt")
    assert "wheelTimePicker_renderedFromRealCode" in src, "缺滚轮快照测试"
    assert "WheelTimePicker_dark.png" in src, "缺滚轮快照输出"


def test_a231_damped_pager_scroll():
    """A231：手写步进器改 VerticalPager 阻尼滚动；零新依赖仍成立。"""
    wheel = _read(UI / "WheelTimePicker.kt")
    assert "VerticalPager(" in wheel, "滚轮未改 Pager，仍是手写跳格"
    imports = [ln.strip() for ln in wheel.splitlines() if ln.strip().startswith("import ")]
    assert not any("detectVerticalDragGestures" in ln for ln in imports), \
        "仍在用无惯性的手写拖动步进"
    assert "PagerDefaults.flingBehavior(" in wheel, "缺 Pager 吸附/惯性配置"
    assert "exponentialDecay" in wheel and "frictionMultiplier" in wheel, "缺阻尼衰减参数"
    assert "snapPositionalThreshold" in wheel, "缺松手阈值（灵敏度）"
    assert "DampingRatioNoBouncy" in wheel, "吸附仍会回弹，不是系统闹钟手感"
    assert "PagerSnapDistance.atMost" in wheel, "缺单次最多甩动格数限制"
    assert "isScrollInProgress" in wheel and "snapshotFlow" in wheel, \
        "未做「停止后才提交 + 逐格反馈」"


def test_a231_haptic_and_sound_follow_system():
    """A231：逐格轻震 + tick 音，默认跟随系统开关，测试环境不发声。"""
    wheel = _read(UI / "WheelTimePicker.kt")
    assert "performHapticFeedback" in wheel, "缺逐格震动"
    assert "SEGMENT_FREQUENT_TICK" in wheel and "HapticFeedbackConstantsCompat.CLOCK_TICK" in wheel, \
        "未同时覆盖 API34 细颗粒触觉与低版本回退"
    assert "ACCESSIBILITY_ENABLED" in wheel, "TalkBack 下未跳过震动"
    assert "SoundPool" in wheel and "USAGE_ASSISTANCE_SONIFICATION" in wheel, \
        "tick 音未用正确音频用途（Android 8+ 会静音）"
    assert "SOUND_EFFECTS_ENABLED" in wheel, "tick 音未跟随系统触摸音开关"
    assert "robolectric" in wheel, "快照测试环境未屏蔽音频"
    assert "55L" in wheel, "逐格反馈缺节流，快速滑动会连续嗡鸣"

    raw = ROOT / "app" / "app" / "src" / "main" / "res" / "raw" / "wheel_tick.wav"
    assert raw.exists() and 0 < raw.stat().st_size < 100_000, "tick 音资源缺失或过大"
    gradle = _read(ROOT / "app" / "app" / "build.gradle.kts")
    assert "compose-bom:2024.09.02" in gradle, "A231 不得借机升级 BOM"
