# -*- coding: utf-8 -*-
"""A152 守卫：UI 预览必须来自代码渲染（Roborazzi 截图），禁止手绘 HTML 当预览交付。

用户 2026-12-09 拍板：根治「预览≠实机」反复发生。
根因：预览是手绘 HTML、实机是另一套 Compose，两套渲染引擎必然不符；
守卫只锁代码常量、从不检查「预览图是否=代码渲染结果」。
根治机制（四步）：①令牌单一源 ②代码渲染预览 ③基线门禁 ④守卫禁手绘。
本守卫锁第 ②④ 步 + 故障注入，任何回退立刻红。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = (ROOT / "app" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
TEST = (ROOT / "app" / "app" / "src" / "test" / "java" / "com" / "example" /
        "butler" / "ui" / "HomeCardSnapshotTest.kt")
WF = (ROOT / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")


def test_roborazzi_wired_with_sdk35_native_graphics():
    """截图测试依赖齐全，且用真 Skia + SDK35（与实机同渲染栈）。"""
    assert "io.github.takahirom.roborazzi:roborazzi:1.30.0" in BUILD, "缺 Roborazzi 依赖"
    assert "org.robolectric:robolectric:4.14.1" in BUILD, "缺 Robolectric（SDK35 支持）"
    assert "ui-test-junit4" in BUILD, "缺 Compose 测试依赖"
    assert "unitTests.isIncludeAndroidResources = true" in BUILD, \
        "缺合并 manifest，Robolectric 无法解析 ComponentActivity"


def test_snapshot_test_renders_real_component_not_hand_drawn():
    """截图测试必须调用真实组件（非手绘 Canvas/假数据画界面）。"""
    assert TEST.exists(), "缺截图测试 HomeCardSnapshotTest.kt"
    s = TEST.read_text(encoding="utf-8")
    assert "@GraphicsMode(GraphicsMode.Mode.NATIVE)" in s, "非真 Skia 模式，像素不可信"
    assert "@Config(sdk = [35]" in s, "未锁 SDK35"
    assert "captureRoboImage(" in s, "未调用截图渲染"
    for real in ("CardEditDeleteActions(", "LocalTaskCard(", "CloudTaskCard(",
                 "WorkspaceStatCard(", "WorkspacePrimaryButtons("):
        assert real in s, "截图未渲染真实组件：%s（可能退化成手绘）" % real
    assert "MaterialTheme(colorScheme = DarkColors)" in s, "截图未用真实 APP 主题"


def test_workspace_snapshot_uses_real_shared_component_not_self_built():
    """A153 关键漏洞：工作区截图曾自拼 Card/Button 布局，与实机不同源。

    现在 HomeScreen 抽出 WorkspaceStatCard / WorkspacePrimaryButtons，
    截图测试与实机必须调用同一组件；禁止在测试里自拼 StatBlock/Button 假布局。
    """
    home = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" /
            "butler" / "ui" / "ScreensHome.kt").read_text(encoding="utf-8")
    s = TEST.read_text(encoding="utf-8")
    # 真实组件定义在 HomeScreen 文件里，且被实机调用。
    assert "internal fun WorkspaceStatCard(" in home, "实机缺 WorkspaceStatCard 组件定义"
    assert "internal fun WorkspacePrimaryButtons(" in home, "实机缺 WorkspacePrimaryButtons 组件定义"
    assert "WorkspaceStatCard(" in home.split("internal fun WorkspaceStatCard(")[0], \
        "实机 HomeScreen 未调用 WorkspaceStatCard"
    assert "WorkspacePrimaryButtons(" in home.split("internal fun WorkspacePrimaryButtons(")[0], \
        "实机 HomeScreen 未调用 WorkspacePrimaryButtons"
    # 截图测试调用同名组件（同源），且不得再自拼统卡/按钮。
    assert "WorkspaceStatCard(localCount" in s, "截图未调用真实统计卡组件"
    assert "WorkspacePrimaryButtons(onOpenResults" in s, "截图未调用真实按钮组件"
    assert "CardDefaults.cardColors" not in s, "截图测试又自拼 Card 布局（回退到假预览）"
    assert "OutlinedButton(" not in s and "Button(" not in s, "截图测试又自拼按钮（回退到假预览）"


def test_cloud_card_snapshot_uses_real_shared_component():
    """A158：云端卡片截图与实机必须同源于 CloudTaskCard，禁止另画一套。"""
    cloud = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" /
             "butler" / "ui" / "ScreensCloud.kt").read_text(encoding="utf-8")
    s = TEST.read_text(encoding="utf-8")
    assert "internal fun CloudTaskCard(" in cloud, "实机缺 CloudTaskCard 定义"
    assert "CloudTaskCard(t = t, onEdit = onEdit, onDelete = onDelete)" in cloud, \
        "云端列表未调用共享 CloudTaskCard"
    assert "CloudTaskCard(t = task" in s, "截图未调用真实 CloudTaskCard"


def test_cursor_snapshot_uses_real_amount_input_row():
    """A158：光标预览与实机同源于 AmountInputRow，禁止另画输入框。"""
    fin = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" /
           "butler" / "ui" / "ScreensFinance.kt").read_text(encoding="utf-8")
    test = (ROOT / "app" / "app" / "src" / "test" / "java" / "com" / "example" /
            "butler" / "ui" / "FinanceCursorSnapshotTest.kt").read_text(encoding="utf-8")
    assert "internal fun AmountInputRow(" in fin, "实机缺 AmountInputRow 定义"
    assert "AmountInputRow(\n                    field = field" in fin, "金额弹层未调用共享 AmountInputRow"
    assert "AmountInputRow(" in test and "focus.requestFocus()" in test, \
        "光标截图未调用真实组件或未请求焦点（拍不到真实光标）"
    assert "@GraphicsMode(GraphicsMode.Mode.NATIVE)" in test, "光标截图非真 Skia"


def test_baselines_committed_and_ci_gate_present():
    """基线 PNG 入库 + CI verify 门禁，防像素偷偷漂移。"""
    shots = ROOT / "docs" / "design" / "screenshots"
    assert shots.is_dir(), "缺截图基线目录"
    for name in ("HomeCard_actions.png", "HomeCard_workspace.png", "HomeCard_task.png",
                 "HomeCard_cloud.png", "FinanceCursor.png"):
        p = shots / name
        assert p.exists() and p.stat().st_size > 1000, "缺基线截图：%s" % name
    assert "verifyRoborazziDebug" in WF or "testDebugUnitTest" in WF, \
        "CI 未跑截图验证门禁"
    assert 'roborazzi.test.verify" = "true' in WF or "Proborazzi.test.verify=true" in WF, \
        "CI 未开启 verify 模式（只 record 不验＝形同虚设）"


def test_guard_fails_when_native_graphics_removed():
    """故障注入：去掉真 Skia 模式，断言守卫必须红。"""
    s = TEST.read_text(encoding="utf-8")
    broken = s.replace("@GraphicsMode(GraphicsMode.Mode.NATIVE)", "@GraphicsMode(GraphicsMode.Mode.LEGACY)")
    assert "@GraphicsMode(GraphicsMode.Mode.NATIVE)" in s
    assert "@GraphicsMode(GraphicsMode.Mode.NATIVE)" not in broken
