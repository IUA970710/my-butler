"""UI 重构第一批（动效词表+粉尘消散+撤销条）守卫。

范围：app/app/src/main/java/com/example/butler/ui/ 下 Motion.kt / Dust.kt / UndoBar.kt
与接线点（ScreensHome / ScreensCategory / AppChrome / CardActions / MainActivity）。
口径：
- 动效令牌单一源：3 缓动 / 3 时长 / 3 弹簧只允许在 Motion.kt 定义，页面不得自写裸参数（新增处）。
- Reduced Motion：不得注入 LocalMotionDurationScale（A232 守卫延续），原语走系统默认缩放。
- Robolectric 短路：动效原语在快照环境直出终态（Build.FINGERPRINT 口径与 Haptics 一致）。
- 撤销语义等价：MainActivity 仍持有 lastDeleted 撤销链路，撤销/关闭仍走 controller 原方法。
- 冻结手势不回归：由既有手势守卫负责，本守卫只锁新增文件与接线点存在性。
用户拍板（2027-01-02）：A238 卡片布局 / A125 文字返回钮 / A205-A208 纯色边线 / A235 范围红线
四项约束由用户解除，本守卫不锁其形态。
"""
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def _read(rel: str) -> str:
    return (APP / rel).read_text(encoding="utf-8")


def test_motion_tokens_single_source():
    src = _read("ui/Motion.kt")
    for token in ("Emphasized", "Decelerate", "Accelerate", "SHORT = 150", "MEDIUM = 240", "LONG = 340",
                  "fun <T> soft()", "fun <T> bouncy()", "fun <T> snappy()"):
        assert token in src, f"Motion 词表缺 {token}"
    # 弹簧参数不得在页面里另写裸值（词表单一源）
    for page in ("ui/ScreensHome.kt", "ui/ScreensCategory.kt", "ui/UndoBar.kt", "ui/CardActions.kt"):
        src = _read(page)
        for banned in ("dampingRatio", "DampingRatioNoBouncy", "StiffnessMediumLow"):
            assert banned not in src, f"{page} 散落裸弹簧参数 {banned}（应取 Motion 词表）"


def test_motion_primitives_exist_and_gated():
    src = _read("ui/Motion.kt")
    for name in ("pressScale", "appear(", "rememberAnimatedCount", "SwapText", "rememberMotionAllowed"):
        assert name in src, f"动效原语缺 {name}"
    # Robolectric 短路口径与 Haptics 一致
    assert 'Build.FINGERPRINT != "robolectric"' in src, "动效原语缺 Robolectric 短路"
    # A232 延续：禁的是「注入覆盖」，文档注释提到不算，锁注入写法：
    for banned in ("LocalMotionDurationScale provides",
                   "CompositionLocalProvider(LocalMotionDurationScale"):
        assert banned not in src, f"禁止注入 {banned}（A232）"


def test_dust_and_undo_wired():
    cat = _read("ui/ScreensCategory.kt")
    assert "DustController()" in cat and "DustHost(dust)" in cat, "本地任务页粉尘未接线"
    assert "onDelete(task)" in cat, "粉尘后仍必须走原删除链路 onDelete"
    main = _read("MainActivity.kt")
    assert "lastDeleted" in main and "撤销" in main, "MainActivity 撤销链路缺失"
    assert "c.lastDeleted?.let" in main, "撤销入口标记丢失（_app_src.approuter_when 切片依赖）"
    assert ("UndoBarHost(" in main and "undoDeleteLocal" in main and "dismissUndoLocal" in main), \
        "撤销条未接 controller 原链路"
    undo = _read("ui/UndoBar.kt")
    assert "UNDO_MS = 5000" in undo and "detectHorizontalDragGestures" in undo, "撤销条缺倒计时/侧滑关"


def test_press_scale_wiring():
    for page, needle in (("ui/AppChrome.kt", "pressScale(onClick = onBack)"),
                         ("ui/CardActions.kt", "pressScale(onClick = { haptics.impact(); onEdit() })"),
                         ("ui/ScreensHome.kt", "pressScale(onClick = { onOpenNotice(n) })")):
        assert needle in _read(page), f"{page} 按压反馈接线缺失"


def test_iron_rules_untouched():
    """用户铁律：冷银精密主题 / 半透明卡片透虚影 / 虚影本身 不动。"""
    home = _read("ui/ScreensHome.kt")
    assert "ThemeDecor(dark = appDark, ink = cs.onSurface)" in home, "ThemeDecor 虚影被移除"
    for token in ("CardSurfaceAlpha = 0.38f", "StatCardAlpha = 0.68f", "CardSurfaceAlphaLight = 0.80f"):
        assert token in _read("ui/HomeCardTokens.kt"), f"半透明令牌被动：{token}"
    tokens = _read("ui/HomeCardTokens.kt")
    assert "GlassRimDark" in tokens and "GlassRimLight" in tokens, "玻璃 rim 令牌缺失"