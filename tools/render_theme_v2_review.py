"""灰阶主题 v2 真预览。

主体深灰/浅灰，品牌红只在齿轮中心/切换按钮小红点做点缀，
齿轮虚影 + 时钟虚影淡入首页背景，顶栏加日/夜切换按钮（☀/☾）。
临时改真源码 -> Roborazzi/Robolectric 真渲染 -> try/finally 逐字节恢复。
不推云、不触发 CI、不出包。
"""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
SHOTS = ROOT / "app" / "docs" / "design" / "screenshots"
SHOTS = ROOT / "docs" / "design" / "screenshots"
DELIVER = Path(r"C:\Users\MyUser\WorkBuddy\2026-12-01-23-31-34\真预览_代码渲染\审稿_灰阶红点缀v2_20261210")
BAK = ROOT / ".workbuddy" / "theme_v2_backup_20261210"

MAIN = ROOT / "app/app/src/main/java/com/example/butler/MainTheme.kt"
CHROME = ROOT / "app/app/src/main/java/com/example/butler/ui/AppChrome.kt"
HOME_TOK = ROOT / "app/app/src/main/java/com/example/butler/ui/HomeCardTokens.kt"
FIN_TOK = ROOT / "app/app/src/main/java/com/example/butler/ui/FinanceTokens.kt"
HOME = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensHome.kt"
RESULTS = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensResults.kt"
FIN = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensFinance.kt"
REPORT = ROOT / "app/app/src/main/java/com/example/butler/ui/ReportTheme.kt"
RES_DIR = ROOT / "app/app/src/main/res/drawable-nodpi"
LOGO = RES_DIR / "hengxu_logo.png"
SRC_LOGO = Path(r"C:\Users\MyUser\Desktop\衡序艺术字设计 (2) (1).png")
TMP_TEST = ROOT / "app/app/src/test/java/com/example/butler/ui/ThemeV2SnapshotTest.kt"

SOURCE_FILES = (MAIN, CHROME, HOME_TOK, FIN_TOK, HOME, RESULTS, FIN, REPORT)
TMP_SHOTS = ("ThemeV2Home.png", "ThemeV2Finance.png", "ThemeV2Results.png")

TOOLCHAIN = Path("C:/Users/MyUser/.workbuddy/toolchain")
JDK = TOOLCHAIN / "jdk-17.0.21.1+2"
SDK = TOOLCHAIN / "android" / "sdk"

# ---------- 三版：中性灰主导；红仅作小点缀；齿轮/时钟虚影仅作背景纹理 ----------
VARIANTS = {
    "A": {
        "name": "银灰石墨",
        "dark": dict(
            bg="121417", surface="1A1D21", variant="22262B", fill="C3C9CE",
            on_primary="14181B", pc="2A2F34", opc="DDE1E4", text="E8EBED",
            muted="9CA3A8", border="363C42", accent_text="D5DADD",
            toggle_off="545C63", item="171A1E", sheet="16191C", key="24292D",
            key_border="3A4147", category="8E969D", fin_btn="252A2F",
            fin_neutral="1E2226", fin_neutral2="23282D", report_active="2C3237",
            red="8E2A36", ink="E6EAED",
            light_bg="F4F5F4", light_surface="FFFFFF", light_variant="EAECEB",
            light_text="1B2024", light_muted="666D72", light_border="D9DDDF",
            light_fill="343B40", light_on="FFFFFF", light_pc="E6E9EA", light_opc="1E2428",
        ),
        "light": dict(
            bg="F4F5F4", surface="FFFFFF", variant="EAECEB", fill="343B40",
            on_primary="FFFFFF", pc="E6E9EA", opc="1E2428", text="1B2024",
            muted="666D72", border="D9DDDF", accent_text="343B40",
            toggle_off="A8AFB3", item="F7F8F7", sheet="F6F7F6", key="FFFFFF",
            key_border="D2D7D9", category="666D72", fin_btn="ECEEEF",
            fin_neutral="F4F5F4", fin_neutral2="F0F2F1", report_active="E1E5E6",
            red="8E2A36", ink="2B3236",
            light_bg="F4F5F4", light_surface="FFFFFF", light_variant="EAECEB",
            light_text="1B2024", light_muted="666D72", light_border="D9DDDF",
            light_fill="343B40", light_on="FFFFFF", light_pc="E6E9EA", light_opc="1E2428",
        ),
    },
    "B": {
        "name": "暖墨灰",
        "dark": dict(
            bg="17181A", surface="202125", variant="292A2E", fill="B9BABF",
            on_primary="1A1B1E", pc="2E2F33", opc="DDDBD9", text="ECEBEA",
            muted="A7A5A3", border="3D3E42", accent_text="D3D1CE",
            toggle_off="5E5C5A", item="1C1D20", sheet="1A1B1E", key="27282B",
            key_border="414043", category="98938F", fin_btn="2A2A2D",
            fin_neutral="222326", fin_neutral2="26272A", report_active="31302E",
            red="7E2831", ink="E9E6E2",
            light_bg="F5F4F2", light_surface="FFFFFF", light_variant="ECEAE7",
            light_text="23211F", light_muted="6E6A66", light_border="DBD8D3",
            light_fill="3B3A38", light_on="FFFFFF", light_pc="EAE8E4", light_opc="23211F",
        ),
        "light": dict(
            bg="F5F4F2", surface="FFFFFF", variant="ECEAE7", fill="3B3A38",
            on_primary="FFFFFF", pc="EAE8E4", opc="23211F", text="23211F",
            muted="6E6A66", border="DBD8D3", accent_text="3B3A38",
            toggle_off="ADA9A4", item="F8F7F5", sheet="F7F6F4", key="FFFFFF",
            key_border="D6D2CD", category="6E6A66", fin_btn="EEECE9",
            fin_neutral="F5F4F2", fin_neutral2="F1F0ED", report_active="E6E3DE",
            red="7E2831", ink="2E2B28",
            light_bg="F5F4F2", light_surface="FFFFFF", light_variant="ECEAE7",
            light_text="23211F", light_muted="6E6A66", light_border="DBD8D3",
            light_fill="3B3A38", light_on="FFFFFF", light_pc="EAE8E4", light_opc="23211F",
        ),
    },
    "C": {
        "name": "冷银精密",
        "dark": dict(
            bg="101215", surface="181C1F", variant="202529", fill="AFB7BD",
            on_primary="121619", pc="272D32", opc="D9DEE1", text="E4E8EA",
            muted="969FA5", border="333B41", accent_text="CFD5D9",
            toggle_off="515A61", item="15181B", sheet="14171A", key="20262A",
            key_border="394147", category="8D969C", fin_btn="22282C",
            fin_neutral="1B2023", fin_neutral2="202529", report_active="282E33",
            red="8C2531", ink="E2E7EA",
            light_bg="F2F4F5", light_surface="FFFFFF", light_variant="E7EBED",
            light_text="171D21", light_muted="616A70", light_border="D5DBDE",
            light_fill="2E363B", light_on="FFFFFF", light_pc="E3E8EA", light_opc="171D21",
        ),
        "light": dict(
            bg="F2F4F5", surface="FFFFFF", variant="E7EBED", fill="2E363B",
            on_primary="FFFFFF", pc="E3E8EA", opc="171D21", text="171D21",
            muted="616A70", border="D5DBDE", accent_text="2E363B",
            toggle_off="A6AEB3", item="F6F8F8", sheet="F5F7F7", key="FFFFFF",
            key_border="CFD6D9", category="616A70", fin_btn="E9EDEE",
            fin_neutral="F2F4F5", fin_neutral2="EDF0F1", report_active="DDE3E5",
            red="8C2531", ink="252C30",
            light_bg="F2F4F5", light_surface="FFFFFF", light_variant="E7EBED",
            light_text="171D21", light_muted="616A70", light_border="D5DBDE",
            light_fill="2E363B", light_on="FFFFFF", light_pc="E3E8EA", light_opc="171D21",
        ),
    },
}
MODES = {"dark": ("DarkColors", True), "light": ("LightColors", False)}

# 红色点缀：夜间深一点、日间浅一点；仅时间数字 + 删除键，不铺满。
RED_ACCENTS = {
    ("A", "dark"):  dict(time="C05262", del_bg="301C22", del_fg="CE6B79", del_border="713744"),
    ("A", "light"): dict(time="C96976", del_bg="FBECEF", del_fg="C45868", del_border="E6BBC2"),
    ("B", "dark"):  dict(time="B94C5A", del_bg="2D1A1E", del_fg="C86472", del_border="6C333D"),
    ("B", "light"): dict(time="D07682", del_bg="FBEBEE", del_fg="C65565", del_border="E7BDC4"),
    ("C", "dark"):  dict(time="C05664", del_bg="2F1B21", del_fg="CB6876", del_border="6F3641"),
    ("C", "light"): dict(time="D27B87", del_bg="FBECEF", del_fg="C65A6A", del_border="E7BFC6"),
}
MODE_CN = {"dark": "夜间深色", "light": "日间浅色"}


def subn(path, pattern, repl, tag, count=1):
    s = path.read_text(encoding="utf-8")
    s2, n = re.subn(pattern, repl, s, count=count, flags=re.S)
    if n != count:
        raise RuntimeError("%s: 匹配 %d 次（预期 %d）" % (tag, n, count))
    path.write_text(s2, encoding="utf-8")
    print("[v2] applied", tag, flush=True)


def hx(v):
    return "Color(0xFF%s)" % v.upper()


def scheme_block(kind, c):
    fn = "lightColorScheme" if kind == "light" else "darkColorScheme"
    name = "LightColors" if kind == "light" else "DarkColors"
    return (
        "internal val %s = %s(\n"
        "    primary = %s,\n"
        "    onPrimary = %s,\n"
        "    secondary = %s,\n"
        "    primaryContainer = %s,\n"
        "    onPrimaryContainer = %s,\n"
        "    background = %s,\n"
        "    onBackground = %s,\n"
        "    surface = %s,\n"
        "    onSurface = %s,\n"
        "    surfaceVariant = %s,\n"
        "    onSurfaceVariant = %s,\n"
        "    error = %s\n"
        ")"
    ) % (name, fn, hx(c["fill"]), hx(c["on_primary"]), hx(c["accent_text"]),
         hx(c["pc"]), hx(c["opc"]), hx(c["bg"]), hx(c["text"]),
         hx(c["surface"]), hx(c["text"]), hx(c["variant"]), hx(c["muted"]),
         "Color(0xFFC0554A)" if kind == "light" else "Color(0xFFE07A6A)")


DECOR = r'''
@Composable
private fun ReviewThemeDecor(dark: Boolean, ink: androidx.compose.ui.graphics.Color) {
    val alpha = if (dark) 0.10f else 0.075f
    val line = ink.copy(alpha = alpha)
    val lineSoft = ink.copy(alpha = alpha * 0.55f)
    androidx.compose.foundation.Canvas(Modifier.fillMaxSize()) {
        val w = size.width
        val h = size.height
        // 写实齿轮：外齿圈 + 内齿圈 + 轮辐 + 轴心，右上大幅铺开
        val gx = w * 0.82f
        val gy = h * 0.065f
        val gr = w * 0.42f
        val teeth = 16
        val gearPath = androidx.compose.ui.graphics.Path().apply {
            for (i in 0 until teeth) {
                val a0 = (i * 2.0 * Math.PI / teeth).toFloat()
                val a1 = ((i + 0.30) * 2.0 * Math.PI / teeth).toFloat()
                val a2 = ((i + 0.70) * 2.0 * Math.PI / teeth).toFloat()
                val a3 = ((i + 1.0) * 2.0 * Math.PI / teeth).toFloat()
                fun P(a: Float, r: Float) = androidx.compose.ui.geometry.Offset(
                    gx + Math.cos(a.toDouble()).toFloat() * r, gy + Math.sin(a.toDouble()).toFloat() * r)
                val p0 = P(a0, gr * 0.80f); val p1 = P(a1, gr)
                val p2 = P(a2, gr); val p3 = P(a3, gr * 0.80f)
                if (i == 0) moveTo(p0.x, p0.y) else lineTo(p0.x, p0.y)
                lineTo(p1.x, p1.y); lineTo(p2.x, p2.y); lineTo(p3.x, p3.y)
            }
            close()
        }
        drawPath(gearPath, line, style = androidx.compose.ui.graphics.drawscope.Stroke(2.2f))
        drawCircle(line, radius = gr * 0.70f, center = androidx.compose.ui.geometry.Offset(gx, gy),
            style = androidx.compose.ui.graphics.drawscope.Stroke(1.8f))
        drawCircle(lineSoft, radius = gr * 0.55f, center = androidx.compose.ui.geometry.Offset(gx, gy),
            style = androidx.compose.ui.graphics.drawscope.Stroke(1.2f))
        for (i in 0 until 8) {
            val a = i * Math.PI / 4
            drawLine(lineSoft,
                androidx.compose.ui.geometry.Offset(gx + Math.cos(a).toFloat() * gr * 0.28f, gy + Math.sin(a).toFloat() * gr * 0.28f),
                androidx.compose.ui.geometry.Offset(gx + Math.cos(a).toFloat() * gr * 0.68f, gy + Math.sin(a).toFloat() * gr * 0.68f),
                strokeWidth = 1.6f)
        }
        drawCircle(line, radius = gr * 0.24f, center = androidx.compose.ui.geometry.Offset(gx, gy),
            style = androidx.compose.ui.graphics.drawscope.Stroke(2.0f))
        drawCircle(lineSoft, radius = gr * 0.07f, center = androidx.compose.ui.geometry.Offset(gx, gy))
        // 写实时钟：表盘 + 12 刻度 + 时分针，左下大幅铺开
        val ox = w * 0.07f
        val oy = h * 0.735f
        val rr = w * 0.36f
        drawCircle(line, radius = rr, center = androidx.compose.ui.geometry.Offset(ox, oy),
            style = androidx.compose.ui.graphics.drawscope.Stroke(2.0f))
        drawCircle(lineSoft, radius = rr * 0.90f, center = androidx.compose.ui.geometry.Offset(ox, oy),
            style = androidx.compose.ui.graphics.drawscope.Stroke(1.0f))
        for (i in 0 until 12) {
            val a = i * Math.PI / 6
            val inner = if (i % 3 == 0) 0.78f else 0.84f
            drawLine(if (i % 3 == 0) line else lineSoft,
                androidx.compose.ui.geometry.Offset(ox + Math.cos(a).toFloat() * rr * inner, oy + Math.sin(a).toFloat() * rr * inner),
                androidx.compose.ui.geometry.Offset(ox + Math.cos(a).toFloat() * rr * 0.92f, oy + Math.sin(a).toFloat() * rr * 0.92f),
                strokeWidth = if (i % 3 == 0) 2.4f else 1.4f)
        }
        drawLine(line, androidx.compose.ui.geometry.Offset(ox, oy),
            androidx.compose.ui.geometry.Offset(ox + Math.cos(-1.3).toFloat() * rr * 0.50f, oy + Math.sin(-1.3).toFloat() * rr * 0.50f), strokeWidth = 3.0f)
        drawLine(line, androidx.compose.ui.geometry.Offset(ox, oy),
            androidx.compose.ui.geometry.Offset(ox + Math.cos(0.5).toFloat() * rr * 0.74f, oy + Math.sin(0.5).toFloat() * rr * 0.74f), strokeWidth = 2.2f)
        drawCircle(line, radius = rr * 0.035f, center = androidx.compose.ui.geometry.Offset(ox, oy))
    }
}
'''


def tmp_test_src(scheme, dark, stamp=""):
    return '''// theme-v2 stamp: __STAMP__
package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import com.example.butler.DarkColors
import com.example.butler.LightColors
import com.example.butler.data.CloudData
import com.example.butler.data.LocalTask
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class ThemeV2SnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val scheme = __SCHEME__
    private val dark = __DARK__

    private fun demoTask(id: String, name: String, time: String) = LocalTask(
        id = id, name = name, time = time, enabled = true,
        repeatDays = emptyList(), category = "生活", advanceDays = 0
    )

    @Test
    fun themeHome() {
        composeRule.setContent {
            MaterialTheme(colorScheme = scheme) {
                Column(Modifier.background(MaterialTheme.colorScheme.background)) {
                    HomeScreen(
                        localTasks = listOf(
                            demoTask("1", "起床了", "07:00"),
                            demoTask("2", "不看电子屏", "22:00"),
                            demoTask("3", "洗漱睡觉", "22:30")
                        ),
                        cloudTaskCount = 5,
                        dataUpdatedAt = "正在同步云端…",
                        loading = false,
                        latestNotice = null,
                        onOpenNotice = {}, onRefresh = {}, onOpenResults = {},
                        onOpenFinance = {}, onOpenCloudTasks = {}, onAdd = {},
                        onEdit = {}, onDelete = {}, onToggle = {},
                        updateInfo = null, onOpenUpdate = {}, onCheckUpdate = {}
                    )
                }
            }
        }
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/ThemeV2Home.png")
    }

    @Test
    fun themeFinance() {
        composeRule.setContent {
            MaterialTheme(colorScheme = scheme) { FinanceScreen(onBack = {}) }
        }
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/ThemeV2Finance.png")
    }

    @Test
    fun themeResults() {
        composeRule.setContent {
            MaterialTheme(colorScheme = scheme) {
                Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface)) {
                    val ctx = LocalContext.current
                    ResultsScreen(
                        tasks = emptyList(), notices = emptyList(),
                        reports = mapOf(
                            "weather" to CloudData.cachedReportUri(ctx, "weather"),
                            "etf" to CloudData.cachedReportUri(ctx, "etf"),
                            "flight" to CloudData.cachedReportUri(ctx, "flight")
                        ),
                        loading = false,
                        onBack = {}, onDismissNotice = {}, onClearNotices = {},
                        onEditCloud = {}, onDeleteCloud = {}, onAddCloud = {},
                        onTestNotice = {}, onCheckUpdate = {},
                        initialTab = -1, jumpToken = 0
                    )
                }
            }
        }
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/ThemeV2Results.png")
    }
}
'''.replace("__SCHEME__", scheme).replace("__DARK__", "true" if dark else "false").replace("__STAMP__", stamp)


def backup():
    BAK.mkdir(parents=True, exist_ok=True)
    for p in SOURCE_FILES:
        shutil.copy2(p, BAK / p.name)
    if LOGO.is_file():
        shutil.copy2(LOGO, BAK / "hengxu_logo.png")


def restore():
    for p in SOURCE_FILES:
        shutil.copy2(BAK / p.name, p)
    if (BAK / "hengxu_logo.png").is_file():
        shutil.copy2(BAK / "hengxu_logo.png", LOGO)
    elif LOGO.is_file():
        LOGO.unlink()
    if TMP_TEST.is_file():
        TMP_TEST.unlink()
    for n in TMP_SHOTS:
        p = SHOTS / n
        if p.is_file():
            p.unlink()


def subn(path, pattern, repl, tag, count=1):
    s = path.read_text(encoding="utf-8")
    s2, n = re.subn(pattern, repl, s, count=count, flags=re.S)
    if n != count:
        raise RuntimeError("%s: 匹配 %d 次（预期 %d）" % (tag, n, count))
    path.write_text(s2, encoding="utf-8")
    print("[v2] applied", tag, flush=True)


def scheme_block(kind, c):
    fn = "lightColorScheme" if kind == "light" else "darkColorScheme"
    name = "LightColors" if kind == "light" else "DarkColors"
    return (
        "internal val %s = %s(\n"
        "    primary = %s,\n    onPrimary = %s,\n    secondary = %s,\n"
        "    primaryContainer = %s,\n    onPrimaryContainer = %s,\n"
        "    background = %s,\n    onBackground = %s,\n"
        "    surface = %s,\n    onSurface = %s,\n"
        "    surfaceVariant = %s,\n    onSurfaceVariant = %s,\n"
        "    error = %s\n)"
    ) % (name, fn, hx(c["fill"]), hx(c["on_primary"]), hx(c["accent_text"]),
         hx(c["pc"]), hx(c["opc"]), hx(c["bg"]), hx(c["text"]),
         hx(c["surface"]), hx(c["text"]), hx(c["variant"]), hx(c["muted"]),
         "Color(0xFFC0554A)" if kind == "light" else "Color(0xFFE07A6A)")


def apply_variant(key, mode):
    variants = VARIANTS[key]
    d = variants["dark"]
    l = variants["light"]
    c = d if mode == "dark" else l
    dark = mode == "dark"

    subn(MAIN, r"internal val LightColors = lightColorScheme\(.*?\n\)", scheme_block("light", l), "LightColors")
    subn(MAIN, r"internal val DarkColors = darkColorScheme\(.*?\n\)", scheme_block("dark", d), "DarkColors")

    subn(CHROME, r"val DarkAction = Color\(0xFF[0-9A-F]{6}\)", "val DarkAction = " + hx(d["accent_text"]), "DarkAction")
    subn(CHROME, r"val LightAction = Color\(0xFF[0-9A-F]{6}\)", "val LightAction = " + hx(l["accent_text"]), "LightAction")

    red = RED_ACCENTS[(key, mode)]
    for token, val in (("EditBg", c["pc"]), ("EditFg", c["accent_text"]),
                       ("EditBorder", c["border"]), ("DelBg", red["del_bg"]),
                       ("DelFg", red["del_fg"]), ("DelBorder", red["del_border"])):
        subn(HOME_TOK, r"val %s = Color\(0xFF[0-9A-F]{6}\)" % token, "val %s = %s" % (token, hx(val)), "HomeTok " + token)

    if "import androidx.compose.foundation.border" not in HOME.read_text(encoding="utf-8"):
        subn(HOME, r"import androidx\.compose\.foundation\.background",
             "import androidx.compose.foundation.background\nimport androidx.compose.foundation.border",
             "home add border import")
    subn(HOME, r'CATEGORY_COLORS = mapOf\("居住" to "#[0-9A-Fa-f]{6}"',
         'CATEGORY_COLORS = mapOf("居住" to "#%s"' % c["category"], "home category")
    subn(HOME, r"containerColor = cs\.primary,",
         "containerColor = androidx.compose.ui.graphics.Color(0xFF%s)," % c["fill"], "home CTA fill")
    subn(HOME, r"if \(task\.enabled\) cs\.primary else androidx\.compose\.ui\.graphics\.Color\(0xFF6B7A76\)",
         "if (task.enabled) androidx.compose.ui.graphics.Color(0xFF%s) else androidx.compose.ui.graphics.Color(0xFF%s)"
         % (c["fill"], c["toggle_off"]), "home toggle fill")
    subn(HOME, r"color = cs\.primary", "color = cs.secondary", "home text neutral", count=9)
    subn(HOME, r"color = MaterialTheme\.colorScheme\.primary", "color = MaterialTheme.colorScheme.secondary", "home section neutral")
    # 时间数字改红色点缀（夜间深红 / 日间浅红）
    subn(HOME, r"Text\(task\.time, fontSize = 28\.sp, fontWeight = FontWeight\(500\), color = cs\.secondary\)",
         "Text(task.time, fontSize = 28.sp, fontWeight = FontWeight(500), color = androidx.compose.ui.graphics.Color(0xFF%s))" % red["time"],
         "home time red")
    subn(RESULTS, r"color = cs\.primary", "color = cs.secondary", "results text neutral")

    # 首页：写实齿轮/时钟虚影作背景（无独立切换按钮，点击衡序艺术字切换）
    subn(HOME, r"Box\(Modifier\.fillMaxSize\(\)\) \{\n    Column\(Modifier\.fillMaxSize\(\)\) \{",
         "Box(Modifier.fillMaxSize()) {\n"
         "    ReviewThemeDecor(dark = %s, ink = androidx.compose.ui.graphics.Color(0xFF%s))\n"
         "    Column(Modifier.fillMaxSize()) {" % ("true" if dark else "false", c["ink"]),
         "home decor background")
    with HOME.open("a", encoding="utf-8") as f:
        f.write(DECOR)

    provals = {
        "Bg": c["bg"], "Card": c["surface"], "Item": c["item"], "Line": c["border"],
        "Txt": c["text"], "Sub": c["muted"], "Acc": c["accent_text"],
        "EditorSheetBg": c["sheet"], "EditorKeyBg": c["key"],
        "EditorKeyBorder": c["key_border"], "EditorConfirmBorder": c["border"],
    }
    for token, val in provals.items():
        subn(FIN_TOK, r"val %s = Color\(0xFF[0-9A-F]{6}\)" % token, "val %s = %s" % (token, hx(val)), "FinTok " + token)

    fin_map = {"232C2F": c["border"], "243630": c["fin_btn"], "233038": c["fin_neutral"], "2A3540": c["fin_neutral2"]}
    for old, new in fin_map.items():
        subn(FIN, r"Color\(0xFF%s\)" % old, hx(new), "Fin " + old)

    report_map = {
        "14191D": c["bg"], "1D2429": c["surface"], "E6EBE9": c["text"],
        "93A09D": c["muted"], "3A4249": c["border"], "314C43": c["report_active"],
        "F7FAF5": c["light_bg"], "FFFFFF": c["light_surface"], "5A665E": c["light_muted"],
        "E4E9F0": c["light_border"], "D8DEE2": c["light_border"],
        "E7F2ED": c["light_surface"], "2C3630": c["light_text"],
    }
    for old, new in report_map.items():
        subn(REPORT, "#" + old, "#" + new, "Report #" + old)

    RES_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SRC_LOGO, LOGO)
    home_old = '            Text("衡序", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold, color = cs.secondary)'
    home_new = ('            androidx.compose.foundation.Image(\n'
                '                painter = androidx.compose.ui.res.painterResource(com.example.butler.R.drawable.hengxu_logo),\n'
                '                contentDescription = "衡序，点击切换日间/夜间",\n'
                '                modifier = Modifier.height(76.dp)\n'
                '                    .clickable { }\n'
                '            )')
    s = HOME.read_text(encoding="utf-8")
    assert s.count(home_old) == 1, "logo anchor missing"
    HOME.write_text(s.replace(home_old, home_new, 1), encoding="utf-8")

    TMP_TEST.write_text(tmp_test_src("DarkColors" if dark else "LightColors", dark,
                                     stamp="%s-%s-%d" % (key, mode, time.time_ns())), encoding="utf-8")


def render(key, mode):
    env = os.environ.copy()
    env.update({
        "JAVA_HOME": str(JDK), "ANDROID_HOME": str(SDK), "ANDROID_SDK_ROOT": str(SDK),
        "PATH": str(JDK / "bin") + os.pathsep + env.get("PATH", ""),
    })
    gradlew = APP / ("gradlew.bat" if os.name == "nt" else "gradlew")
    cmd = [str(gradlew), ":app:cleanTestDebugUnitTest", ":app:testDebugUnitTest", "--tests", "com.example.butler.ui.ThemeV2SnapshotTest",
           "--no-daemon", "--no-configuration-cache", "-Proborazzi.test.record=true",
           "-PgithubToken=", "-PgithubRepo=IUA970710/my-butler",
           "-PgiteeToken=", "-PgiteeRepo=iua970710/haodong-apk"]
    t0 = time.time()
    print("[v2] Roborazzi 真渲染 %s-%s ..." % (key, mode), flush=True)
    rc = subprocess.run(cmd, cwd=str(APP), env=env, timeout=600).returncode
    print("[v2] %s-%s rc=%d 耗时=%ds" % (key, mode, rc, int(time.time() - t0)), flush=True)
    if rc != 0:
        return False
    DELIVER.mkdir(parents=True, exist_ok=True)
    prefix = "%s_%s_%s" % (key, MODE_CN[mode], VARIANTS[key]["name"])
    for src, suffix in zip(TMP_SHOTS, ("首页", "财务统计", "报告页")):
        p = SHOTS / src
        if not p.is_file():
            print("[v2] FAIL 未生成 %s" % src, flush=True)
            return False
        shutil.copy2(p, DELIVER / ("%s_%s.png" % (prefix, suffix)))
    return True


def main():
    keys = []
    for arg in sys.argv[1:]:
        if "-" not in arg:
            print("用法: render_theme_v2_review.py A-dark A-light B-dark ...")
            return 2
        k, m = arg.split("-", 1)
        if k not in VARIANTS or m not in MODES:
            print("未知: %s" % arg)
            return 2
        keys.append((k, m))
    if not keys:
        keys = [(k, m) for k in VARIANTS for m in MODES]
    backup()
    try:
        for k, m in keys:
            restore()
            apply_variant(k, m)
            if not render(k, m):
                return 1
        return 0
    finally:
        restore()
        print("[v2] 源码/资源已恢复", flush=True)


if __name__ == "__main__":
    sys.exit(main())
