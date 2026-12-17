#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""衡序艺术字 LOGO 真预览：临时把首页 LOGO 换成艺术字 PNG → Roborazzi 真渲染 → 恢复。
源图自带 alpha 通道（无需抠图）。不推云、不触发 CI、不出包。"""
import os, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
SHOTS = ROOT / "docs" / "design" / "screenshots"
DELIVER = Path("C:/Users/MyUser/WorkBuddy/2026-12-01-23-31-34/真预览_代码渲染/审稿_LOGO艺术字_20261210")
SRC_PNG = Path(r"C:\Users\MyUser\Desktop\衡序艺术字设计 (2) (1).png")

HOME = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensHome.kt"
RES_DIR = ROOT / "app/app/src/main/res/drawable-nodpi"
LOGO = RES_DIR / "hengxu_logo.png"
TMP_TEST = ROOT / "app/app/src/test/java/com/example/butler/ui/LogoSnapshotTest.kt"
BAK = ROOT / ".workbuddy/logo_preview_backup_20261210"
PREVIEW_PNG = SHOTS / "HomeLogoPreview.png"

TOOLCHAIN = Path("C:/Users/MyUser/.workbuddy/toolchain")
JDK = TOOLCHAIN / "jdk-17.0.21.1+2"
SDK = TOOLCHAIN / "android" / "sdk"

HOME_OLD = '            Text("衡序", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold, color = cs.primary)'
HOME_NEW = ('            androidx.compose.foundation.Image(\n'
            '                painter = androidx.compose.ui.res.painterResource(com.example.butler.R.drawable.hengxu_logo),\n'
            '                contentDescription = "衡序",\n'
            '                modifier = Modifier.height(76.dp)\n'
            '            )')

TMP_TEST_SRC = '''package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import com.example.butler.DarkColors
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
class LogoSnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    private fun demoTask(id: String, name: String, time: String) = LocalTask(
        id = id, name = name, time = time, enabled = true,
        repeatDays = emptyList(), category = "生活", advanceDays = 0
    )

    @Test
    fun homeLogoPreview_renderedFromRealCode() {
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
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
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/HomeLogoPreview.png")
    }
}
'''


def backup():
    BAK.mkdir(parents=True, exist_ok=True)
    shutil.copy2(HOME, BAK / "ScreensHome.kt")
    if LOGO.exists():
        shutil.copy2(LOGO, BAK / "hengxu_logo.png")


def restore():
    if (BAK / "ScreensHome.kt").exists():
        shutil.copy2(BAK / "ScreensHome.kt", HOME)
    # 恢复/删除 logo 资源（预览产物不留在真源码）
    if (BAK / "hengxu_logo.png").exists():
        shutil.copy2(BAK / "hengxu_logo.png", LOGO)
    elif LOGO.exists():
        LOGO.unlink()
    if TMP_TEST.exists():
        TMP_TEST.unlink()


def sub(path, old, new, label):
    s = path.read_text(encoding="utf-8")
    assert s.count(old) == 1, "%s: %d matches" % (label, s.count(old))
    path.write_text(s.replace(old, new, 1), encoding="utf-8")
    print("[logo-preview] OK", label, flush=True)


def apply():
    RES_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SRC_PNG, LOGO)
    TMP_TEST.write_text(TMP_TEST_SRC, encoding="utf-8")
    sub(HOME, HOME_OLD, HOME_NEW, "home logo -> image")


def render():
    env = os.environ.copy()
    env.update({
        "JAVA_HOME": str(JDK), "ANDROID_HOME": str(SDK), "ANDROID_SDK_ROOT": str(SDK),
        "PATH": str(JDK / "bin") + os.pathsep + env.get("PATH", ""),
    })
    gradlew = APP / ("gradlew.bat" if os.name == "nt" else "gradlew")
    cmd = [str(gradlew), ":app:testDebugUnitTest",
           "--tests", "com.example.butler.ui.LogoSnapshotTest",
           "--no-daemon", "--build-cache", "-Proborazzi.test.record=true",
           "-PgithubToken=", "-PgithubRepo=IUA970710/my-butler",
           "-PgiteeToken=", "-PgiteeRepo=iua970710/haodong-apk"]
    t0 = time.time()
    print("[logo-preview] 真渲染开始...", flush=True)
    rc = subprocess.run(cmd, cwd=str(APP), env=env, timeout=600).returncode
    print("[logo-preview] rc=%d 耗时=%ds" % (rc, int(time.time() - t0)), flush=True)
    if rc != 0:
        return False
    if not PREVIEW_PNG.is_file():
        print("[logo-preview] FAIL 未生成预览", flush=True)
        return False
    DELIVER.mkdir(parents=True, exist_ok=True)
    dst = DELIVER / "首页_LOGO艺术字.png"
    shutil.copy2(PREVIEW_PNG, dst)
    print("[logo-preview] -> %s" % dst, flush=True)
    return True


def main():
    backup()
    try:
        apply()
        return 0 if render() else 1
    finally:
        restore()
        print("[logo-preview] 源码已恢复", flush=True)


if __name__ == "__main__":
    sys.exit(main())
