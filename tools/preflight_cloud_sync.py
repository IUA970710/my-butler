#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""出包前置守卫：本地关键文件必须已推云端，杜绝"本地绿云端红"。

背景（A137 事故）：Medium 字体 OTF 与守卫文件本地有、云端 404/旧版，
CI 编译报 Unresolved reference / 守卫跑旧断言而红，本地却全绿。
根因是本地改了没推，靠人肉比对不可靠。

机制（A218 提速，2026-12-11）：先用 **Git Tree API 一次递归请求**拿全仓 blob sha，
本地对每个文件算 git blob sha（raw 字节 + CRLF→LF 两种口径取并集，兼容仓库里
换行状态不统一的历史文件）——任一 sha 相等即内容必然逐字节同步，直接放行、零网络往返。
只有 sha 两种口径都不等的少数文件，才回退原 contents API 取云端字节 norm 后精比
（sha 不等可能是真不同步，也可能是 git 换行转换差异，必须精比确认，绝不误判）。
校验强度不降反升：sha 相等 ⇒ 字节相等 ⇒ norm 后相等；sha 不等仍字节级精比。
成熟做法参考 GitHub Git Trees API 官方 recursive=1 单请求全树（火山引擎/Pageel 案例）。
实测 244 文件从 43-48s（244 次 contents 往返）降到 tree 1 次请求 + 2 文件回退。
--offline 用同步台账离线兜底（只检测"台账记录后又改了本地"，覆盖最关键的
atomic push 场景，不覆盖非 atomic 推送的历史文件，故默认走云端 API）。

排除：app_update.json 是发布流程动态回填文件（CI 会改云端），不比对。

用法：
  python tools/preflight_cloud_sync.py            # 云端字节比对（默认）
  python tools/preflight_cloud_sync.py --offline  # 离线台账兜底
"""
import argparse
import base64
import concurrent.futures
import hashlib
import json
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / ".workbuddy" / "sync_ledger.json"
EXCLUDE = {"backend/data/app_update.json"}
sys.path.insert(0, str(ROOT / "tools"))
import cloud_read


def norm(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def critical_files():
    """关键文件：代码、测试源码、守卫、字体、设计源、生成器、预览稿。glob 自动扩展新文件。

    2026-12-10 v72 复盘补盲区：原 patterns 只覆盖 src/main，漏掉 src/test 下的
    HomeCardSnapshotTest.kt / FinanceCursorSnapshotTest.kt 和 tools/quick_preview.py，
    导致 Run4「本地改了没推云端」没被前置拦住，白耗一次 CI。快照测试源码与基线
    同属"改了必须同步"的资产，一并纳入字节比对。

    2026-12-10 v73 复盘补盲区：重算 workflow 只同步 backend/data/reports/，
    不同步 app/assets/reports/ 与 manifest；本地同步下来却没推云时，守卫报
    「183 全一致」假绿，CI 才炸「两份天气报告排版不一致」（1 次无效 CI）。
    报告产物本地/云端必须逐字一致，纳入后此类漏推在本地即被拦。
    """
    out = set()
    patterns = [
        "backend/data/reports/*.html",
        "backend/data/reports/*.json",
        "backend/data/reports/.manifest.json",
        "app/app/src/main/assets/reports/*.html",
        "backend/tests/*guard*.py",
        "app/app/src/main/res/font/*",
        "app/app/src/main/java/com/example/butler/*.kt",
        "app/app/src/main/java/com/example/butler/ui/*.kt",
        "app/app/src/main/java/com/example/butler/data/*.kt",
        "app/app/src/main/java/com/example/butler/notify/*.kt",
        "app/app/src/test/java/com/example/butler/ui/*.kt",
        "docs/design/*",
        # A205/A206 出包复盘：真快照 record 后只改了 screenshots/ 下的 PNG，
        # 原 pattern docs/design/* 不覆盖子目录 → 前置漏检、拖到 verify_release
        # 源码比对才 BLOCK（v99 白耗一次完整出包）。补子目录 glob，前置即拦。
        "docs/design/screenshots/*",
        # A111 工具链改造复盘：改了报告 generator/CI workflow 却推漏，同样会让
        # CI 用旧代码验新产物（或反之）。生成器与 workflow 都属"改了必须同步"。
        "backend/scripts/shared/*.py",
        ".github/workflows/*.yml",
    ]
    for pat in patterns:
        for p in ROOT.glob(pat):
            if p.is_file():
                out.add(p.relative_to(ROOT).as_posix())
    for rel in ("tools/gen_editor_preview.py", "tools/ci_build.py",
                "tools/git_atomic_push.py", "tools/preflight_cloud_sync.py",
                "tools/sync_manifest.py", "tools/cloud_read.py",
                "tools/quick_preview.py", "tools/quick_report_preview.py",
                "tools/local_compile_gate.py", "tools/preflight_ci.py",
                "tools/rebuild_report.py", "tools/retheme_reports.py",
                "tools/ci_ensure_deps.sh", "tools/local_test_tiers.py", "tools/release.py",
                "tools/render_fullpage_variants.py", "tools/handoff.py",
                "tools/release_local.py"):
        if (ROOT / rel).exists():
            out.add(rel)
    return {f for f in out if f not in EXCLUDE}


def _gh_read(rel: str):
    """gh CLI 单连接读取云端文件字节（大文件 urllib 并发截断时的兜底）。失败返回 None。"""
    import subprocess
    r = subprocess.run(
        ["gh", "api", "repos/%s/contents/%s?ref=%s" % (
            cloud_read.REPO, urllib.parse.quote(rel, safe="/"), cloud_read.BRANCH),
         "--jq", ".content"],
        capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    try:
        return norm(base64.b64decode(r.stdout.strip()))
    except Exception:
        return None


def compare_one(rel: str):
    """返回 (rel, 状态, 详情)。状态: ok / differ / missing / error。"""
    local = norm((ROOT / rel).read_bytes())
    cloud = None
    try:
        data = cloud_read._get(
            "/repos/%s/contents/%s" % (cloud_read.REPO, urllib.parse.quote(rel, safe="/")),
            {"ref": cloud_read.BRANCH})
        cloud = norm(base64.b64decode(data["content"].replace("\n", "")))
    except Exception as e:
        msg = str(e)
        if "404" in msg:
            return (rel, "missing", "云端 404（本地有，云端缺）")
        # A189：大文件在并发下 contents API 偶发 IncompleteRead（单连接字节一致）。
        # 仅在读取失败时走 gh CLI 单连接兜底，仍逐字节比对，不放行真实不同步。
        cloud = _gh_read(rel)
        if cloud is None:
            return (rel, "error", "云端读取失败: %s" % msg[:100])
    if local != cloud:
        lh = hashlib.sha256(local).hexdigest()[:10]
        ch = hashlib.sha256(cloud).hexdigest()[:10]
        return (rel, "differ", "本地 sha=%s 云端 sha=%s" % (lh, ch))
    return (rel, "ok", "")


def compare_with_retry(rel: str, attempts: int = 3):
    """网络抖动兜底：contents API 偶发 IncompleteRead/连接被截（大报告文件高并发时更明显），
    单文件重试即恢复；真实 differ/missing 不重试，绝不放行不同步的文件。"""
    result = (rel, "ok", "")
    for _ in range(attempts):
        result = compare_one(rel)
        if result[1] != "error":
            return result
    return result


def _blob_sha(data: bytes) -> str:
    """git blob object SHA1 = sha1("blob <len>\\0" + bytes)。tree API 返回的就是它。"""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def remote_tree_sha():
    """一次递归 tree 请求拿全仓 {path: blob_sha}。失败返回 None 让调用方回退全量 contents 比对。"""
    try:
        tree = cloud_read._get("/repos/%s/git/trees/%s?recursive=1" %
                               (cloud_read.REPO, cloud_read.BRANCH))
        if tree.get("truncated"):
            return None  # 树被截断（>10万条目），不敢放行，回退全量精比
        return {e["path"]: e["sha"] for e in tree.get("tree", []) if e.get("type") == "blob"}
    except Exception as e:
        print("[PREFLIGHT] tree API 不可用（%s），回退 contents 全量精比" % str(e)[:80])
        return None


def fast_compare(rel: str, remote: dict):
    """返回 (rel, 状态, 详情)。sha 命中直接 ok（字节必等）；未命中返回 None 表示需回退 contents 精比。"""
    raw = (ROOT / rel).read_bytes()
    sha = remote.get(rel)
    if sha is None:
        return (rel, "missing", "云端 tree 无此路径（本地有，云端缺）")
    # 仓库换行状态历史不统一：raw 与 CRLF→LF 两种口径任一命中即字节等价（A218 PoC 实证）
    if _blob_sha(raw) == sha or _blob_sha(norm(raw)) == sha:
        return (rel, "ok", "")
    return None  # sha 不等 → 回退 contents 精比，绝不据 sha 单点判 differ


def check_offline(files):
    """离线台账兜底：只查台账已记录文件的 hash 漂移。"""
    if not LEDGER.exists():
        raise RuntimeError("同步台账不存在：%s（无法离线核验）" % LEDGER)
    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    recs = ledger.get("files", {})
    bad = []
    for rel in sorted(files):
        rec = recs.get(rel)
        if not rec:
            continue  # 台账没有 → 离线无法判断，跳过（默认模式走云端 API）
        h = hashlib.sha256(norm((ROOT / rel).read_bytes())).hexdigest()
        if h != rec.get("local_sha256"):
            bad.append((rel, "differ", "本地 %s != 台账 %s" % (h[:10], rec["local_sha256"][:10])))
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description="出包前置：本地关键文件必须已推云端")
    ap.add_argument("--offline", action="store_true", help="用同步台账离线兜底（不联网）")
    a = ap.parse_args(argv)

    files = sorted(critical_files())
    if a.offline:
        bad = check_offline(files)
        mode = "离线台账"
    else:
        bad = []
        remote = remote_tree_sha()
        fallback = []
        if remote is not None:
            # A218 快速路径：本地算 blob sha 与云端 tree 比对，sha 命中即字节同步、零往返
            for rel in files:
                res = fast_compare(rel, remote)
                if res is None:
                    fallback.append(rel)  # sha 不等 → 需 contents 精比
                elif res[1] != "ok":
                    bad.append(res)
            mode = "tree sha 快比"
        else:
            fallback = list(files)
            mode = "云端字节比对(tree 回退)"
        # 仅对 sha 未命中的少数文件走原 contents 精比（真实不同步 or 换行差异在此判定）。
        # A176/A187：6 并发是已实证的安全上限（handoff.py 同款），大文件 IncompleteRead 单连接兜底。
        if fallback:
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
                for rel, status, detail in ex.map(compare_with_retry, fallback):
                    if status != "ok":
                        bad.append((rel, status, detail))
        print("[PREFLIGHT] tree sha 直判 %d 文件，contents 精比回退 %d 文件" %
              (len(files) - len(fallback), len(fallback)), flush=True)

    if bad:
        print("[PREFLIGHT] %s 发现 %d 个本地未同步文件：" % (mode, len(bad)))
        for rel, status, detail in bad[:30]:
            print("  [%s] %s — %s" % (status, rel, detail))
        raise RuntimeError(
            "出包前置拦截：%d 个关键文件本地≠云端。先用 git_atomic_push.py 推送全部改动，再触发 CI。" % len(bad))

    print("[PREFLIGHT] %s 通过：%d 个关键文件本地==云端" % (mode, len(files)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[PREFLIGHT] FAIL: %s" % e)
        sys.exit(1)
