#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据看板 / 三页导航 / 云端任务入口 真预览。

临时改真源码（前三项提速 + 按钮改名居中放大 + 三 Tab + 云端任务仅卡片入口）
→ Roborazzi 真渲染首页 / 报告页 / 云端任务页 → try/finally 恢复源码 + 删临时测试。
不推云、不触发 CI、不出包。
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
SHOTS = ROOT / "docs" / "design" / "screenshots"
DELIVER = Path("C:/Users/MyUser/WorkBuddy/2026-12-01-23-31-34/真预览_代码渲染/审稿_字间距表头_20261210")

# 三版：按钮字间距 / 三 Tab 字号（MD3 Label Large 正 tracking + Ant Design 中文按钮加空格的借鉴）
VARIANTS = {
    "A": {"btn": "0.5.sp", "tab": "13.sp", "tag": "A_05sp_13sp"},
    "B": {"btn": "1.sp", "tab": "14.sp", "tag": "B_1sp_14sp"},
    "C": {"btn": "1.5.sp", "tab": "15.sp", "tag": "C_15sp_15sp"},
}
TOOLCHAIN = Path("C:/Users/MyUser/.workbuddy/toolchain")
JDK = TOOLCHAIN / "jdk-17.0.21.1+2"
SDK = TOOLCHAIN / "android" / "sdk"

HOME = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensHome.kt"
RESULTS = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensResults.kt"
MAIN = ROOT / "app/app/src/main/java/com/example/butler/MainActivity.kt"
SYNC = ROOT / "app/app/src/main/java/com/example/butler/CloudSync.kt"
TMP_TEST = ROOT / "app/app/src/test/java/com/example/butler/ui/DashboardNavSnapshotTest.kt"
BAK = ROOT / ".workbuddy/dashboard_preview_backup_20261210"

HOME_PNG = SHOTS / "HomeFullPage.png"
DASH_PNG = SHOTS / "ResultsDashboardReview.png"
CLOUD_PNG = SHOTS / "ResultsCloudEntryReview.png"

# ========== 首页：两个按钮改成四字、加粗放大、显式居中 ==========
HOME_BTN_OLD = '''        Button(onClick = onOpenResults, modifier = Modifier.fillMaxWidth().heightIn(min = t.PrimaryBtnH),
            shape = RoundedCornerShape(t.PrimaryBtnRadius)) {
            Text("查看执行动态与报告", fontSize = 17.sp, fontWeight = FontWeight.Bold)
        }
        Spacer(Modifier.height(t.PrimaryBtnGap))
        // A178：财务统计拆两行，两行都相对按钮左右边缘居中。
        OutlinedButton(onClick = onOpenFinance, modifier = Modifier.fillMaxWidth().heightIn(min = t.PrimaryBtnH),
            shape = RoundedCornerShape(t.PrimaryBtnRadius)) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text("财务统计", fontSize = 17.sp, fontWeight = FontWeight.Bold)
                Text("（资产 · 投资净值）", fontSize = 13.sp, fontWeight = FontWeight.Medium)
            }
        }'''
HOME_BTN_NEW = '''        Button(onClick = onOpenResults, modifier = Modifier.fillMaxWidth().heightIn(min = t.PrimaryBtnH),
            shape = RoundedCornerShape(t.PrimaryBtnRadius)) {
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                Text("数据看板", fontSize = 20.sp, fontWeight = FontWeight.Bold, letterSpacing = __SPACING__)
            }
        }
        Spacer(Modifier.height(t.PrimaryBtnGap))
        OutlinedButton(onClick = onOpenFinance, modifier = Modifier.fillMaxWidth().heightIn(min = t.PrimaryBtnH),
            shape = RoundedCornerShape(t.PrimaryBtnRadius)) {
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                Text("财务统计", fontSize = 20.sp, fontWeight = FontWeight.Bold, letterSpacing = __SPACING__)
            }
        }'''

# ========== 报告页：三 Tab，云端任务不进 TabRow ==========
RES_TABS_OLD = '''        // A178（2026-12-10 用户拍板）：删「执行动态」入口与「数据报告」中间层，
        // 天气/ETF/机票/云端四页平级横滑，单层 TabRow 带图标 + 青绿下划线。
        // 底层仍复用既有 5 页 Pager 的 1/2/3/4 页；页0 执行动态保留代码但不再有入口且不可滑达。
        TabRow(selectedTabIndex = (curPage - 1).coerceIn(0, 3)) {
            listOf("☀天气日报", "▦ETF看板", "✈机票监控", "☁云端任务").forEachIndexed { i, label ->
                Tab(selected = curPage == i + 1,
                    onClick = { coroutineScope.launch { pagerState.animateScrollToPage(i + 1) } },
                    text = { Text(label, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, maxLines = 1) })
            }
        }'''
RES_TABS_NEW = '''        // 审稿预览：天气/ETF/机票三页平级横滑；云端任务页只由首页统计卡直达，整条 TabRow 不渲染。
        if (curPage in 1..3) {
            TabRow(selectedTabIndex = curPage - 1) {
                listOf("☀天气日报", "▦ETF看板", "✈机票监控").forEachIndexed { i, label ->
                    Tab(selected = curPage == i + 1,
                        onClick = { coroutineScope.launch { pagerState.animateScrollToPage(i + 1) } },
                        text = { Text(label, fontSize = __TAB_SP__, fontWeight = FontWeight.SemiBold, maxLines = 1) })
                }
            }
        }'''

RES_SWIPE_OLD = '    val target = (page + dir).coerceIn(1, 4)'
RES_SWIPE_NEW = '    val target = (page + dir).coerceIn(1, 3)'

RES_LOADING_OLD = '''            if (loading) {
                Box(
                    Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface.copy(alpha = 0.5f)),
                    contentAlignment = Alignment.Center
                ) { CircularProgressIndicator() }
            }
'''
RES_LOADING_NEW = ''

POOL_OLD = '    val webPool = remember { WebViewPool(context) }'
POOL_NEW = '''    var firstFrame by remember { mutableStateOf(false) }
    val webPool = remember { WebViewPool(context, onFirstFrame = { firstFrame = true }) }'''

RES_CALL_OLD = '''                        refreshing = reportRefreshing,'''
RES_CALL_NEW = '''                        refreshing = reportRefreshing,
                        firstFrame = firstFrame,'''

REPORT_SIG_OLD = '''    onSwipePage: (Int) -> Unit,
    refreshing: Boolean = false,
    refreshEnabled: Boolean = true,
    onRefresh: () -> Unit = {}
) {'''
REPORT_SIG_NEW = '''    onSwipePage: (Int) -> Unit,
    refreshing: Boolean = false,
    refreshEnabled: Boolean = true,
    onRefresh: () -> Unit = {},
    firstFrame: Boolean = false
) {'''

REPORT_WARM_OLD = '''    // 首次进入先加载当前 key，随后 0ms 立刻预热其余页（A126：600ms 人为等待会让
    // 快速横滑过去的那页还没 loadUrl，出现空档）。delay(0L) 只是让首帧先渲染，
    // 仍走协程、composable 离开自动取消，杜绝销毁后 loadUrl 闪退。
    LaunchedEffect(Unit) {
        reports[activeKey]?.let { pool.get(activeKey, it) }
        delay(0L)
        REPORT_KEYS.forEach { k -> reports[k]?.let { pool.get(k, it) } }
    }
    // 内容更新（云端拉取新报告）时刷新池内 URI，webPool 内部只在 uri 变化时 loadUrl。
    LaunchedEffect(reports) {
        REPORT_KEYS.forEach { k -> reports[k]?.let { pool.get(k, it) } }
    }'''
REPORT_WARM_NEW = '''    // 首屏优先：先只加载当前报告；首帧回调到达后再预热其余页。
    // A126「快速横滑不空档」由首帧后立刻预热保证，658KB 并发不再压在首帧路径。
    LaunchedEffect(reports, activeKey, firstFrame) {
        reports[activeKey]?.let { pool.get(activeKey, it) }
        if (firstFrame) REPORT_KEYS.forEach { k -> reports[k]?.let { pool.get(k, it) } }
    }'''

# ========== 提速 1：缓存报告 URI 同步上屏 ==========
SYNC_FN_OLD = '    private fun cachedReports(degraded: Boolean = false): Map<String, String> = mapOf('
SYNC_FN_NEW = '    internal fun cachedReports(degraded: Boolean = false): Map<String, String> = mapOf('
MAIN_REPORTS_OLD = '        var reports by remember { mutableStateOf<Map<String, String>>(emptyMap()) }'
MAIN_REPORTS_NEW = '        var reports by remember { mutableStateOf<Map<String, String>>(sync.cachedReports()) }'

TMP_TEST_SRC = '''package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import com.example.butler.DarkColors
import com.example.butler.data.CloudData
import com.example.butler.data.CloudTask
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** 临时审稿快照：真实 ResultsScreen 渲染三页导航 / 首页统计卡直达的云端任务页。 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class DashboardNavSnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    private fun cachedReports(ctx: android.content.Context) = mapOf(
        "weather" to CloudData.cachedReportUri(ctx, "weather"),
        "etf" to CloudData.cachedReportUri(ctx, "etf"),
        "flight" to CloudData.cachedReportUri(ctx, "flight")
    )

    private fun cloudTasks() = listOf(
        CloudTask(id = "weather", name = "骑行+居家天气日报", enabled = true, cron = "35 8 * * *"),
        CloudTask(id = "etf", name = "ETF合计看板每日更新", enabled = true, cron = "30 8 * * *"),
        CloudTask(id = "flight", name = "机票监控·日间（三航司横评）", enabled = true, cron = "0 14 * * *")
    )

    private fun setResults(initialTab: Int, tasks: List<CloudTask>) {
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface)) {
                    val ctx = LocalContext.current
                    ResultsScreen(
                        tasks = tasks,
                        notices = emptyList(),
                        reports = cachedReports(ctx),
                        loading = false,
                        onBack = {},
                        onDismissNotice = {},
                        onClearNotices = {},
                        onEditCloud = {},
                        onDeleteCloud = {},
                        onAddCloud = {},
                        onTestNotice = {},
                        onCheckUpdate = {},
                        initialTab = initialTab,
                        jumpToken = 0
                    )
                }
            }
        }
    }

    @Test
    fun dashboard_renderedFromRealCode() {
        setResults(initialTab = -1, tasks = emptyList())
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/ResultsDashboardReview.png")
    }

    @Test
    fun cloudEntry_renderedFromRealCode() {
        setResults(initialTab = 2, tasks = cloudTasks())
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/ResultsCloudEntryReview.png")
    }
}
'''


def backup():
    BAK.mkdir(parents=True, exist_ok=True)
    for p, name in ((HOME, "ScreensHome.kt"), (RESULTS, "ScreensResults.kt"),
                    (MAIN, "MainActivity.kt"), (SYNC, "CloudSync.kt")):
        shutil.copy2(p, BAK / name)
    for p, name in ((HOME_PNG, "HomeFullPage.png"), (DASH_PNG, "ResultsDashboardReview.png"),
                    (CLOUD_PNG, "ResultsCloudEntryReview.png")):
        if p.is_file():
            shutil.copy2(p, BAK / name)


def restore():
    for p, name in ((HOME, "ScreensHome.kt"), (RESULTS, "ScreensResults.kt"),
                    (MAIN, "MainActivity.kt"), (SYNC, "CloudSync.kt")):
        shutil.copy2(BAK / name, p)
    for p, name in ((HOME_PNG, "HomeFullPage.png"), (DASH_PNG, "ResultsDashboardReview.png"),
                    (CLOUD_PNG, "ResultsCloudEntryReview.png")):
        if (BAK / name).is_file():
            shutil.copy2(BAK / name, p)
    if TMP_TEST.is_file():
        TMP_TEST.unlink()


def _sub(path, old, new, tag):
    s = path.read_text(encoding="utf-8")
    n = s.count(old)
    if n != 1:
        raise RuntimeError("%s 匹配 %d 次（预期 1），中止" % (tag, n))
    path.write_text(s.replace(old, new), encoding="utf-8")
    print("[dashboard-review] applied %s" % tag, flush=True)


def apply_changes(v):
    vcfg = VARIANTS[v]
    home_btn_new = HOME_BTN_NEW.replace("__SPACING__", vcfg["btn"])
    tabs_new = RES_TABS_NEW.replace("__TAB_SP__", vcfg["tab"])
    TMP_TEST.write_text(TMP_TEST_SRC, encoding="utf-8")
    _sub(HOME, HOME_BTN_OLD, home_btn_new, "home buttons")
    _sub(RESULTS, RES_TABS_OLD, tabs_new, "results 3 tabs")
    _sub(RESULTS, RES_SWIPE_OLD, RES_SWIPE_NEW, "swipe clamp 1..3")
    _sub(RESULTS, RES_LOADING_OLD, RES_LOADING_NEW, "remove fullscreen loading")
    _sub(RESULTS, POOL_OLD, POOL_NEW, "pool first-frame callback")
    _sub(RESULTS, RES_CALL_OLD, RES_CALL_NEW, "pass firstFrame")
    _sub(RESULTS, REPORT_SIG_OLD, REPORT_SIG_NEW, "ReportPage param")
    _sub(RESULTS, REPORT_WARM_OLD, REPORT_WARM_NEW, "first-frame prewarm")
    _sub(SYNC, SYNC_FN_OLD, SYNC_FN_NEW, "cachedReports internal")
    _sub(MAIN, MAIN_REPORTS_OLD, MAIN_REPORTS_NEW, "sync cached reports")


def render(v):
    env = os.environ.copy()
    env.update({
        "JAVA_HOME": str(JDK), "ANDROID_HOME": str(SDK), "ANDROID_SDK_ROOT": str(SDK),
        "PATH": str(JDK / "bin") + os.pathsep + env.get("PATH", ""),
    })
    gradlew = APP / ("gradlew.bat" if os.name == "nt" else "gradlew")
    cmd = [str(gradlew), ":app:testDebugUnitTest",
           "--tests", "com.example.butler.ui.HomeFullPageSnapshotTest",
           "--tests", "com.example.butler.ui.DashboardNavSnapshotTest",
           "--no-daemon", "--build-cache", "-Proborazzi.test.record=true",
           "-PgithubToken=", "-PgithubRepo=IUA970710/my-butler",
           "-PgiteeToken=", "-PgiteeRepo=iua970710/haodong-apk"]
    t0 = time.time()
    print("[dashboard-review] 开始真渲染（Roborazzi）...", flush=True)
    rc = subprocess.run(cmd, cwd=str(APP), env=env, timeout=600).returncode
    print("[dashboard-review] rc=%d 耗时=%ds" % (rc, int(time.time() - t0)), flush=True)
    if rc != 0:
        return False
    tag = VARIANTS[v]["tag"]
    pairs = ((HOME_PNG, "首页_数据看板财务统计_%s.png" % tag),
             (DASH_PNG, "报告页_三页导航_%s.png" % tag),
             (CLOUD_PNG, "云端任务页_统计卡入口.png"))  # 云端页三版一致，只出一次
    for src, name in pairs:
        if name.startswith("云端") and v != "A":
            continue
        if not src.is_file():
            print("[dashboard-review] FAIL 未生成 %s" % src.name, flush=True)
            return False
        DELIVER.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, DELIVER / name)
        print("[dashboard-review] -> %s" % (DELIVER / name), flush=True)
    return True


def main():
    backup()
    try:
        for v in VARIANTS:
            restore()  # 每版从干净源码开始
            apply_changes(v)
            ok = render(v)
            if not ok:
                return 1
        return 0
    finally:
        restore()
        print("[dashboard-review] 源码已恢复到原始状态", flush=True)


if __name__ == "__main__":
    sys.exit(main())
