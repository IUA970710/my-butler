#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地出包一条龙（A175，2026-12-10）——把 cloud CI 的 358s 等待换成 30s 本地打包。

背景（用户核心痛点）：小改动出包耗时 580s，其中 CI 构建+下载 358.6s、双源核验 201s。
实测逐项：本地工具链齐全（JDK17/SDK35/固定签名库/gh CLI/token 齐全），本地 assembleDebug
27~54s。云端跑的全量门禁（守卫/编译/快照）本地可等价真跑，没有理由为用户干等云端。

设计（不削弱任何门禁，A33 编排固化工具）：
  ① 门禁全部本地真跑：Kotlin split + 关键守卫 + 编译(主+测试) + Roborazzi 快照 verify
     + 产物 manifest + 本地云端同步 + 版本号递增 + 云端配置完整 + 云端实读；
  ② 本地 assembleDebug，token 从上次 CI 包 dex 提取同源注入（APP 更新功能不失效）；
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
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
APP = ROOT / "app"
PY = sys.executable
DELIVER_DIR = Path.home() / "WorkBuddy" / "2026-12-01-23-31-34"
APK_REL = "apk/hengxu/衡序.apk"
ASSEMBLED = APP / "app/build/outputs/apk/debug/app-debug.apk"
TOOLCHAIN = Path.home() / ".workbuddy" / "toolchain"
JDK = TOOLCHAIN / "jdk-17.0.21.1+2"
SDK = TOOLCHAIN / "android" / "sdk"

sys.path.insert(0, str(TOOLS))
from _common import GITHUB_API, DEFAULT_REPO, github_token, gh_headers, APK_ASSET_NAME  # noqa: E402
# F15/A197：Gitee token 必须逐个 dex 候选探活后才能注入。
# 旧 tokens_from_last_apk() 只取第一个 32-hex（往往是东财 ut=fa5fd194…，401 假 token），
# 导致编出的 APK 里 BuildConfig.GITEE_TOKEN 是假的 → APP 跳过 Gitee 直奔 GitHub → 更新断链（F12 第三次复发）。
from publish_gitee import token_from_apk as _probe_gitee_token_from_apk  # noqa: E402


class Timer:
    def __init__(self):
        self.rows: list[tuple[str, float]] = []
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


def gradle_env(extra_token: dict | None = None) -> dict:
    env = {
        "JAVA_HOME": str(JDK),
        "ANDROID_HOME": str(SDK),
        "ANDROID_SDK_ROOT": str(SDK),
        "PATH": str(JDK / "bin") + os.pathsep + os.environ.get("PATH", ""),
    }
    if extra_token:
        env.update(extra_token)
    return env


def gradlew(*targets: str, props: dict | None = None) -> list[str]:
    # 收工提速（2026-12-21）：本地出包连续跑编译/快照/assemble 三次 gradlew。
    # 用常驻 daemon（Gradle 8.7 默认即开）复用 JVM + 已 JIT 的 Kotlin 编译器，
    # 后两次免冷启（官方性能文档 + 项目 quick_preview.py 已验证；quick_preview
    # 守卫明确"关 daemon 每次冷启慢 10s+"）。只影响本地这条链：CI 短生命周期
    # agent 仍按官方建议在 build-apk.yml 保留 --no-daemon，不动。
    base = [str(APP / ("gradlew.bat" if os.name == "nt" else "gradlew")),
            *targets, "--daemon", "--build-cache"]
    p = props or {}
    github_tok = p.get("githubToken", "")
    gitee_tok = p.get("giteeToken", "")
    base += ["-PgithubToken=" + github_tok, "-PgithubRepo=IUA970710/my-butler",
             "-PgiteeToken=" + gitee_tok, "-PgiteeRepo=iua970710/haodong-apk"]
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


def tokens_from_last_apk() -> dict:
    """从上次 CI 包 dex 提取同源 token（内存操作，只注入不改文件）。"""
    apk = ROOT / APK_REL
    if not apk.is_file():
        print("[local-release] WARN 无上次 APK，用环境变量/凭据 token")
        return {"githubToken": github_token(), "giteeToken": os.environ.get("GITEE_TOKEN", "")}
    gh, gitee = "", ""
    with zipfile.ZipFile(apk) as z:
        for n in z.namelist():
            if not n.endswith(".dex"):
                continue
            b = z.read(n)
            if not gh:
                m = re.search(rb"gh[o p]_[A-Za-z0-9]{36,60}", b)
                if m:
                    gh = m.group().decode("ascii", "replace")
    gh = gh or github_token()
    # F15/A197：Gitee token 必须逐个 dex 候选探活，禁止取第一个 32-hex。
    # 旧实现取第一个候选（东财 ut=fa5fd194…）→ 401 假 token 注入 → v93 APP 更新断链（F12 第三次复发）。
    gitee = os.environ.get("GITEE_TOKEN", "") or _probe_gitee_token_from_apk(apk)
    if not gh or not gitee:
        raise RuntimeError("dex 未提取到经探活验证的 GitHub/Gitee token，禁止构建会导致 APP 更新失效的假 token 包")
    print("[local-release] 同源 token 已提取并验证（GH %d 位 / GITEE %d 位，均已探活）" % (len(gh), len(gitee)))
    return {"githubToken": gh, "giteeToken": gitee}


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
    rc = subprocess.run(cmd, cwd=str(ROOT)).returncode
    print("[local-release] 上传 GitHub asset %s 耗时 %.1fs" % ("OK" if rc == 0 else "FAIL",
                                                              time.time() - t), flush=True)
    if rc:
        return rc
    # 读回验证：gh CLI 返回 0 ≠ asset 真更新（A176 限流下静默失败）
    for attempt in range(3):
        q = subprocess.run(
            [str(gh_cli), "api", "repos/%s/releases/latest" % DEFAULT_REPO,
             "--jq", '.assets[] | select(.name=="haodong.apk") | .digest'],
            cwd=str(ROOT), capture_output=True, text=True)
        got = (q.stdout or "").strip().replace("sha256:", "").lower()
        if got == expect_sha.lower():
            print("[local-release] GitHub asset 读回 sha 一致：%s" % got[:12], flush=True)
            return 0
        print("[local-release] WARN GitHub asset sha 未更新（%s），重试 %d/3"
              % (got[:12] or "empty", attempt + 1), flush=True)
        time.sleep(8)
    raise RuntimeError("GitHub asset 上传后 sha 仍不匹配（疑似限流/缓存），拒绝交付不一致包")


def dispatch_cloud_audit() -> int:
    """云端 CI 只 dispatch 不 poll：后台跑同一套 workflow 做交叉审计。"""
    tok = github_token()
    if not tok:
        print("[local-release] WARN 无 token，跳过云端审计 dispatch（不影响交付）")
        return 0
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    body = json.dumps({"ref": "master"}).encode("utf-8")
    req = urllib.request.Request(
        "%s/repos/%s/actions/workflows/build-apk.yml/dispatches" % (GITHUB_API, DEFAULT_REPO),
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
                 gradlew(":app:testDebugUnitTest",
                         props={} ) + [
                     "--tests", "com.example.butler.ui.HomeCardSnapshotTest",
                     "-Proborazzi.test.record=false", "-Proborazzi.test.verify=true"],
                 cwd=APP, env=gradle_env()):
        raise RuntimeError("快照 verify 失败")


def build_apk(timer: Timer) -> tuple[Path, dict]:
    tokens = tokens_from_last_apk()
    if timer.run("本地 assembleDebug",
                 gradlew(":app:assembleDebug", props=tokens),
                 cwd=APP, env=gradle_env(tokens)):
        raise RuntimeError("本地打包失败")
    if not ASSEMBLED.is_file():
        raise RuntimeError("本地 APK 未生成：%s" % ASSEMBLED)
    return ASSEMBLED, tokens


def _gitee_env(tokens: dict | None) -> dict | None:
    """把构建期已探活验证的 Gitee token 经进程环境传给子进程，避免重复解包 dex+探活。

    A244 出包提速：tokens_from_last_apk() 已逐个 dex 候选探活验证过 gitee token；
    publish_gitee.py / verify_release.py 都是 gitee_token() 优先读环境变量，
    传入后二者不再各自 token_from_apk()（v116 日志探活 3 次）。token 只在进程树
    内存、不落盘、不进命令行（cmd 不含 token，Timer.run 只打印 cmd）——符合 F15/A197。
    """
    tok = (tokens or {}).get("giteeToken", "")
    return {"GITEE_TOKEN": tok} if tok else None


def publish_and_deliver(timer: Timer, apk: Path, notes: str, dry: bool, files: list[str],
                        tokens: dict | None = None) -> int:
    vc, vn = read_version()

    if dry:
        print("[dry-run] 跳过：回填清单/推送/双源发布/核验/交付", flush=True)
        return 0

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

    # 2) 先上传 GitHub Release asset：旧清单此时仍指向旧版本，不会诱导用户升级到半成品
    if timer.run("上传 GitHub asset", [sys.executable, "-c",
                                        "import sys;sys.path.insert(0,r'%s');"
                                        "from release_local import upload_github_release;"
                                        "sys.exit(upload_github_release(__import__('pathlib').Path(r'%s'), r'''%s''', r'''%s'''))"
                                        % (TOOLS, apk, notes, sha)]):
        _restore_local_manifest_on_abort()
        return 1

    # 3) Gitee 加速源（A244：复用构建期已探活 token，子进程不再重复解包 dex 探活）
    if timer.run("补推 Gitee", py("publish_gitee.py") + ["--apk", str(apk),
                                                          "--version-code", str(vc),
                                                          "--version-name", vn, "--notes", notes],
                 env=_gitee_env(tokens)):
        _restore_local_manifest_on_abort()
        return 1

    # 4) 双源资产均就绪后才原子推送代码 + 清单（最后一道发布动作）
    push_files = list(dict.fromkeys(files + ["backend/data/app_update.json",
                                             "tools/handoff.py", "tools/release_local.py"]))
    if timer.run("原子推送", py("git_atomic_push.py") + ["--message", "release(v%d): %s" % (vc, notes),
                                                          "--skip-ci", *push_files]):
        _restore_local_manifest_on_abort()
        return 1

    # 5) 双源核验（云端实读已并发 15s）
    m2 = read_manifest()
    if timer.run("双源核验", py("verify_release.py") + ["--version-code", str(vc),
                                                        "--sha256", m2["sha256"],
                                                        "--size", str(m2["size"]),
                                                        "--apk", str(apk)],
                 env=_gitee_env(tokens), retries=1):
        return 1

    # 6) APK 校验 + 交付
    verify_apk(apk, read_manifest())
    DELIVER_DIR.mkdir(parents=True, exist_ok=True)
    out = DELIVER_DIR / ("衡序_v%d_%s.apk" % (vc, vn))
    shutil.copy2(apk, out)
    print("[local-release] 已交付：%s" % out, flush=True)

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
        run_gates(timer, a.dry_run)
        apk, tokens = build_apk(timer)
        return publish_and_deliver(timer, apk, notes, a.dry_run, a.files, tokens)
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
