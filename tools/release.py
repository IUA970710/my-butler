#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""出包一条龙：把 v74 手动敲的 10+ 条命令固化成一条，消除"记错工具名/漏步/重复核验"。

背景（2026-12-10 v74 复盘，用户"把非必要的都优化掉"）：
  一次出包，人工要顺序执行：sync_manifest --notes → 改版本 → git_atomic_push →
  ci_build（前置门禁+触发+轮询+下载）→ sync_manifest 读回 → publish_gitee →
  verify_release → 复制 APK + zip 校验。v74 实际踩了三个纯人为浪费：
    ① 把 publish_gitee 记成不存在的 push_gitee.py，白跑一次；
    ② verify_release 因 Gitee 资产异步未就绪跑了两次；
    ③ sync_manifest --check 在本地和 ci_build 前置里重复跑了两遍。
  这些都不是"验证慢"，是"编排乱"，本脚本把它们固化成一条命令 + 全程计时。

设计（A33 铁律：发布链走固化工具，禁写 /tmp 临时脚本）：
  - 每一步都 subprocess 调用已有固化工具，绝不在此重写门禁/发信/核验逻辑；
  - 不削弱任何守卫：ci_build 的全部前置、verify_release 的三道门原样执行；
  - 版本从 build.gradle.kts 读、sha/size/notes 从清单读——不手传，杜绝张冠李戴；
  - Gitee 资产异步就绪：verify 失败自动退避重试（容忍异步，不跳过核验）；
  - 全程分段计时，末尾打印耗时分解，让"到底慢在哪"下次一眼可见。

用法：
  # 全自动（版本已在 build.gradle.kts 改好）
  python tools/release.py --message "feat(v75): xxx" --notes "更新说明" \
      app/app/build.gradle.kts backend/data/app_update.json <其他改动文件...>

  # 只做 CI 之后那段（CI 已成功、包已下载，补发 Gitee + 核验 + 交付）
  python tools/release.py publish-only

  # 预演，不推云、不触发 CI、不发包
  python tools/release.py --message "..." --notes "..." --dry-run <files...>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
PY = sys.executable
DELIVER_DIR = Path.home() / "WorkBuddy" / "2026-12-01-23-31-34"
APK_REL = "apk/haodong/昊动.apk"


def py(name: str) -> list[str]:
    return [PY, str(TOOLS / name)]


class Timer:
    def __init__(self):
        self.rows: list[tuple[str, float]] = []
        self.t0 = time.time()

    def run(self, label: str, cmd: list[str], cwd: Path | None = None,
            retries: int = 0, backoff: float = 12.0) -> int:
        """跑一步并计时；retries>0 时失败退避重试（仅用于容忍异步，不跳过守卫）。"""
        for attempt in range(retries + 1):
            t = time.time()
            print("\n" + "=" * 64, flush=True)
            print("[release] %s%s" % (label, ("（第%d次）" % (attempt + 1)) if attempt else ""),
                  flush=True)
            print("$ " + " ".join(str(x) for x in cmd), flush=True)
            print("=" * 64, flush=True)
            rc = subprocess.run([str(x) for x in cmd], cwd=str(cwd or ROOT)).returncode
            dt = time.time() - t
            self.rows.append((label, dt))
            print("[release] %s %s 耗时 %.1fs" % (label, "OK" if rc == 0 else "FAIL", dt),
                  flush=True)
            if rc == 0:
                return 0
            if attempt < retries:
                print("[release] 异步未就绪，%.0fs 后重试…" % backoff, flush=True)
                time.sleep(backoff)
        return rc

    def report(self) -> None:
        print("\n" + "#" * 64, flush=True)
        print("[release] 耗时分解：", flush=True)
        for label, dt in self.rows:
            print("  %7.1fs  %s" % (dt, label), flush=True)
        print("  %7.1fs  %s" % (time.time() - self.t0, "总计"), flush=True)
        print("#" * 64, flush=True)


def read_version() -> tuple[int, str]:
    gradle = (ROOT / "app/app/build.gradle.kts").read_text(encoding="utf-8")
    m = re.search(r"versionCode\s*=\s*(\d+)", gradle)
    n = re.search(r'versionName\s*=\s*"([^"]+)"', gradle)
    if not (m and n):
        raise RuntimeError("build.gradle.kts 找不到 versionCode/versionName")
    return int(m.group(1)), n.group(1)


def read_manifest() -> dict:
    return json.loads((ROOT / "backend/data/app_update.json").read_text(encoding="utf-8"))


def verify_apk(apk: Path, manifest: dict) -> None:
    """交付前校验：sha256/size 与清单一致 + zip 无损坏（不削弱 A24 门禁）。"""
    data = apk.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if sha != manifest["sha256"] or len(data) != manifest["size"]:
        raise RuntimeError("APK 与云端清单不一致：sha=%s size=%d" % (sha, len(data)))
    with zipfile.ZipFile(apk) as z:
        bad = z.testzip()
        n = len(z.infolist())
    if bad is not None:
        raise RuntimeError("APK zip 损坏：%s" % bad)
    print("[release] APK 校验通过：%d 条目，%d bytes，sha=%s" % (n, len(data), sha[:12]))


def publish_and_deliver(timer: Timer, notes: str, dry: bool) -> int:
    """CI 成功、APK 已下载后的发布段：Gitee → 核验(带重试) → 交付。"""
    vc, vn = read_version()
    apk = ROOT / APK_REL
    # dry-run 必须在任何真实产物检查之前短路：CI 守卫在 fresh checkout 上跑
    # release.py --dry-run，此时没有 APK，若先查 is_file 会误报"APK 不存在"让守卫红。
    if dry:
        print("[dry-run] publish_gitee: v%d/%s notes=%s" % (vc, vn, notes))
        print("[dry-run] verify_release: v%d（失败退避重试×2）" % vc)
        print("[dry-run] APK 校验 + 复制到 %s" % DELIVER_DIR)
        return 0
    if not apk.is_file():
        raise RuntimeError("APK 不存在：%s（先跑 ci_build 或 --run 指定）" % apk)

    # CI 构建成功后会回填 app_update.json 的 sha256/size 到云端，但本地副本仍是
    # 构建前的旧值（v75 实证：本地 sha=4b7b618b 旧 v74，云端已 0866fd45 新 v75）。
    # 核验必须用 CI 回填后的权威哈希，否则必然 FAIL 且触发 3×200s 无谓重试。
    rc = timer.run("读回CI回填清单", py("sync_manifest.py"))
    if rc:
        return rc

    rc = timer.run("补推 Gitee",
                   py("publish_gitee.py") + ["--apk", str(apk), "--version-code", str(vc),
                                             "--version-name", vn, "--notes", notes])
    if rc:
        return rc
    # 核验：Gitee 资产上传后异步可见，失败退避重试，不跳过任何一道门。
    rc = timer.run("双源核验",
                   py("verify_release.py") + ["--version-code", str(vc),
                                              "--sha256", read_manifest()["sha256"],
                                              "--size", str(read_manifest()["size"]),
                                              "--apk", str(apk)],
                   retries=2)
    if rc:
        return rc
    manifest = read_manifest()
    verify_apk(apk, manifest)
    DELIVER_DIR.mkdir(parents=True, exist_ok=True)
    out = DELIVER_DIR / ("衡序_v%d_%s.apk" % (vc, vn))
    shutil.copy2(apk, out)
    print("[release] 已交付：%s" % out)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="出包一条龙（固化工具编排 + 全程计时）")
    ap.add_argument("--message", help="提交信息（原子推送用）")
    ap.add_argument("--notes", help="本版更新说明（写进 app_update.json）")
    ap.add_argument("--dry-run", action="store_true", help="预演：不推云/不触发 CI/不发布")
    ap.add_argument("--publish-only", action="store_true",
                    help="只做 CI 之后的发布段（CI 已成功、包已下载）")
    ap.add_argument("files", nargs="*", default=[], help="要推云的文件路径")
    a = ap.parse_args(argv)

    timer = Timer()
    try:
        if a.publish_only:
            return publish_and_deliver(timer, a.notes or read_manifest().get("notes", ""), a.dry_run)

        if not a.message:
            ap.error("全量出包必须给 --message")
        if not a.files:
            ap.error("全量出包必须给出要推的文件路径")

        # 0) 版本前置：ci_build 内部也会查，这里先查是为了在推云前就拦住，浪费更小。
        vc, vn = read_version()
        cloud_vc = read_manifest()["versionCode"]
        if vc <= cloud_vc and not a.dry_run:
            raise RuntimeError("版本号未递增（本地=%d，云端=%d），先改 build.gradle.kts" % (vc, cloud_vc))
        print("[release] 目标版本 v%d / %s（云端 v%d）" % (vc, vn, cloud_vc))

        # 1) 同步清单基线 + 写 notes（读回云端，不手改版本/sha/size）
        cmd = py("sync_manifest.py") + (["--notes", a.notes] if a.notes else [])
        if a.dry_run:
            print("[dry-run] $ " + " ".join(str(x) for x in cmd))
        elif timer.run("同步清单基线", cmd):
            return 1

        # 2) 原子推送（--skip-ci，避免中间态触发构建）
        cmd = py("git_atomic_push.py") + ["--message", a.message, "--skip-ci"] + a.files
        if a.dry_run:
            print("[dry-run] $ " + " ".join(str(x) for x in cmd))
        elif timer.run("原子推送", cmd):
            return 1

        # 3) ci_build：内部跑全部门禁 + 触发 + 轮询 + 下载（守卫不削弱）
        cmd = py("ci_build.py") + ["--timeout", "900"]
        if a.dry_run:
            print("[dry-run] $ " + " ".join(str(x) for x in cmd))
        elif timer.run("CI 构建+下载", cmd):
            return 1

        # 4) 发布段：读回 CI 回填的 sha/size → Gitee → 核验 → 交付
        return publish_and_deliver(timer, a.notes or read_manifest().get("notes", ""), a.dry_run)
    finally:
        timer.report()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[release] FAIL: %s" % e)
        sys.exit(1)
