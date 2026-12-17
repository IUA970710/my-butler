#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地一键 UI 预览：改完代码立刻出真机级 PNG，全程不碰 CI / 不推送 / 不出包。

背景（2026-12-09 用户核心诉求：提升迭代效率）：
  用户指出"每次预览都触发 CI 要 5 分钟，那和真机验证差不多，预览没意义"。
  根因是把「看预览」和「CI 门禁」混成一个动作。看预览只需本地 Roborazzi 渲染，
  CI 门禁是出包时一次性保险，两者必须解耦。

效率关键：
  1) 保留 Gradle daemon（不加 --no-daemon）—— JVM 常驻热启动，首次约 30s，
     之后每次改代码增量渲染通常 5~15s（缓存命中时更快）；
  2) 只跑 HomeCardSnapshotTest 一个测试类，不跑全量守卫 / 不编译整包 APK；
  3) record 模式直接出新图，不做 verify 比对（比对留给 CI）；
  4) 出图后自动同步到工作区交付目录，present_files 直接可见。

工具链位置（与 local_compile_gate.py 一致，不入库）：
  JDK:  C:/Users/MyUser/.workbuddy/toolchain/jdk-17.0.21.1+2
  SDK:  C:/Users/MyUser/.workbuddy/toolchain/android/sdk

用法：
  python tools/quick_preview.py                 # 渲染全部 3 张预览
  python tools/quick_preview.py --only actions  # 只渲染编辑/删除按钮（最快）
  python tools/quick_preview.py --only workspace
  python tools/quick_preview.py --only task
  python tools/quick_preview.py --no-sync       # 不同步到工作区交付目录
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
TOOLCHAIN = Path("C:/Users/MyUser/.workbuddy/toolchain")
JDK = TOOLCHAIN / "jdk-17.0.21.1+2"
SDK = TOOLCHAIN / "android" / "sdk"
SHOTS = ROOT / "docs" / "design" / "screenshots"
DELIVER = Path("C:/Users/MyUser/WorkBuddy/2026-12-01-23-31-34/真预览_代码渲染")

TESTS = {
    "actions": "com.example.butler.ui.HomeCardSnapshotTest.cardEditDeleteActions_renderedFromRealCode",
    "workspace": "com.example.butler.ui.HomeCardSnapshotTest.workspaceStatsAndButtons_renderedFromRealCode",
    "task": "com.example.butler.ui.HomeCardSnapshotTest.fullLocalTaskCard_renderedFromRealCode",
    "cloud": "com.example.butler.ui.HomeCardSnapshotTest.cloudTaskCard_renderedFromRealCode",
    "cloudedit": "com.example.butler.ui.HomeCardSnapshotTest.cloudTaskEditScreen_renderedFromRealCode",
    "wheel": "com.example.butler.ui.HomeCardSnapshotTest.wheelTimePicker_renderedFromRealCode",
    "appstate": "com.example.butler.ui.HomeCardSnapshotTest.appStateView_renderedFromRealCode",
    "cursor": "com.example.butler.ui.FinanceCursorSnapshotTest.amountCursor_renderedFromRealCode",
}
PNGS = {
    "actions": "HomeCard_actions.png",
    "workspace": "HomeCard_workspace.png",
    "task": "HomeCard_task.png",
    "cloud": "HomeCard_cloud.png",
    "cloudedit": "CloudTaskEdit_dark.png",
    "wheel": "WheelTimePicker_dark.png",
    "appstate": "AppStateView_dark.png",
    "cursor": "FinanceCursor.png",
}


def available() -> bool:
    return JDK.is_dir() and (JDK / "bin" / "java.exe").is_file() \
        and SDK.is_dir() and (SDK / "platforms" / "android-35").is_dir()


def ensure_local_properties() -> None:
    p = APP / "local.properties"
    sdk_win = str(SDK).replace("/", "\\")
    line = "sdk.dir=" + sdk_win.replace("\\", "\\\\")
    if p.exists() and line in p.read_text(encoding="utf-8"):
        return
    p.write_text(line + "\n", encoding="utf-8")


def quick_preview(only: str | None, no_sync: bool) -> int:
    if not available():
        print("[quick-preview] FAIL: 本机工具链未就绪（JDK17 / SDK35 缺失）")
        return 1
    ensure_local_properties()
    env = os.environ.copy()
    env["JAVA_HOME"] = str(JDK)
    env["ANDROID_HOME"] = str(SDK)
    env["ANDROID_SDK_ROOT"] = str(SDK)
    env["PATH"] = str(JDK / "bin") + os.pathsep + env.get("PATH", "")

    gradlew = APP / ("gradlew.bat" if os.name == "nt" else "gradlew")
    # 关键：不加 --no-daemon（daemon 常驻热启动），不加 --rerun-tasks（增量）。
    cmd = [str(gradlew), ":app:testDebugUnitTest"]
    if only:
        cmd += ["--tests", TESTS[only]]
    else:
        cmd += ["--tests", "com.example.butler.ui.HomeCardSnapshotTest",
                "--tests", "com.example.butler.ui.FinanceCursorSnapshotTest"]
    cmd += [
        "-Proborazzi.test.record=true",
        "-PgithubToken=", "-PgithubRepo=IUA970710/my-butler",
        "-PgiteeToken=", "-PgiteeRepo=iua970710/haodong-apk",
    ]

    t0 = time.time()
    print("[quick-preview] 本地渲染中（不触发 CI / 不推送 / 不出包）…", flush=True)
    print("[quick-preview] $ " + " ".join(cmd), flush=True)
    rc = subprocess.run(cmd, cwd=str(APP), env=env, timeout=900).returncode
    dt = time.time() - t0
    if rc != 0:
        print("[quick-preview] FAIL: 渲染失败，耗时 %.1fs" % dt)
        return rc

    keys = [only] if only else list(PNGS)
    produced = []
    for k in keys:
        png = SHOTS / PNGS[k]
        if not png.exists():
            print("[quick-preview] WARN: 缺图 %s" % png)
            continue
        produced.append(png)
        print("[quick-preview] OK  %-22s %6dB" % (png.name, png.stat().st_size))

    if not no_sync and produced:
        DELIVER.mkdir(parents=True, exist_ok=True)
        for png in produced:
            shutil.copy2(png, DELIVER / png.name)
        print("[quick-preview] 已同步到交付目录: %s" % DELIVER)

    print("[quick-preview] 完成，耗时 %.1fs（CI 门禁留给出包时，预览不跑）" % dt)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="本地一键 UI 预览（不碰 CI）")
    ap.add_argument("--only", choices=list(TESTS), help="只渲染其中一张（最快）")
    ap.add_argument("--no-sync", action="store_true", help="不同步到工作区交付目录")
    a = ap.parse_args(argv)
    return quick_preview(a.only, a.no_sync)


if __name__ == "__main__":
    sys.exit(main())
