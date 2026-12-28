#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地出包一条龙（A175，2026-12-10）——把 cloud CI 的 358s 等待换成 30s 本地打包。

背景（用户核心痛点）：小改动出包耗时 580s，其中 CI 构建+下载 358.6s、双源核验 201s。
实测逐项：本地工具链齐全（JDK17/SDK35/固定签名库/gh CLI/token 齐全），本地 assembleDebug
27~54s。云端跑的全量门禁（守卫/编译/快照）本地可等价真跑，没有理由为用户干等云端。

设计（不削弱任何门禁，A33 编排固化工具）：
  ① 门禁全部本地真跑：Kotlin split + 关键守卫 + 编译(主+测试) + Roborazzi 快照 verify
     + 产物 manifest + 本地云端同步 + 版本号递增 + 云端配置完整 + 云端实读；
  ② 本地 assembleRelease（零内嵌凭据；旧包 token 提取/注入已彻底废除 A343）；
  ③ 本地 APK 为权威：回填清单 sha/size/version → 原子推云端 → GitHub Release asset → Gitee；
  ④ 双源核验（verify_release，云端实读已并发）+ APK 校验 + 交付复制；
  ⑤ 云端 CI 仅异步审计：dispatch 后不 poll（后台跑同一套 workflow，结果落 Actions 供查）。

门禁强度：与 release.py 完全相同——全量守卫、编译、快照、云端实读、双源核验一个不删。
差异只在"谁执行"：本地执行（快）替代云端执行后等待（慢）。云端仍后台真跑一遍做交叉验证。

用法：
  python tools/release_local.py --message "Axxx: xxx" --notes "更新说明" <files...>
  python tools/release_local.py --message x --notes x --dry-run <files...>   # 只跑门禁+打包，不发布
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
from commitment_gate import release_check, record_release
APP = ROOT / "app"
PY = sys.executable
DELIVER_DIR = Path.home() / "WorkBuddy" / "2026-12-01-23-31-34"
APK_REL = "apk/hengxu/衡序.apk"
# A343：正式交付改为 release 变体（debuggable=false，新签名密钥）；debug 产物仅供新签名迁移桥接/测试，不再交付。
BUILD_VARIANT = "Release"
ASSEMBLED = APP / "app/build/outputs/apk/release/app-release.apk"
TOOLCHAIN = Path.home() / ".workbuddy" / "toolchain"
JDK = TOOLCHAIN / "jdk-17.0.21.1+2"
SDK = TOOLCHAIN / "android" / "sdk"

sys.path.insert(0, str(TOOLS))
from _common import GITHUB_API, DEFAULT_REPO, github_token, gitee_token, gh_headers, APK_ASSET_NAME  # noqa: E402
# A343：APK 内零凭据。出包绝不再从旧 APK 解析凭据，也不向 Gradle 注入任何 *Token 属性。
# A348：发布凭据只从当前进程环境或本机 Windows 凭据库读取，不进构建命令行、不进 APK/仓库/日志。


class Timer:
    def __init__(self):
        self.rows: list[tuple[str, float]] = []
        # A362：发布上传/核验为独立子进程，可与主线程步骤并行；计时行必须线程安全。
        self._rows_lock = threading.Lock()
        self.t0 = time.time()

    def run(self, label: str, cmd: list[str], cwd: Path | None = None,
            env: dict | None = None, retries: int = 0, backoff: float = 12.0) -> int:
        for attempt in range(retries + 1):
            t = time.time()
            print("\n" + "=" * 64, flush=True)
            print("[local-release] %s%s" % (label, ("（第%d次）" % (attempt + 1)) if attempt else ""),
                  flush=True)
            print("$ " + " ".join(str(x) for x in cmd), flush=True)
            print("=" * 64, flush=True)
            e = os.environ.copy()
            if env:
                e.update(env)
            rc = subprocess.run([str(x) for x in cmd], cwd=str(cwd or ROOT), env=e).returncode
            dt = time.time() - t
            with self._rows_lock:
                self.rows.append((label, dt))
            print("[local-release] %s %s 耗时 %.1fs" % (label, "OK" if rc == 0 else "FAIL", dt),
                  flush=True)
            if rc == 0:
                return 0
            if attempt < retries:
                print("[local-release] 异步未就绪，%.0fs 后重试…" % backoff, flush=True)
                time.sleep(backoff)
        return rc

    def report(self) -> None:
        print("\n" + "#" * 64, flush=True)
        print("[local-release] 耗时分解：", flush=True)
        for label, dt in self.rows:
            print("  %7.1fs  %s" % (dt, label), flush=True)
        print("  %7.1fs  %s" % (time.time() - self.t0, "总计"), flush=True)
        print("#" * 64, flush=True)


def py(name: str) -> list[str]:
    return [PY, str(TOOLS / name)]


def gradle_env() -> dict:
    env = {
        "JAVA_HOME": str(JDK),
        "ANDROID_HOME": str(SDK),
        "ANDROID_SDK_ROOT": str(SDK),
        "PATH": str(JDK / "bin") + os.pathsep + os.environ.get("PATH", ""),
    }
    return env


def gradlew(*targets: str) -> list[str]:
    # 收工提速（2026-12-21）：本地出包连续跑编译/快照/assemble 三次 gradlew。
    # 用常驻 daemon（Gradle 8.7 默认即开）复用 JVM + 已 JIT 的 Kotlin 编译器，
    # 后两次免冷启（官方性能文档 + 项目 quick_preview.py 已验证；quick_preview
    # 守卫明确"关 daemon 每次冷启慢 10s+"）。只影响本地这条链：CI 短生命周期
    # agent 仍按官方建议在 build-apk.yml 保留 --no-daemon，不动。
    base = [str(APP / ("gradlew.bat" if os.name == "nt" else "gradlew")),
            *targets, "--daemon", "--build-cache"]
    base += ["-PgithubRepo=IUA970710/my-butler", "-PgiteeRepo=iua970710/haodong-apk"]
    return base


def ensure_local_properties() -> None:
    p = APP / "local.properties"
    line = "sdk.dir=" + str(SDK).replace("/", "\\").replace("\\", "\\\\")
    if p.exists() and line in p.read_text(encoding="utf-8"):
        return
    p.write_text(line + "\n", encoding="utf-8")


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
    data = apk.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if sha != manifest["sha256"] or len(data) != manifest["size"]:
        raise RuntimeError("APK 与清单不一致：sha=%s size=%d" % (sha, len(data)))
    with zipfile.ZipFile(apk) as z:
        bad = z.testzip()
        n = len(z.infolist())
    if bad is not None:
        raise RuntimeError("APK zip 损坏：%s" % bad)
    print("[local-release] APK 校验通过：%d 条目，%d bytes，sha=%s" % (n, len(data), sha[:12]))


def _github_env() -> dict:
    """A348：为 gh CLI 子进程注入本机 GitHub 发布令牌；优先已有环境变量，否则读本机凭据库。
    仅存在于子进程 env，不写 shell 配置/仓库/APK/日志，也不放进命令行。"""
    env = os.environ.copy()
    tok = github_token()
    if tok:
        env["GH_TOKEN"] = tok
    return env


def upload_github_release(apk: Path, notes: str, expect_sha: str = "") -> int:
    """本地上传 APK 到 GitHub Release asset（CI 原来用 gh CLI，本地同款）。

    A176 事故：API 限流时 gh release upload 返回 0 但 asset 实际未更新，verify 读到旧包。
    故上传后必须读回 asset digest 与本地 sha 逐字比对，不一致即失败——绝不信任返回码。
    """
    gh_cli = Path("C:/Program Files/GitHub CLI/gh.exe")
    if not gh_cli.is_file():
        raise RuntimeError("gh CLI 不存在，无法本地上传 Release asset")
    # A176 补：CI 里先 cp app-debug.apk haodong.apk 再上传——APP 和 verify 精确匹配
    # asset 名 haodong.apk。直接上传本地文件名会生成 app-debug.apk asset，verify 永远
    # 读到旧 haodong.apk（gh 返回 0 却不是权威 asset）。必须先改名再上传。
    upload_src = apk.parent / APK_ASSET_NAME
    shutil.copy2(apk, upload_src)
    cmd = [str(gh_cli), "release", "upload", "latest", str(upload_src), "--clobber",
           "-R", DEFAULT_REPO]
    t = time.time()
    print("\n" + "=" * 64, flush=True)
    print("[local-release] 上传 GitHub Release asset", flush=True)
    print("$ " + " ".join(str(x) for x in cmd), flush=True)
    gh_env = _github_env()
    rc = subprocess.run(cmd, cwd=str(ROOT), env=gh_env).returncode
    print("[local-release] 上传 GitHub asset %s 耗时 %.1fs" % ("OK" if rc == 0 else "FAIL",
                                                              time.time() - t), flush=True)
    if rc:
        return rc
    # 读回验证：gh CLI 返回 0 ≠ asset 真更新（A176 限流下静默失败）
    for attempt in range(3):
        q = subprocess.run(
            [str(gh_cli), "api", "repos/%s/releases/latest" % DEFAULT_REPO,
             "--jq", '.assets[] | select(.name=="haodong.apk") | .digest'],
            cwd=str(ROOT), capture_output=True, text=True, env=gh_env)
        got = (q.stdout or "").strip().replace("sha256:", "").lower()
        if got == expect_sha.lower():
            print("[local-release] GitHub asset 读回 sha 一致：%s" % got[:12], flush=True)
            return 0
        print("[local-release] WARN GitHub asset sha 未更新（%s），重试 %d/3"
              % (got[:12] or "empty", attempt + 1), flush=True)
        time.sleep(8)
    raise RuntimeError("GitHub asset 上传后 sha 仍不匹配（疑似限流/缓存），拒绝交付不一致包")


def dispatch_cloud_audit() -> int:
    """A349：只 dispatch 不 poll；仅派发纯测试 regression.yml，绝不派发会重构并发布 APK/回填清单的构建工作流。"""
    tok = github_token()
    if not tok:
        print("[local-release] WARN 无 token，跳过云端审计 dispatch（不影响交付）")
        return 0
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    # A349：只派发纯测试回归；旧实现误把会发布的构建 workflow 当审计，曾在 v250 覆盖权威资产。
    body = json.dumps({"ref": "master"}).encode("utf-8")
    req = urllib.request.Request(
        "%s/repos/%s/actions/workflows/regression.yml/dispatches" % (GITHUB_API, DEFAULT_REPO),
        data=body, headers=gh_headers(tok, "local-release"), method="POST")
    try:
        with op.open(req, timeout=20) as resp:
            print("[local-release] 云端异步审计已 dispatch status=%s（不等待）" % resp.status,
                  flush=True)
        return 0
    except Exception as e:
        print("[local-release] WARN 审计 dispatch 失败（不影响交付）：%s" % str(e)[:120], flush=True)
        return 0  # 审计是交叉验证，失败不阻塞本地全门禁已过的交付


def run_gates(timer: Timer, dry: bool = False) -> None:
    """与 release.py 等价的全部门禁，本地真跑。失败即抛，绝不继续打包。"""
    # 0) 工具链前置
    if not (JDK / "bin/java.exe").is_file() or not (SDK / "platforms/android-35").is_dir():
        raise RuntimeError("本机工具链未就绪（JDK17/SDK35）")
    ensure_local_properties()

    # 0.5) 常设承诺硬门禁：已实现未发布的强制条款必须可复验并随本版交付；原始消息候选须先独立复核。
    # 在任何编译/上传之前执行，失败直接抛错停止发布。
    t_commit = time.monotonic()
    pending_commitments = release_check(run=True, dry=dry)
    print("[local-release] 常设承诺门禁 OK %.1fs（随版 %d 条）" % (time.monotonic() - t_commit, len(pending_commitments)), flush=True)

    # 1) Kotlin 静态门禁：split 结构 + 全量 by 委托 import（A254）
    screens = [str(p) for p in (ROOT / "app/app/src/main/java/com/example/butler/ui").glob("Screens*.kt")]
    if timer.run("Kotlin split 静态门禁", [PY, str(TOOLS / "check_kotlin_split.py"), *screens]):
        raise RuntimeError("Kotlin split 门禁失败")
    if timer.run("Kotlin 委托 import 门禁", [PY, str(TOOLS / "check_kotlin_delegates.py")]):
        raise RuntimeError("Kotlin 委托 import 门禁失败（编译前 0.2s 拦截，见 A254）")

    # 2) 关键守卫（本地 preflight，与 ci_build 前置同款）
    # A254 去重：--skip-compile 让 preflight 不重复 fork 编译 daemon；
    # 步骤6 的编译门禁（同 target/同 JDK）仍真跑，门禁不减，省 ~5~12s/次出包。
    if timer.run("本地守卫门禁", [PY, str(TOOLS / "preflight_ci.py"), "--skip-compile"]):
        raise RuntimeError("本地守卫门禁失败")

    # 3) 产物 manifest
    if timer.run("产物 manifest 校验",
                 [PY, str(ROOT / "backend/scripts/shared/artifact_manifest.py"), "verify"]):
        raise RuntimeError("产物 manifest 失败")

    # 4) 本地云端同步 + 清单基线 + 版本递增 + 云端配置
    for label, mod, args in (
        ("本地云端同步", "preflight_cloud_sync", []),
        ("清单基线核对", "sync_manifest", ["--check"]),
        ("云端配置完整", "check_cloud_tasks", []),
    ):
        if timer.run(label, [PY, str(TOOLS / (mod + ".py")), *args]):
            raise RuntimeError("%s 失败" % label)

    # 5) 版本递增硬前置（云清单 vs 本地 gradle）
    vc, _ = read_version()
    try:
        sys.path.insert(0, str(TOOLS))
        import cloud_read
        cloud_vc = int(cloud_read.read_json("backend/data/app_update.json")["versionCode"])
    except Exception:
        cloud_vc = read_manifest()["versionCode"]
    if vc <= cloud_vc and not dry:
        raise RuntimeError("版本号未递增（本地=%d 云端=%d）" % (vc, cloud_vc))
    print("[local-release] 版本检查 %s：local %d / cloud %d" %
          ("OK(递增)" if vc > cloud_vc else "dry-run 跳过", vc, cloud_vc), flush=True)

    # 6) 编译门禁（主 + 测试源码，一次调用）
    if timer.run("编译门禁(主+测试)",
                 gradlew(":app:compileDebugKotlin", ":app:compileDebugUnitTestKotlin"),
                 cwd=APP, env=gradle_env()):
        raise RuntimeError("编译门禁失败")

    # 7) Roborazzi 快照 verify（代码渲染 vs 入库基线）
    if timer.run("快照 verify",
                 gradlew(":app:testDebugUnitTest") + [
                     "--tests", "com.example.butler.ui.HomeCardSnapshotTest",
                     "-Proborazzi.test.record=false", "-Proborazzi.test.verify=true"],
                 cwd=APP, env=gradle_env()):
        raise RuntimeError("快照 verify 失败")


def build_apk(timer: Timer) -> Path:
    """A343：构建不接收任何 token 属性，产物内零凭据。"""
    if timer.run("本地打包",
                 gradlew(":app:assemble" + BUILD_VARIANT),
                 cwd=APP, env=gradle_env()):
        raise RuntimeError("本地打包失败")
    if not ASSEMBLED.is_file():
        raise RuntimeError("本地 APK 未生成：%s" % ASSEMBLED)
    return ASSEMBLED


def _gitee_env() -> dict | None:
    """A348：Gitee 发布令牌从当前环境或本机凭据库读，经子进程 env 传递，不进 APK/命令行/日志。"""
    tok = gitee_token()
    return {"GITEE_TOKEN": tok} if tok else None


def check_publish_credentials(dry: bool) -> None:
    """A359：非 dry-run 在跑门禁/完整构建之前先确认两处发布凭据存在。

    2026-12-28 A358 实证：便携 Git 未入 PATH 导致 Gitee 凭据取不到，旧流程仍先跑完全部门禁并
    构建85.7s，最后才在 publish_and_deliver 报 GITEE_TOKEN 为空。这里只做快速、只读的存在性检查；
    publish_and_deliver 的原校验完整保留作第二层防线，不改变 dry-run 与真实发布门禁。
    """
    if dry:
        return
    if not github_token():
        raise RuntimeError("GitHub 发布令牌为空：请配置环境变量或本机凭据库 github.com（绝不写入 APK/仓库）")
    if not gitee_token():
        raise RuntimeError("GITEE_TOKEN 为空：环境变量及本机凭据库 gitee.com 均无令牌（绝不写入 APK/仓库）")


def publish_and_deliver(timer: Timer, apk: Path, notes: str, dry: bool, files: list[str]) -> int:
    vc, vn = read_version()

    if dry:
        print("[dry-run] 跳过：回填清单/推送/双源发布/核验/交付", flush=True)
        return 0
    if not github_token():
        raise RuntimeError("GitHub 发布令牌为空：请配置环境变量或本机凭据库 github.com（绝不写入 APK/仓库）")
    if not gitee_token():
        raise RuntimeError("GITEE_TOKEN 为空：环境变量及本机凭据库 gitee.com 均无令牌（绝不写入 APK/仓库）")

    # 1) 清单回填（本地 APK 为权威）。新清单只在 GitHub/Gitee 资产都就绪后才推云，
    #    否则任一下载源失败时，云端清单会指向不存在/未就绪的 APK。
    data = apk.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    size = len(data)
    mpath = ROOT / "backend/data/app_update.json"
    original_manifest = mpath.read_text(encoding="utf-8")
    m = json.loads(original_manifest)
    m.update({"versionCode": vc, "versionName": vn, "sha256": sha, "size": size,
              "notes": notes})
    mpath.write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[local-release] 清单回填 v%d/%s sha=%s size=%d" % (vc, vn, sha[:12], size), flush=True)

    def _restore_local_manifest_on_abort():
        """资产未就绪就中止时，恢复本地清单，不能留下指向失败版本的脏基线。"""
        try:
            mpath.write_text(original_manifest, encoding="utf-8")
        except Exception as exc:
            print("[local-release] 恢复本地清单失败：%s" % str(exc)[:120], flush=True)

    # A362：GitHub/Gitee 上传是两个互不依赖的发布子进程，并行执行；仍等两者全部结束再决定，
    # 任一失败仍不推新清单。原 A176/A244 的上传实现、读回摘要、token 通道完整复用。
    gh_upload = [sys.executable, "-c",
                 "import sys;sys.path.insert(0,r'%s');"
                 "from release_local import upload_github_release;"
                 "sys.exit(upload_github_release(__import__('pathlib').Path(r'%s'), r'''%s''', r'''%s'''))"
                 % (TOOLS, apk, notes, sha)]
    gitee_upload = py("publish_gitee.py") + ["--apk", str(apk), "--version-code", str(vc),
                                             "--version-name", vn, "--notes", notes]
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="release-upload") as pool:
        gh_future = pool.submit(timer.run, "上传 GitHub asset", gh_upload)
        gt_future = pool.submit(timer.run, "补推 Gitee", gitee_upload, None, _gitee_env())
        gh_rc, gt_rc = gh_future.result(), gt_future.result()
    if gh_rc or gt_rc:
        _restore_local_manifest_on_abort()
        return 1

    # 4) 双源资产均就绪后才原子推送代码 + 清单（最后一道发布动作）。
    # A362：资产实下载（Gitee 约23s）与原子推送（约16s）无数据依赖，并行重叠；推送期间云端
    # 清单仍是旧版本，不提前暴露半成品。推送完成后立即做云端源码门禁，同时资产下载仍在继续。
    m2 = read_manifest()
    verify_args = ["--version-code", str(vc), "--sha256", m2["sha256"],
                   "--size", str(m2["size"]), "--apk", str(apk)]
    push_files = list(dict.fromkeys(files + ["backend/data/app_update.json",
                                             "tools/handoff.py", "tools/release_local.py"]))
    push_cmd = py("git_atomic_push.py") + ["--message", "release(v%d): %s" % (vc, notes),
                                            "--skip-ci", *push_files]
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="release-verify") as pool:
        asset_future = pool.submit(timer.run, "双源资产核验（与推送并行）",
                                   py("verify_release.py") + verify_args + ["--assets-only"],
                                   None, _gitee_env(), 1)
        push_rc = timer.run("原子推送", push_cmd)
        cloud_rc = 1
        if push_rc == 0:
            # 资产下载在后台继续；云端实读与下载重叠。默认完整核验仍由下面两段共同强制，不退化为
            # 旧 --skip-cloud-gate 诊断路径。
            cloud_rc = timer.run("云端源码门禁", py("verify_release.py") + verify_args + ["--cloud-only"],
                                 retries=1)
        asset_rc = asset_future.result()
    if push_rc:
        _restore_local_manifest_on_abort()
        return 1
    if asset_rc or cloud_rc:
        return 1

    # 6) APK 校验 + 交付
    verify_apk(apk, read_manifest())
    DELIVER_DIR.mkdir(parents=True, exist_ok=True)
    out = DELIVER_DIR / ("衡序_v%d_%s.apk" % (vc, vn))
    shutil.copy2(apk, out)
    print("[local-release] 已交付：%s" % out, flush=True)
    shipped_ids = record_release("v%d/%s" % (vc, vn), sha)
    if shipped_ids:
        print("[local-release] 承诺条款已转 SHIPPED_PENDING_VERIFY：%s" % ", ".join(shipped_ids), flush=True)

    # 7) 云端异步审计（不等待）
    dispatch_cloud_audit()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="本地出包一条龙（门禁不减，不等云端）")
    ap.add_argument("--message", help="提交信息（兼容 release.py，本地出包自动拼）")
    ap.add_argument("--notes", help="更新说明")
    ap.add_argument("--dry-run", action="store_true", help="只跑门禁+打包，不发布")
    ap.add_argument("--skip-audit", action="store_true", help="不 dispatch 云端异步审计")
    ap.add_argument("files", nargs="*", default=[])
    a = ap.parse_args(argv)
    notes = a.notes or "本地出包"

    timer = Timer()
    try:
        check_publish_credentials(a.dry_run)
        run_gates(timer, a.dry_run)
        apk = build_apk(timer)
        return publish_and_deliver(timer, apk, notes, a.dry_run, a.files)
    except Exception as e:
        print("[local-release] FAIL: %s" % e, flush=True)
        return 1
    finally:
        timer.report()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[local-release] FAIL(top): %s" % e, flush=True)
        sys.exit(1)
