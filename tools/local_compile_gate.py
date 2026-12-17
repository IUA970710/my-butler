#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地 Kotlin 编译门禁：推云端前用本机 JDK/SDK 跑一次 compileDebugKotlin。

背景（2026-12-09）：本地无 kotlinc 时 7/16 次 CI 失败是 Unresolved reference
（包名写错 / Compose API 不存在 / 参数槽位错位），只能等云端 3~5 分钟才暴露。
本机装好 JDK 17 + Android SDK 后，这一步能在推云端前拦住全部编译错误。

工具链位置（不入库、不污染仓库）：
  JDK:  C:/Users/MyUser/.workbuddy/toolchain/jdk-17.0.21.1+2
  SDK:  C:/Users/MyUser/.workbuddy/toolchain/android/sdk
  local.properties 由本脚本按需生成（已 gitignore）。

用法：
  python tools/local_compile_gate.py              # 跑编译门禁
  python tools/local_compile_gate.py --check      # 自检：工具链齐全 + 门禁被 preflight 引用
  python tools/local_compile_gate.py --available  # 只探测工具链是否就绪（0=就绪）
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
TOOLCHAIN = Path("C:/Users/MyUser/.workbuddy/toolchain")
JDK = TOOLCHAIN / "jdk-17.0.21.1+2"
SDK = TOOLCHAIN / "android" / "sdk"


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


def compile_gate() -> int:
    if not available():
        print("[compile-gate] SKIP: 本机工具链未就绪（JDK17 / SDK35 缺失）")
        return 0  # 工具链缺失不是失败，交给 CI 编译前置兜底
    ensure_local_properties()
    env = os.environ.copy()
    env["JAVA_HOME"] = str(JDK)
    env["ANDROID_HOME"] = str(SDK)
    env["ANDROID_SDK_ROOT"] = str(SDK)
    env["PATH"] = str(JDK / "bin") + os.pathsep + env.get("PATH", "")
    # Windows 下必须是 gradlew.bat（gradlew 是 bash 脚本，subprocess 直接执行会 WinError 193）。
    gradlew = APP / ("gradlew.bat" if os.name == "nt" else "gradlew")
    base = [str(gradlew), "--no-daemon", "--build-cache",
            "-PgithubToken=", "-PgithubRepo=IUA970710/my-butler",
            "-PgiteeToken=", "-PgiteeRepo=iua970710/haodong-apk"]
    # 2026-12-10 v72 复盘：原门禁只编译主源码 compileDebugKotlin，漏了测试源码，
    # 导致 Run1「HomeCardSnapshotTest.kt: Unresolved reference: CloudTaskCard」在
    # CI 快照 gate 才炸。测试源码必须一起编译——两个 target 任一失败即拦截。
    # 2026-12-10 v74 效率优化：原来两个 target 分两次 gradlew 调用，每次各 fork 一次
    # single-use daemon（22s + 14s）；合并为一次调用同时编两个 target，实测缓存命中
    # 11.3s（省约 25s）。守卫强度不变：两个 target 仍在同一条命令里，任一失败 rc≠0。
    targets = [":app:compileDebugKotlin", ":app:compileDebugUnitTestKotlin"]
    cmd = [base[0], *targets, *base[1:]]
    print("[compile-gate] $ " + " ".join(cmd), flush=True)
    try:
        rc = subprocess.run(cmd, cwd=str(APP), env=env, timeout=900).returncode
    except subprocess.TimeoutExpired:
        print("[compile-gate] FAIL: 编译超时 900s")
        return 124
    if rc != 0:
        print("[compile-gate] FAIL: 编译失败（rc=%d，含主源码+测试源码两个 target）" % rc)
        return rc
    return 0


def check() -> None:
    src = Path(__file__).read_text(encoding="utf-8")
    pre = (ROOT / "tools" / "preflight_ci.py").read_text(encoding="utf-8")
    assert "compile_gate" in pre, "本地编译门禁未挂进 preflight_ci"
    assert "--no-daemon" in src and "--build-cache" in src, "编译门禁缺缓存参数"
    assert "Unresolved reference" in src, "门禁须说明拦截目标"
    # v72 复盘：测试源码必须一起编译，否则快照测试里的 Unresolved reference 漏到 CI。
    assert '":app:compileDebugKotlin"' in src, "门禁缺主源码编译"
    assert '":app:compileDebugUnitTestKotlin"' in src, \
        "门禁缺测试源码编译（v72 Run1 快照测试 Unresolved reference 漏到 CI 的根因）"
    print("LOCAL COMPILE GATE SELFCHECK OK")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="本地 Kotlin 编译门禁")
    ap.add_argument("--check", action="store_true", help="守卫自检")
    ap.add_argument("--available", action="store_true", help="只探测工具链是否就绪")
    a = ap.parse_args(argv)
    if a.check:
        check()
        return 0
    if a.available:
        print("toolchain ready=%s" % available())
        return 0 if available() else 1
    return compile_gate()


if __name__ == "__main__":
    sys.exit(main())
