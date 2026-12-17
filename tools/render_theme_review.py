#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""APP 整体配色审稿真预览（2026-12-10）。

临时替换真源码里的颜色令牌（MainTheme / AppChrome / HomeCardTokens /
FinanceTokens / ScreensHome / ScreensFinance / ReportTheme）与首页 LOGO，
Roborazzi 真渲染首页 / 财务统计 / 报告页三屏，try/finally 恢复全部源码。
不推云、不触发 CI、不出包、不改任何业务逻辑。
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
SHOTS = ROOT / "docs" / "design" / "screenshots"
DELIVER = Path("C:/Users/MyUser/WorkBuddy/2026-12-01-23-31-34/真预览_代码渲染/审稿_整体配色_20261210")
BAK = ROOT / ".workbuddy/theme_preview_backup_20261210"
SRC_LOGO = Path(r"C:\Users\MyUser\Desktop\衡序艺术字设计 (2) (1).png")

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
TMP_TEST = ROOT / "app/app/src/test/java/com/example/butler/ui/ThemePaletteSnapshotTest.kt"

TOOLCHAIN = Path("C:/Users/MyUser/.workbuddy/toolchain")
JDK = TOOLCHAIN / "jdk-17.0.21.1+2"
SDK = TOOLCHAIN / "android" / "sdk"

SOURCE_FILES = (MAIN, CHROME, HOME_TOK, FIN_TOK, HOME, RESULTS, FIN, REPORT)
TMP_SHOTS = ("ThemeReviewHome.png", "ThemeReviewFinance.png", "ThemeReviewResults.png")

# ---------- 三版 + 浅色一版：全部为中性灰阶 + 深宝石红/银，涨跌语义色保持不动 ----------
VARIANTS = {
    "A": {
        "name": "银灰红宝石",
        "scheme": "DarkColors",
        "dark": dict(
            bg="121316", surface="1B1D21", variant="23262B", primary="9E2437",
            fill="9E2437", on_primary="FFFFFF", pc="351D24", opc="F0D6DA",
            text="ECEDEF", muted="9BA1A6", border="3A3E45", accent_text="F08A98",
            toggle_off="566068", item="17191D", sheet="15171A", key="212429",
            key_border="3B4047", category="C97582", fin_btn="2A232A",
            fin_neutral="292D33", fin_neutral2="2A3035", report_active="382228",
            light_bg="F5F5F3", light_surface="FFFFFF", light_variant="EDEDEC",
            light_text="1B1D21", light_muted="5F656B", light_border="DADBDC",
        ),
        "light": dict(
            bg="F5F5F3", surface="FFFFFF", variant="EDEDEC", primary="8E1C2E",
            fill="8E1C2E", on_primary="FFFFFF", pc="F4DFE3", opc="351D24", text="1B1D21",
            muted="5F656B", border="DADBDC", accent_text="8E1C2E",
        ),
    },
    "B": {
        "name": "枪灰冷银",
        "scheme": "DarkColors",
        "dark": dict(
            bg="0E1012", surface="171A1D", variant="202429", primary="B9C0C5",
            fill="B9C0C5", on_primary="121518", pc="292F34", opc="E4E8EA",
            text="E3E7E9", muted="9BA3A8", border="363D43", accent_text="E97C8B",
            toggle_off="555C61", item="131619", sheet="141719", key="20252A",
            key_border="3A4249", category="C45C6B", fin_btn="292F34",
            fin_neutral="252A2F", fin_neutral2="262C32", report_active="302329",
            light_bg="F4F5F5", light_surface="FFFFFF", light_variant="EBEEF0",
            light_text="16191B", light_muted="5B6368", light_border="D9DEE1",
        ),
        "light": dict(
            bg="F4F5F5", surface="FFFFFF", variant="EBEEF0", primary="5F676D",
            fill="5F676D", on_primary="FFFFFF", pc="E6EAEC", opc="16191B", text="16191B",
            muted="5B6368", border="D9DEE1", accent_text="9E1E30",
        ),
    },
    "C": {
        "name": "石墨酒红",
        "scheme": "DarkColors",
        "dark": dict(
            bg="171518", surface="211E22", variant="2B272C", primary="B04752",
            fill="B04752", on_primary="FFFFFF", pc="3A2328", opc="F2D9DA",
            text="F0EAE8", muted="A99FA1", border="40383D", accent_text="F2A0A6",
            toggle_off="64595C", item="1C191D", sheet="1B181C", key="292428",
            key_border="453B41", category="D7828B", fin_btn="33252A",
            fin_neutral="2E282D", fin_neutral2="302A2F", report_active="3B252A",
            light_bg="F7F3F2", light_surface="FFFFFF", light_variant="F0E9E8",
            light_text="221D20", light_muted="6B6063", light_border="E2D8D8",
        ),
        "light": dict(
            bg="F7F3F2", surface="FFFFFF", variant="F0E9E8", primary="9A3542",
            fill="9A3542", on_primary="FFFFFF", pc="F4E3E3", opc="3A2328", text="221D20",
            muted="6B6063", border="E2D8D8", accent_text="9A3542",
        ),
    },
}
VARIANTS["A浅色"] = dict(VARIANTS["A"], scheme="LightColors")
DELIVER_NAMES = {
    "A": "A_银灰红宝石", "B": "B_枪灰冷银", "C": "C_石墨酒红", "A浅色": "A浅色_银灰红宝石"
}


def subn(path, pattern, repl, tag, count=1):
    s = path.read_text(encoding="utf-8")
    s2, n = re.subn(pattern, repl, s, count=count, flags=re.S)
    if n != count:
        raise RuntimeError("%s: 匹配 %d 次（预期 %d）" % (tag, n, count))
    path.write_text(s2, encoding="utf-8")
    print("[theme-review] applied", tag, flush=True)


def hexc(v):
    return "Color(0xFF%s)" % v.upper()


def scheme_block(kind, c, indent=""):
    fn = "lightColorScheme" if kind == "light" else "darkColorScheme"
    return (
        "%sinternal val %s = %s(\n"
        "%s    primary = %s,\n"
        "%s    onPrimary = %s,\n"
        "%s    secondary = %s,\n"
        "%s    primaryContainer = %s,\n"
        "%s    onPrimaryContainer = %s,\n"
        "%s    background = %s,\n"
        "%s    onBackground = %s,\n"
        "%s    surface = %s,\n"
        "%s    onSurface = %s,\n"
        "%s    surfaceVariant = %s,\n"
        "%s    onSurfaceVariant = %s,\n"
        "%s    error = %s\n"
        "%s)"
    ) % (
        indent, "LightColors" if kind == "light" else "DarkColors", fn,
        indent, hexc(c["primary"]),
        indent, hexc(c["on_primary"]),
        indent, hexc(c["accent_text"]),
        indent, hexc(c["pc"]),
        indent, hexc(c["opc"]),
        indent, hexc(c["bg"]),
        indent, hexc(c["text"]),
        indent, hexc(c["surface"]),
        indent, hexc(c["text"]),
        indent, hexc(c["variant"]),
        indent, hexc(c["muted"]),
        indent, "Color(0xFFC0554A)" if kind == "light" else "Color(0xFFE07A6A)",
        indent,
    )


def tmp_test_src(scheme):
    return '''package com.example.butler.ui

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

/** 临时配色审稿快照：真实 Compose 组件，非手绘假图。 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class ThemePaletteSnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val scheme = __SCHEME__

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
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/ThemeReviewHome.png")
    }

    @Test
    fun themeFinance() {
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) { FinanceScreen(onBack = {}) }
        }
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/ThemeReviewFinance.png")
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
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/ThemeReviewResults.png")
    }
}
'''.replace("__SCHEME__", scheme)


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
    for name in TMP_SHOTS:
        p = SHOTS / name
        if p.is_file():
            p.unlink()


def apply_variant(key):
    v = VARIANTS[key]
    d = v["dark"]
    l = v["light"]

    subn(MAIN, r"internal val LightColors = lightColorScheme\(.*?\n\)",
         scheme_block("light", l), "MainTheme LightColors")
    subn(MAIN, r"internal val DarkColors = darkColorScheme\(.*?\n\)",
         scheme_block("dark", d), "MainTheme DarkColors")

    subn(CHROME, r"val DarkAction = Color\(0xFF[0-9A-F]{6}\)",
         "val DarkAction = " + hexc(d["accent_text"]), "AppChrome DarkAction")
    subn(CHROME, r"val LightAction = Color\(0xFF[0-9A-F]{6}\)",
         "val LightAction = " + hexc(l["accent_text"]), "AppChrome LightAction")

    for token, val in (("EditBg", d["pc"]), ("EditFg", d["accent_text"]),
                       ("EditBorder", d["accent_text"])):
        subn(HOME_TOK, r"val %s = Color\(0xFF[0-9A-F]{6}\)" % token,
             "val %s = %s" % (token, hexc(val)), "HomeCardTokens " + token)

    subn(HOME, r'CATEGORY_COLORS = mapOf\("居住" to "#[0-9A-Fa-f]{6}"',
         'CATEGORY_COLORS = mapOf("居住" to "#%s"' % d["category"], "home category color")
    # 文字用提亮红（cs.primary），实心按钮/开关用深宝石红（fill），避免深底文字对比不足。
    subn(HOME, r"containerColor = cs\.primary,",
         "containerColor = androidx.compose.ui.graphics.Color(0xFF%s)," % d["fill"],
         "home primary button fill")
    subn(HOME, r"if \(task\.enabled\) cs\.primary else androidx\.compose\.ui\.graphics\.Color\(0xFF6B7A76\)",
         "if (task.enabled) androidx.compose.ui.graphics.Color(0xFF%s) else androidx.compose.ui.graphics.Color(0xFF%s)"
         % (d["fill"], d["toggle_off"]), "home toggle fill")
    # 文字统一走 secondary（提亮红/银），实心填充仍走 primary（深宝石红/金属银）。
    subn(HOME, r"color = cs\.primary", "color = cs.secondary", "home text to secondary", count=9)
    subn(HOME, r"color = MaterialTheme\.colorScheme\.primary",
         "color = MaterialTheme.colorScheme.secondary", "home section title to secondary")
    subn(RESULTS, r"color = cs\.primary", "color = cs.secondary", "results text to secondary")

    for token, val in (("Bg", d["bg"]), ("Card", d["surface"]), ("Item", d["item"]),
                       ("Line", d["border"]), ("Txt", d["text"]), ("Sub", d["muted"]),
                       ("Acc", d["accent_text"]), ("EditorSheetBg", d["sheet"]),
                       ("EditorKeyBg", d["key"]), ("EditorKeyBorder", d["key_border"]),
                       ("EditorConfirmBorder", d["accent_text"])):
        subn(FIN_TOK, r"val %s = Color\(0xFF[0-9A-F]{6}\)" % token,
             "val %s = %s" % (token, hexc(val)), "FinanceTokens " + token)

    fin_map = {
        "232C2F": d["border"], "243630": d["fin_btn"], "233038": d["fin_neutral"],
        "2A3540": d["fin_neutral2"],
    }
    for old, new in fin_map.items():
        subn(FIN, r"Color\(0xFF%s\)" % old, hexc(new), "ScreensFinance " + old)

    report_map = {
        "14191D": d["bg"], "1D2429": d["surface"], "E6EBE9": d["text"],
        "93A09D": d["muted"], "3A4249": d["border"],
        "314C43": d["report_active"], "F7FAF5": d["light_bg"],
        "FFFFFF": d["light_surface"], "5A665E": d["light_muted"],
        "E4E9F0": d["light_border"], "D8DEE2": d["light_border"],
        "E7F2ED": d["light_surface"], "2C3630": d["light_text"],
    }
    for old, new in report_map.items():
        subn(REPORT, "#" + old, "#" + new, "ReportTheme #" + old)

    # 顶栏 LOGO 用用户提供的艺术字（与已交付 LOGO 预览同一临时处理，未落地上线）
    RES_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SRC_LOGO, LOGO)
    home_old = '            Text("衡序", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold, color = cs.secondary)'
    home_new = ('            androidx.compose.foundation.Image(\n'
                '                painter = androidx.compose.ui.res.painterResource(com.example.butler.R.drawable.hengxu_logo),\n'
                '                contentDescription = "衡序",\n'
                '                modifier = Modifier.height(76.dp)\n'
                '            )')
    s = HOME.read_text(encoding="utf-8")
    assert s.count(home_old) == 1, "home logo anchor missing"
    HOME.write_text(s.replace(home_old, home_new, 1), encoding="utf-8")

    TMP_TEST.write_text(tmp_test_src(v["scheme"]), encoding="utf-8")


def render(key):
    env = os.environ.copy()
    env.update({
        "JAVA_HOME": str(JDK), "ANDROID_HOME": str(SDK), "ANDROID_SDK_ROOT": str(SDK),
        "PATH": str(JDK / "bin") + os.pathsep + env.get("PATH", ""),
    })
    gradlew = APP / ("gradlew.bat" if os.name == "nt" else "gradlew")
    cmd = [str(gradlew), ":app:testDebugUnitTest",
           "--tests", "com.example.butler.ui.ThemePaletteSnapshotTest",
           "--no-daemon", "--no-configuration-cache", "-Proborazzi.test.record=true",
           "-PgithubToken=", "-PgithubRepo=IUA970710/my-butler",
           "-PgiteeToken=", "-PgiteeRepo=iua970710/haodong-apk"]
    t0 = time.time()
    print("[theme-review] Roborazzi 真渲染 %s ..." % key, flush=True)
    rc = subprocess.run(cmd, cwd=str(APP), env=env, timeout=600).returncode
    print("[theme-review] %s rc=%d 耗时=%ds" % (key, rc, int(time.time() - t0)), flush=True)
    if rc != 0:
        return False
    DELIVER.mkdir(parents=True, exist_ok=True)
    prefix = DELIVER_NAMES[key]
    for src, suffix in zip(TMP_SHOTS, ("首页", "财务统计", "报告页")):
        if not (SHOTS / src).is_file():
            print("[theme-review] FAIL 未生成 %s" % src, flush=True)
            return False
        shutil.copy2(SHOTS / src, DELIVER / ("%s_%s.png" % (prefix, suffix)))
        print("[theme-review] -> %s_%s.png" % (prefix, suffix), flush=True)
    return True


def main():
    keys = sys.argv[1:] or list(VARIANTS)
    bad = [k for k in keys if k not in VARIANTS]
    if bad:
        print("未知版本: %s" % bad)
        return 2
    backup()
    try:
        for key in keys:
            restore()
            apply_variant(key)
            if not render(key):
                return 1
        return 0
    finally:
        restore()
        print("[theme-review] 源码/资源已恢复", flush=True)


if __name__ == "__main__":
    sys.exit(main())
