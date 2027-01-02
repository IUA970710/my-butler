import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
# -*- coding: utf-8 -*-
"""守卫 A232（第一批高级交互）：分层触觉 + 统一状态视图 + 列表动画 + 减少动效。

用户 2026-12-13「测试通过了，我很满意。帮看看还有哪些类似的高级交互方式…
让衡序APP整体用起来不简陋，更想一个成熟的好用的APP。做一个整体调研，
评估难度和风险」，随后「按你的建议路线来即可」。路线第一批（低风险、可一次出包）：
  Haptics 封装 + AppStateView + 列表 animateItem + Reduced Motion。

本守卫锁死：
  ①Haptics 分层语义（confirm/reject/toggle/impact）+ 遵循系统开关 + TalkBack 跳过 +
    Robolectric no-op，且不动 A231 滚轮逐格通道；
  ②AppStateView 存在并接入 2 处空/错误态，不替换首页 EmptyHint；
  ③两个已有 key 的 LazyColumn 走 animateItem（增删过渡不闪跳）；
  ④Reduced Motion 不自定义注入覆盖 Compose 默认（默认已读系统 ANIMATOR_DURATION_SCALE）；
  ⑤MainActivity ≤650 行门禁不破（A228 事故）、零新依赖 / BOM 未升。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
UI = APP / "ui"


def _read(p: Path) -> str:
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def test_haptics_layered_semantics_and_system_respect():
    """Haptics 四类语义齐全，遵循系统触摸反馈/TalkBack/Robolectric。"""
    h = _read(UI / "Haptics.kt")
    assert "fun confirm()" in h and "fun reject()" in h, "缺成功/失败反馈"
    assert "fun toggle(on: Boolean)" in h and "fun impact()" in h, "缺开关/轻触反馈"
    assert "HapticFeedbackConstantsCompat.CONFIRM" in h and "HapticFeedbackConstantsCompat.REJECT" in h, \
        "语义常量未用 AndroidX Compat（低版本无降级）"
    assert "HapticFeedbackConstantsCompat.TOGGLE_ON" in h and "HapticFeedbackConstantsCompat.TOGGLE_OFF" in h, \
        "开关未区分 on/off"
    assert "ACCESSIBILITY_ENABLED" in h, "TalkBack 下未跳过震动"
    assert "performHapticFeedback(kind, 0)" in h, "flags 非 0，未完全遵循系统开关"
    assert 'Build.FINGERPRINT != "robolectric"' in h, "快照测试环境未 no-op"


def test_haptics_wired_to_component_layer_not_main_activity():
    """反馈接在组件层（卡片/编辑页），不给 MainActivity 净增行。"""
    card = _read(UI / "CardActions.kt")
    assert "rememberHaptics()" in card and "haptics.impact()" in card and "haptics.reject()" in card, \
        "卡片编辑/删除按钮缺分层反馈"
    home = _read(UI / "ScreensHome.kt")
    assert "haptics.toggle(" in home, "本地任务开关缺 toggle 反馈"
    screens = _read(UI / "Screens.kt")
    assert "haptics.confirm()" in screens and "haptics.reject()" in screens, \
        "本地任务保存成功/失败缺反馈"
    cloud = _read(UI / "ScreensCloud.kt")
    assert "haptics.confirm()" in cloud and "haptics.reject()" in cloud, \
        "云端任务保存成功/失败缺反馈"
    main = _read(ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "MainActivity.kt")
    assert "haptics" not in main, "Haptics 不应接进 MainActivity（650 行硬门禁）"


def test_app_state_view_exists_and_wired():
    """统一状态视图存在并接入 2 处，首页 EmptyHint 不被替换。"""
    av = _read(UI / "AppStateView.kt")
    assert "@Composable" in av and "fun AppStateView(" in av, "缺统一状态视图组件"
    for kw in ("glyph", "title", "reason", "actionText", "onAction", "secondaryText"):
        assert kw in av, f"AppStateView 缺参数 {kw}"
    assert "cs.surface" in av and "cs.onSurface" in av and "cs.outline" in av, \
        "状态视图未跟随主题配色（深色对比）"
    assert "AppChrome.MIN_HIT_DP" in av, "主/次操作热区未达 48dp"

    cloud = _read(UI / "ScreensCloud.kt")
    assert "AppStateView(" in cloud and "云端暂无任务" in cloud, "云端空任务未接入状态视图"
    results = _read(UI / "ScreensResults.kt")
    assert "AppStateView(" in results and "暂无执行记录" in results, "执行动态空态未接入状态视图"
    home = _read(UI / "ScreensHome.kt")
    assert "internal fun EmptyHint(" in home, "首页 EmptyHint 不应被替换（A232 范围边界）"


def test_lazy_lists_use_animate_item_with_stable_keys():
    """两个列表都用稳定 key + animateItem 做增删过渡。"""
    cloud = _read(UI / "ScreensCloud.kt")
    assert "items(tasks, key = { it.id })" in cloud and "Modifier.animateItem()" in cloud, \
        "云端任务列表缺稳定 key/animateItem"
    results = _read(UI / "ScreensResults.kt")
    assert "items(notices, key = { it.id })" in results and "Modifier.animateItem()" in results, \
        "执行动态列表缺稳定 key/animateItem"


def test_reduced_motion_uses_compose_default_not_custom_injection():
    """减少动效：Compose 1.7.2 默认 MotionDurationScaleImpl 已读系统设置，不覆盖。"""
    # 不自定义注入 LocalMotionDurationScale（会覆盖系统默认值，反而破坏用户系统偏好）
    all_ui = "\n".join(_read(p) for p in UI.glob("*.kt"))
    assert "LocalMotionDurationScale provides" not in all_ui, \
        "不应覆盖 Compose 默认动画时长（系统「减少动效」会失效）"
    # BOM 未升 → 仍是 1.7.2，默认实现读取 ANIMATOR_DURATION_SCALE 成立
    gradle = _read(ROOT / "app" / "app" / "build.gradle.kts")
    assert 'compose-bom:2024.09.02' in gradle, "BOM 被升级，Reduced Motion 默认行为需重新评估"


def test_line_budget_and_zero_new_dependency():
    """MainActivity 650 行门禁不破；零新依赖 / 无 desugaring / minSdk 未动。"""
    main = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "MainActivity.kt").read_text(encoding="utf-8")
    assert len(main.splitlines()) <= 650, "MainActivity 超 650 行门禁"
    gradle = _read(ROOT / "app" / "app" / "build.gradle.kts")
    assert 'compose-bom:2024.09.02' in gradle, "BOM 被升级"
    assert "coreLibraryDesugaringEnabled" not in gradle and "desugar_jdk_libs" not in gradle, \
        "启用了 desugaring"
    assert "minSdk = 24" in gradle, "minSdk 被改动"
