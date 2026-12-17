#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导航与字体重构真预览（A178 已落地）：Roborazzi 真渲染首页+报告页。

用户 2026-12-10 敲定组合已真实写入源码：
  ①刷新留首页首行并放大（14sp/600+↻）；②「私人管家」删除，检查更新挪原位置并放大到 17sp/600；
  ③报告页顶栏删除检查更新与中间「数据报告」标识；④天气/ETF/机票/云端四页平级 Tab；
  ⑤财务统计拆两行居中；⑥提醒卡 B 版（21sp 标题 / 48×26 开关 / lift20+offset12）。

脚本不再临时改源码：直接渲染当前真源码，渲染完删临时测试。不推云、不触发 CI、不出包。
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
DELIVER = Path("C:/Users/MyUser/WorkBuddy/2026-12-01-23-31-34/真预览_代码渲染/审稿_导航字体重构_20261210")
TOOLCHAIN = Path("C:/Users/MyUser/.workbuddy/toolchain")
JDK = TOOLCHAIN / "jdk-17.0.21.1+2"
SDK = TOOLCHAIN / "android" / "sdk"

HOME = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensHome.kt"
RESULTS = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensResults.kt"
FULLPAGE_PNG = SHOTS / "HomeFullPage.png"
RESULTS_PNG = SHOTS / "ResultsNavReview.png"
TMP_TEST = ROOT / "app/app/src/test/java/com/example/butler/ui/ResultsNavSnapshotTest.kt"
BAK = ROOT / ".workbuddy/nav_review_backup_20261210"

# ===== 首页替换块 =====
HOME_BRAND_OLD = '''            Text("私人管家", style = MaterialTheme.typography.bodyMedium, color = cs.onSurfaceVariant)'''
HOME_BRAND_NEW = '''            Text("检查更新 ›", fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = cs.primary,
                modifier = Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.Center)
                    .clickable { onCheckUpdate() })'''

HOME_UPD_OLD = '''                Text(
                    "检查更新 ›",
                    style = MaterialTheme.typography.labelSmall, color = cs.primary,
                    modifier = Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.Center)
                        .clickable { onCheckUpdate() }.padding(horizontal = 8.dp)
                )
'''
HOME_UPD_NEW = ''''''

HOME_REFRESH_OLD = '''                Text(
                    if (loading) "同步中…" else "↻ 刷新",
                    style = MaterialTheme.typography.labelSmall,
                    color = cs.primary,
                    modifier = Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.Center)
                        .clickable { onRefresh() }.padding(horizontal = 4.dp)
                )'''
HOME_REFRESH_NEW = '''                Text(
                    if (loading) "同步中…" else "↻ 刷新",
                    fontSize = 14.sp, fontWeight = FontWeight.SemiBold,
                    color = cs.primary,
                    modifier = Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.Center)
                        .clickable { onRefresh() }.padding(horizontal = 4.dp)
                )'''

HOME_BTN_OLD = '''        Button(onClick = onOpenResults, modifier = Modifier.fillMaxWidth().heightIn(min = t.PrimaryBtnH),
            shape = RoundedCornerShape(t.PrimaryBtnRadius)) {
            Text("查看执行动态与报告")
        }
        Spacer(Modifier.height(t.PrimaryBtnGap))
        // P1 财务统计独立入口：不动既有报告 5 页 Pager 与通知跳转，零回归面。
        OutlinedButton(onClick = onOpenFinance, modifier = Modifier.fillMaxWidth().heightIn(min = t.PrimaryBtnH),
            shape = RoundedCornerShape(t.PrimaryBtnRadius)) {
            Text("财务统计（资产 · 投资净值）")
        }'''
HOME_BTN_NEW = '''        Button(onClick = onOpenResults, modifier = Modifier.fillMaxWidth().heightIn(min = t.PrimaryBtnH),
            shape = RoundedCornerShape(t.PrimaryBtnRadius)) {
            Text("查看执行动态与报告", fontSize = 17.sp, fontWeight = FontWeight.Bold)
        }
        Spacer(Modifier.height(t.PrimaryBtnGap))
        // 审稿预览：财务统计拆两行，均相对按钮左右边缘居中。
        OutlinedButton(onClick = onOpenFinance, modifier = Modifier.fillMaxWidth().heightIn(min = t.PrimaryBtnH),
            shape = RoundedCornerShape(t.PrimaryBtnRadius)) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text("财务统计", fontSize = 17.sp, fontWeight = FontWeight.Bold)
                Text("（资产 · 投资净值）", fontSize = 13.sp, fontWeight = FontWeight.Medium)
            }
        }'''

# ===== 报告页替换块 =====
RES_HEADER_OLD = '''            AppHeaderAction(
                text = if (checkingUpdate) "检查中…" else "检查更新",
                onClick = onCheckUpdate
            )
            // 【2026-11-28 用户指令】移除顶栏「刷新」按钮：报告页已有下拉刷新（带更新时间前进反馈），
            // 顶栏刷新只拉缓存不重算、意义重复，删掉减少误点。首页「↻ 刷新」与下拉刷新不受影响。'''
RES_HEADER_NEW = '''            // 审稿预览：全 APP 只留首页一个检查更新，报告页顶栏删除；中间「数据报告」标识不渲染。'''

RES_TABS_OLD = '''        // 顶层三 Tab：数据报告映射到当前报告子页（curPage 在 1..4 时保持，否则默认天气=页1）。
        TabRow(selectedTabIndex = topTab) {
            listOf("执行动态", "数据报告", "云端任务").forEachIndexed { i, label ->
                Tab(selected = topTab == i,
                    onClick = {
                        val target = when (i) {
                            0 -> 0
                            1 -> if (curPage in 1..3) curPage else 1
                            else -> 4
                        }
                        coroutineScope.launch { pagerState.animateScrollToPage(target) }
                    },
                    text = { Text(label) })
            }
        }
        // 报告子三 Tab（A79 取消返程独立 tab）：只在数据报告区显示，映射到 5 页里的 1/2/3。
        if (topTab == 1) {
            TabRow(selectedTabIndex = reportTab) {
                REPORT_LABELS.take(3).forEachIndexed { i, label ->
                    Tab(selected = reportTab == i,
                        onClick = { coroutineScope.launch { pagerState.animateScrollToPage(1 + i) } },
                        text = { Text(label) })
                }
            }
        }'''
RES_TABS_NEW = '''        // 审稿预览：四页平级横滑（天气日报/ETF看板/机票监控/云端任务），B 式带图标 tab + 下划线。
        // 视觉层替换；底层仍复用既有 5 页 Pager 的 1/2/3/4 页，执行动态页不再有 tab 指向。
        TabRow(selectedTabIndex = (curPage - 1).coerceIn(0, 3)) {
            listOf("☀天气日报", "▦ETF看板", "✈机票监控", "☁云端任务").forEachIndexed { i, label ->
                Tab(selected = curPage == i + 1,
                    onClick = { coroutineScope.launch { pagerState.animateScrollToPage(i + 1) } },
                    text = { Text(label, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, maxLines = 1) })
            }
        }'''


def backup():
    BAK.mkdir(parents=True, exist_ok=True)
    shutil.copy2(HOME, BAK / "ScreensHome.kt")
    shutil.copy2(RESULTS, BAK / "ScreensResults.kt")
    if FULLPAGE_PNG.is_file():
        shutil.copy2(FULLPAGE_PNG, BAK / "HomeFullPage.png")


def restore():
    shutil.copy2(BAK / "ScreensHome.kt", HOME)
    shutil.copy2(BAK / "ScreensResults.kt", RESULTS)
    if (BAK / "HomeFullPage.png").is_file():
        shutil.copy2(BAK / "HomeFullPage.png", FULLPAGE_PNG)
    if TMP_TEST.is_file():
        TMP_TEST.unlink()


def _sub(path, old, new, tag):
    s = path.read_text(encoding="utf-8")
    n = s.count(old)
    if n != 1:
        raise RuntimeError("%s 匹配 %d 次（预期 1），中止" % (tag, n))
    path.write_text(s.replace(old, new), encoding="utf-8")
    print("[nav-review] applied %s" % tag, flush=True)


TMP_TEST_SRC = '''package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import com.example.butler.DarkColors
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** 临时审稿快照：调用真实 ResultsScreen 渲染报告页导航头（渲染后由脚本删除）。 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class ResultsNavSnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    @Test
    fun resultsNav_renderedFromRealCode() {
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
            Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface)) {
                ResultsScreen(
                    tasks = emptyList(),
                    notices = emptyList(),
                    reports = emptyMap(),
                    loading = false,
                    onBack = {},
                    onDismissNotice = {},
                    onClearNotices = {},
                    onEditCloud = {},
                    onDeleteCloud = {},
                    onAddCloud = {},
                    onTestNotice = {},
                    onCheckUpdate = {},
                    initialReportTab = 0,
                    jumpToken = 0
                )
            }
            }
        }
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/ResultsNavReview.png")
    }
}
'''

RES_IMPORT_OLD = 'import androidx.compose.ui.unit.dp'
RES_IMPORT_NEW = 'import androidx.compose.ui.unit.dp\nimport androidx.compose.ui.unit.sp'


def apply_changes():
    # A178（2026-12-10）已把原审稿组合真实落地：首页检查更新 17sp/600、刷新 14sp/600、
    # 财务统计两行、报告页四页 Tab、删除执行动态与报告页检查更新。
    # 脚本现仅用真源码复渲染当前状态；后续若再审稿，改下方 *_NEW 常量即可继续走同源流程。
    TMP_TEST.write_text(TMP_TEST_SRC, encoding="utf-8")


def render():
    env = os.environ.copy()
    env.update({
        "JAVA_HOME": str(JDK), "ANDROID_HOME": str(SDK), "ANDROID_SDK_ROOT": str(SDK),
        "PATH": str(JDK / "bin") + os.pathsep + env.get("PATH", ""),
    })
    gradlew = APP / ("gradlew.bat" if os.name == "nt" else "gradlew")
    cmd = [str(gradlew), ":app:testDebugUnitTest",
           "--tests", "com.example.butler.ui.HomeFullPageSnapshotTest",
           "--tests", "com.example.butler.ui.ResultsNavSnapshotTest",
           "--no-daemon", "--build-cache", "-Proborazzi.test.record=true",
           "-PgithubToken=", "-PgithubRepo=IUA970710/my-butler",
           "-PgiteeToken=", "-PgiteeRepo=iua970710/haodong-apk"]
    t0 = time.time()
    print("[nav-review] 开始真渲染（Roborazzi）...", flush=True)
    rc = subprocess.run(cmd, cwd=str(APP), env=env, timeout=600).returncode
    print("[nav-review] rc=%d 耗时=%ds" % (rc, int(time.time() - t0)), flush=True)
    if rc != 0:
        return False
    for src, name in ((FULLPAGE_PNG, "首页_导航字体.png"),
                      (RESULTS_PNG, "报告页_四页导航.png")):
        if not src.is_file():
            print("[nav-review] FAIL 未生成 %s" % src.name, flush=True)
            return False
        DELIVER.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, DELIVER / name)
        print("[nav-review] -> %s" % (DELIVER / name), flush=True)
    return True


def main():
    backup()
    try:
        apply_changes()
        ok = render()
        return 0 if ok else 1
    finally:
        restore()
        print("[nav-review] 源码已恢复到原始状态", flush=True)


if __name__ == "__main__":
    sys.exit(main())
