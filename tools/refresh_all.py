#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""产物重算一条龙：刷缓存 → 重算报告 → 同步内置 → 盖章 → manifest → 守卫快检。

替代 2026-11-28 反复手写的重算序列（weather_gd.load → build_report → cp →
stamp_update_time → artifact_manifest write → pytest）。

用法：
  python tools/refresh_all.py --report weather                 # 全链重算（带防呆盖章）
  python tools/refresh_all.py --report weather --force-stamp    # 数据确实变了，强制盖当前时间
  python tools/refresh_all.py --report weather --no-tests       # 跳过守卫快检（调试用）
  python tools/refresh_all.py --report weather --dry-run        # 只打印将执行的命令

设计：
  - 默认离线重算（--offline），绝不触发发信/唤醒（守 B13/A5）；
  - 盖章默认带防呆（数据没变时间不前进），仅 --force-stamp 时可 no-guard，
    避免像 v21 那样手动判断"数据是否真变了"反复纠结；
  - manifest 在最后写，保证生成器指纹与最终产物一致；
  - 每步失败立即中止，不带着半成品往下走。
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
REPORTS = os.path.join(ROOT, "backend", "data", "reports")
ASSETS = os.path.join(ROOT, "app", "app", "src", "main", "assets", "reports")
WEATHER = os.path.join(ROOT, "backend", "scripts", "weather")
SHARED = os.path.join(ROOT, "backend", "scripts", "shared")


def run(cmd, cwd=ROOT, env=None):
    print("\n$ %s" % " ".join(cmd), flush=True)
    e = os.environ.copy()
    if env:
        e.update(env)
    r = subprocess.run(cmd, cwd=cwd, env=e)
    if r.returncode != 0:
        raise RuntimeError("命令失败(%s): %s" % (r.returncode, " ".join(cmd)))


def refresh_weather(dry=False, force_stamp=False, no_tests=False):
    if dry:
        print("[dry-run] 天气重算链：")
        print("  1. weather_gd.load(offline=False) 刷新 gd121 缓存")
        print("  2. build_report.py --offline 离线重算（不发信/不唤醒）")
        print("  3. cp 云端报告 → 内置 assets/reports/weather.html")
        print("  4. stamp_update_time.py weather%s" % (" no-guard" if force_stamp else "（防呆）"))
        print("  5. artifact_manifest.py write")
        print("  6. pytest -q 守卫快检" + ("（跳过）" if no_tests else ""))
        return

    # 1. 刷缓存（带新字段，如 rh_miniprogram）
    run([sys.executable, "-c",
         "import weather_gd as w; d=w.load(offline=False,timeout=12); "
         "print('gd121 rh_miniprogram=', (d.get('home') or {}).get('now',{}).get('rh_miniprogram'))"],
        cwd=WEATHER)
    # 2. 离线重算
    run([sys.executable, os.path.join(WEATHER, "build_report.py"), "--offline",
         "--out", os.path.join(os.environ.get("TEMP", "/tmp"), "weather_refresh_preview.html")],
        env={"REPORTS_DIR": REPORTS})
    # 3. 盖章（默认防呆；force-stamp 才 no-guard）
    #    独立审查（2026-11-28）：必须先盖章再同步内置，否则内置 assets 拿不到
    #    「更新时间」，APP 首启/离线看到的天气页无时间戳（违反 A22）。
    stamp = [sys.executable, os.path.join(SHARED, "stamp_update_time.py"), "weather"]
    if force_stamp:
        stamp.append("no-guard")
    run(stamp)
    # 4. 同步内置（C2 教训 + A22：盖完章的产物才同步）
    shutil.copy2(os.path.join(REPORTS, "weather.html"),
                 os.path.join(ASSETS, "weather.html"))
    print("[refresh] 内置 assets 已同步（含更新时间）", flush=True)
    # 5. manifest 最后写，保证指纹与最终产物一致
    run([sys.executable, os.path.join(SHARED, "artifact_manifest.py"), "write"])
    # 6. 守卫快检（A46：refresh_all 是发布链一环，必须跑全量，不能被默认 P0 过滤降级）
    if not no_tests:
        run([sys.executable, "-m", "pytest", "-q", "-m", ""], cwd=os.path.join(ROOT, "backend"))
    print("[refresh] DONE", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description="产物重算一条龙")
    ap.add_argument("--report", choices=["weather"], default="weather",
                    help="报告类型（当前支持 weather，其余按需扩展）")
    ap.add_argument("--force-stamp", action="store_true",
                    help="强制盖当前时间（仅数据确实变了时用，默认防呆）")
    ap.add_argument("--no-tests", action="store_true", help="跳过守卫快检")
    ap.add_argument("--dry-run", action="store_true", help="只打印将执行的命令")
    a = ap.parse_args(argv)
    if a.report == "weather":
        refresh_weather(a.dry_run, a.force_stamp, a.no_tests)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[refresh] FAIL: %s" % e, file=sys.stderr, flush=True)
        sys.exit(1)
