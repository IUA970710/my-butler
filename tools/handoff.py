#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""衡序 APP · 跨对话无缝对齐工具。

write: 采集本地 git / 工作区真实状态，覆盖写入台账第 0 节的「云端同步状态」权威行。
read : 读取权威行，输出精简对齐报告，并校验当前实际状态是否与记录一致。

设计原则：状态只进文件，不进对话；任何对话以文件为准，不自行推断。
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "docs" / "衡序APP路线图与进度台账.md"
CONSTRAINTS = ROOT / "docs" / "需求硬约束清单.md"
SYNC_LEDGER = ROOT / ".workbuddy" / "sync_ledger.json"
PREFIX = "| **云端同步状态（唯一权威·新对话勿自行 git 推断）** |"


def _local_sha256(path):
    # 规范化 CRLF→LF，与 git_atomic_push.py / artifact_manifest 同口径：
    # Windows 检出会把 LF 转 CRLF，按原始字节比对会产生假阳性。
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def _git(*args, timeout=12):
    try:
        r = subprocess.run(
            ["git", "-C", str(ROOT), *args],
            capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace",
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def collect():
    head = _git("rev-parse", "HEAD")[:8]
    remote = _git("rev-parse", "origin/master")[:8]
    ab = _git("rev-list", "--left-right", "--count", "origin/master...HEAD")
    parts = ab.split()
    ahead, behind = (parts[1], parts[0]) if len(parts) == 2 else ("?", "?")
    files = [line for line in _git("status", "--porcelain").splitlines() if line.strip()]
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    return {
        "ts": ts, "head": head, "remote": remote,
        "ahead": ahead, "behind": behind, "files": len(files),
    }


def render(s):
    return (
        f"截至 {s['ts']} 实测：本地 HEAD `{s['head']}` 领先 "
        f"`origin/master`（`{s['remote']}`）**{s['ahead']} 个提交未 push**；"
        f"工作区另有 **{s['files']} 个未提交/未跟踪文件**。"
        f"**上述本地 git 数字仅为参考**：本项目的代码推送走 GitHub Contents API，"
        f"不会刷新本地 HEAD/origin 引用，因此「未 push/未提交」可能是假象；"
        f"判断代码是否上云一律以台账「本轮用户反馈」行记录的远端 SHA 与原子推送日志为准，"
        f"禁止据此得出「代码没上云」的相反结论。"
    )


def cmd_write():
    s = collect()
    lines = LEDGER.read_text(encoding="utf-8").splitlines()
    hit = False
    for i, line in enumerate(lines):
        if line.startswith("| **云端同步状态"):
            lines[i] = f"{PREFIX} {render(s)} |"
            hit = True
            break
    if not hit:
        print("ERROR: 台账第 0 节找不到「云端同步状态」行", file=sys.stderr)
        return 1
    LEDGER.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[handoff write] {s['ts']}")
    print(f"  HEAD {s['head']} / origin {s['remote']} / 领先 {s['ahead']} / 未提交 {s['files']}")
    print("  已写入台账第 0 节权威行。")
    return 0


def _field(lines, name):
    for line in lines:
        if line.startswith(f"| **{name}**"):
            cells = line.split("|")
            return cells[2].strip() if len(cells) > 2 else ""
    return ""


def cmd_read():
    lines = LEDGER.read_text(encoding="utf-8").splitlines()
    rec = ""
    for line in lines:
        if line.startswith("| **云端同步状态"):
            cells = line.split("|")
            rec = cells[2].strip() if len(cells) > 2 else ""
            break
    s = collect()
    m = re.search(r"\*\*(\d+) 个提交未 push\*\*", rec)
    rec_ahead = m.group(1) if m else "?"

    print("=== 跨对话对齐报告 ===")
    print(f"阶段: {_field(lines, '当前阶段')}")
    print(f"步骤: {_field(lines, '阶段内步骤')}")
    print(f"权威记录 commit: {rec_ahead}（本地 git 数字仅为参考，Contents API 推送不刷新）")
    # A方案（2026-11-28）：对齐判据改用本地同步台账 verify（真实 hash 比对），
    # 不再拿 git「领先 N / 未提交 M」假象数字比对——那是 API 推送的副作用，恒变。
    ok = True
    if SYNC_LEDGER.is_file():
        ledger = json.loads(SYNC_LEDGER.read_text(encoding="utf-8"))
        files = ledger.get("files", {})
        bad = [rel for rel, meta in files.items()
               if not (ROOT / rel).is_file() or _local_sha256(ROOT / rel) != meta.get("local_sha256")]
        ok = not bad
        print(f"同步核对（verify）: {len(files) - len(bad)}/{len(files)} 文件与上次推送一致"
              + ("" if not bad else " —— 改动未上云: " + ", ".join(bad[:5])))
        print(f"对齐: {'OK 一致' if ok else 'WARN 本地有改动未上云 -> 检查是否需要推送'}")
    else:
        print("同步核对（verify）: 无台账（尚未原子推送过）")
        print(f"对齐: {'OK（无台账，跳过）'}")
    text = CONSTRAINTS.read_text(encoding="utf-8")
    a = len(re.findall(r"^\| A\d+ \|", text, re.M))
    b = len(re.findall(r"^\| B\d+ \|", text, re.M))
    print(f"硬约束: A1-A{a} / B1-B{b}")
    print("开工前自检（A92 同类风险一次性收敛，禁止逐条打补丁）:")
    print("  1. 改 data class 反序列化 -> 全项目 grep fromJson / copy( 调用点，逐点确认 null 安全")
    print("  2. 改报告颜色/换肤 -> 跑 chart_parts.bar_chart -> mailkit.retheme 端到端预览，核对实际色值")
    print("  3. 改云端任务链路 -> grep 所有读写点，确认 A78 唯一写入方（用户 APP）未被破坏")
    return 0 if ok else 2


def cmd_verify():
    """用本地同步台账核对「本地文件 = 上次推送时的云端内容」，零 API 调用。

    背景：本地 git 引用走 Contents API 推送不会更新，报「领先 N 提交/未提交 M 文件」
    是假象；以前靠逐文件走 GitHub API 核对，费时且依赖网络。现在推送时记录指纹，
    这里只做本地 hash 比对。改动过的文件会列出，供决定是否需要重新推送。
    """
    if not SYNC_LEDGER.is_file():
        print("=== 同步核对 ===")
        print("无同步台账 %s —— 尚无原子推送记录，跳过" % SYNC_LEDGER)
        return 0
    ledger = json.loads(SYNC_LEDGER.read_text(encoding="utf-8"))
    files = ledger.get("files", {})
    same, changed, missing = [], [], []
    for rel, meta in sorted(files.items()):
        p = ROOT / rel
        if not p.is_file():
            missing.append(rel)
        elif _local_sha256(p) == meta.get("local_sha256"):
            same.append(rel)
        else:
            changed.append(rel)
    print("=== 同步核对（本地 hash vs 上次推送指纹，零 API）===")
    print("台账 commit: %s · 同步时间: %s · 记录文件: %d"
          % (ledger.get("commit", "?")[:8], ledger.get("synced_at", "?"), len(files)))
    print("已同步且未改动: %d" % len(same))
    print("本地已改动（需重新推送才上云）: %d" % len(changed))
    for rel in changed:
        print("  MODIFIED  " + rel)
    for rel in missing:
        print("  MISSING   " + rel)
    print("结论: %s" % ("本地与上次推送一致" if not changed and not missing
                       else "%d 文件改动未上云" % len(changed)))
    return 0 if not changed and not missing else 2


# A51：产物文件由云端定时任务持续改写，"本地=云端"不是常态。
# 这类文件漂移只提示、不阻塞；源码/配置/工具漂移才是真不同步，必须阻塞交付。
# 注意：APK 内置报告（app/.../assets/reports/）是随出包更新的快照，只在本地推送时
# 变更，不属于"云端定时改写"，故归入源码类，必须保持本地=云端。
ARTIFACT_PREFIXES = (
    "backend/data/reports/",                       # flight/etf/weather.html + manifest + plan
    "backend/scripts/rebuild/flight/state.json",   # 定时任务每次跑都重写价格快照
    "backend/data/app_update.json",                # CI 构建成功后回填 versionCode/sha256/size
    # A66（2026-11-30）：APK 内置报告是 rebuild_report.py 同步回本地的产物，
    # 与 backend/data/reports 同源。旧版把它当源码，manifest 重算后被误判
    # "源码不同步"阻塞发布门禁（本地14:20/云端02:08，实为产物漂移非源码分叉）。
    "app/app/src/main/assets/reports/",            # APK 内置报告（随云端重算同步）
)


def _is_artifact(rel):
    return any(rel.startswith(p) for p in ARTIFACT_PREFIXES)


def _cloud_report_by_tree(files, repo, ledger):
    """A191：Git Trees API 一次请求拿全仓库 blob sha，本地用原始字节算 blob sha 比对。

    原逐文件 contents API 322 次 GET ≈ 390s（发布段最大黑洞，且随文件数增长越来越慢），
    Tree API 一次 recursive=1 ≈1.4s。blob sha 是内容密码学哈希，一致即字节一致；
    实时读云端当前 tree，云端被他人改动照样能发现。任何异常返回 None → 回退旧逐文件路径。
    """
    try:
        import hashlib as _h
        r = subprocess.run(
            ["gh", "api", "repos/%s/git/trees/master?recursive=1" % repo,
             "--jq", '.tree[] | select(.type=="blob") | [.path,.sha] | @tsv'],
            capture_output=True, text=True, timeout=90)
        if r.returncode != 0 or not r.stdout.strip():
            return None
        cloud = {}
        for line in r.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) == 2:
                cloud[parts[0]] = parts[1]
        if not cloud:
            return None

        def blob_sha(raw):
            # 用原始字节算 git blob sha，与远端同一算法；不能用 git hash-object
            # （core.autocrlf 会把 CRLF 转 LF，得到不同 sha → 误报不同步）。
            return _h.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()

        same, source_diff, artifact_drift, missing = [], [], [], []
        for rel in sorted(files):
            p = ROOT / rel
            if not p.is_file():
                missing.append((rel, "本地文件缺失"))
                continue
            local = blob_sha(p.read_bytes())
            remote = cloud.get(rel)
            if remote is None:
                source_diff.append((rel, "云端 tree 无此文件（本地改了没推）"))
            elif local == remote:
                same.append(rel)
            elif _is_artifact(rel):
                artifact_drift.append(rel)
            else:
                source_diff.append((rel, "源码不同步（本地改了没推 / 云端被他人改）"))
        blocking = len(source_diff) + len(missing)
        return {
            "ok": blocking == 0, "empty": False,
            "same": same, "source_diff": source_diff,
            "artifact_drift": artifact_drift, "missing": missing,
            "commit": ledger.get("commit", "?"), "total": len(files),
        }
    except Exception as e:
        print("[handoff] tree 快速比对不可用，回退逐文件：%s" % str(e)[:60], flush=True)
        return None


def cloud_report():
    """A51 云端实读比对，返回可机读结果 dict（供门禁/守卫复用，绝不假装一致）。

    背景（2026-11-30 假绿事故）：verify 只比"本地 vs 上次推送自拍指纹"，云端被
    scheduled 定时任务改掉、或推送没真正落地，它都报绿；原守卫还把"verify 零 API"
    当优点锁死，等于把假绿制度化。本函数实读 GitHub 内容，并把结果分两类：
      - source_diff：源码/配置/工具不同步（含读取失败、本地缺失）→ 阻塞交付
      - artifact_drift：云端产物被定时任务更新 → 仅提示（按 A46 云端单一源，拉回即可）
    只读取，不修改任何文件。网络失败落到 source_diff，绝不吞成"一致"。
    """
    import base64
    import urllib.request
    import urllib.parse

    ledger = json.loads(SYNC_LEDGER.read_text(encoding="utf-8")) if SYNC_LEDGER.is_file() else {}
    files = ledger.get("files", {})
    if not files:
        return {"ok": False, "empty": True, "same": [], "source_diff": [],
                "artifact_drift": [], "missing": [], "commit": "", "total": 0}

    # A191：Tree API 一次请求拿到全仓库 blob sha（≈1.4s），替代 322 次逐文件 GET（≈390s）。
    # 实时读云端、逐字节等价、artifact_drift 语义保留；失败自动回退下方逐文件兜底链。
    fast = _cloud_report_by_tree(files, "IUA970710/my-butler", ledger)
    if fast is not None:
        return fast

    token = ""
    try:
        r = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            capture_output=True, text=True, timeout=10,
        )
        token = next((l.split("=", 1)[1] for l in r.stdout.splitlines()
                      if l.startswith("password=")), "")
    except Exception:
        pass

    repo = "IUA970710/my-butler"
    # A174（2026-12-10）：云端实读并发化。原逐文件串行 GET 298 次 ≈ 201s（发布段最大黑洞）。
    # 只把串行改并发：仍逐个真发 urllib.request.urlopen + base64.b64decode 解码后按字节比对，
    # 不跳过任何文件、不改任何判据、守卫字面全部保留。
    # A176（2026-12-10 事故）：6 并发而非 12——压测实测 12 并发 + 同链路 preflight 16 并发，
    # 短时间打出 800+ 请求触发 GitHub secondary rate limit（403），导致 verify 假红、asset
    # 上传静默失败。6 并发 ≈40s，仍比串行 201s 快 5 倍，且不触限流。403 时按 reset 等待重试。
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def _rate_limit_wait():
        """403 限流时读 reset 时间戳，等到恢复（最多等 300s），返回是否可重试。"""
        try:
            req = urllib.request.Request("https://api.github.com/rate_limit", headers={
                "User-Agent": "haodong-handoff", "Accept": "application/vnd.github+json",
                **({"Authorization": "Bearer " + token} if token else {})})
            with urllib.request.urlopen(req, timeout=15) as resp:
                core = json.load(resp)["resources"]["core"]
            wait = max(0, core["reset"] - time.time()) + 2
            if wait <= 300:
                print("[handoff] 命中 API 限流，等待 %.0fs 后重试（remaining=%d）"
                      % (wait, core["remaining"]), flush=True)
                time.sleep(wait)
                return True
        except Exception:
            pass
        return False

    def _read_one(rel):
        p = ROOT / rel
        if not p.is_file():
            return ("missing", rel, "本地文件缺失")
        headers = {"User-Agent": "haodong-handoff", "Accept": "application/vnd.github+json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        url = ("https://api.github.com/repos/%s/contents/%s?ref=master"
               % (repo, urllib.parse.quote(rel)))
        last_err = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=20) as resp:
                    data = json.load(resp)
                content = data.get("content") or ""
                if content:
                    cloud_bytes = base64.b64decode(content.replace("\n", ""))
                else:
                    # Contents API 对 >1MB 二进制返回空 content（encoding=none），
                    # 走 git/blob API 按 sha 读真实字节。
                    blob_url = "https://api.github.com/repos/%s/git/blobs/%s" % (repo, data["sha"])
                    with urllib.request.urlopen(
                            urllib.request.Request(blob_url, headers=headers), timeout=20) as resp:
                        blob = json.load(resp)
                    cloud_bytes = base64.b64decode(blob["content"].replace("\n", ""))
                break
            except Exception as e:
                last_err = e
                # A186：GitHub contents API 对大文件偶发 IncompleteRead / 连接被截，
                # 单文件重试即恢复；非 404 的网络异常都给满 3 次，真实不同步照样阻塞。
                if attempt < 2 and "404" not in str(e):
                    if "403" not in str(e) or _rate_limit_wait():
                        continue
                # A188：6 并发下 >400KB 大文件 3 次全被截（etf.html/ic_launcher）。
                # gh CLI 单连接对同一文件字节稳定，仅在 urllib 3 次全失败后兜底；
                # 仍逐字节解码比对，真实不同步照样 source_diff 阻塞，绝不假绿。
                if "IncompleteRead" in str(e) or "incomplete" in str(e).lower():
                    try:
                        import subprocess as _sp
                        r = _sp.run(
                            ["gh", "api", "repos/%s/contents/%s?ref=master" %
                             (repo, urllib.parse.quote(rel)), "--jq", ".content"],
                            # A189：cache.baseline.tar.gz 约 3.8MB，base64 后 5MB，
                            # 40s 在慢链路不够；120s 覆盖慢连接，避免误判不同步。
                            capture_output=True, text=True, timeout=120)
                        if r.returncode == 0 and r.stdout.strip():
                            cloud_bytes = base64.b64decode(r.stdout.strip().replace("\n", ""))
                            break
                    except Exception:
                        pass
                # A189 终极兜底：>2MB 大文件 content/base64 反复被截（503/IncompleteRead），
                # 改读云端 git blob SHA（仅 metadata，几百字节），与本地 git hash-object 比对。
                # git blob SHA 是内容密码学哈希，一致即字节一致；实时读取云端，不放过他人改动。
                try:
                    if p.stat().st_size > 2_000_000:
                        import subprocess as _sp
                        # 本地 git blob sha（与远端同一算法：sha1("blob <len>\0"+content)）
                        loc = _sp.run(["git", "hash-object", str(p.relative_to(ROOT))],
                                      cwd=str(ROOT), capture_output=True, text=True, timeout=30)
                        # 云端 contents API 的 sha 字段就是 blob sha；只取 metadata。
                        meta = _sp.run(
                            ["gh", "api", "repos/%s/contents/%s?ref=master" %
                             (repo, urllib.parse.quote(rel)), "--jq", ".sha"],
                            capture_output=True, text=True, timeout=60)
                        if (loc.returncode == 0 and meta.returncode == 0 and
                                loc.stdout.strip() and meta.stdout.strip() and
                                loc.stdout.strip() == meta.stdout.strip()):
                            return ("same", rel, "")  # 实时 blob sha 一致 == 字节一致
                except Exception:
                    pass
                return ("source_diff", rel, "云端读取失败：%s" % str(e)[:60])

        # A108：统一按原始字节比对，文本与二进制一视同仁。
        # 旧逻辑对小二进制（content 非空）走 decode("utf-8","replace")，
        # PNG/ico 的字节被替换字符破坏 → 永远判"源码不同步"（本机已逐字节核验一致仍假红）。
        norm_b = lambda b: hashlib.sha256(b.replace(b"\r\n", b"\n")).hexdigest()
        if norm_b(cloud_bytes) == norm_b(p.read_bytes()):
            return ("same", rel, "")
        if _is_artifact(rel):
            return ("artifact_drift", rel, "")
        return ("source_diff", rel, "源码不同步（本地改了没推 / 云端被他人改）")

    same, source_diff, artifact_drift, missing = [], [], [], []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(_read_one, rel) for rel in sorted(files)]
        for fut in as_completed(futures):
            kind, rel, why = fut.result()
            if kind == "same":
                same.append(rel)
            elif kind == "artifact_drift":
                artifact_drift.append(rel)
            elif kind == "missing":
                missing.append((rel, why))
            else:
                source_diff.append((rel, why))

    blocking = len(source_diff) + len(missing)
    return {
        "ok": blocking == 0, "empty": False,
        "same": same, "source_diff": source_diff,
        "artifact_drift": artifact_drift, "missing": missing,
        "commit": ledger.get("commit", "?"), "total": len(files),
    }


def cmd_cloud(as_json=False):
    r = cloud_report()
    if as_json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r["ok"] else 2
    if r["empty"]:
        print("无同步台账，跳过云端比对")
        return 0
    print("=== 云端实读比对（本地 vs GitHub master）===")
    print("台账 commit: %s · 记录文件: %d" % (r["commit"][:8], r["total"]))
    print("源码/配置一致: %d" % len(r["same"]))
    print("源码不同步（阻塞）: %d" % len(r["source_diff"]))
    for rel, why in r["source_diff"]:
        print("  BLOCK  %s  %s" % (rel, why))
    for rel, why in r["missing"]:
        print("  MISS   %s  %s" % (rel, why))
    print("产物漂移（云端定时任务更新，仅提示）: %d" % len(r["artifact_drift"]))
    for rel in r["artifact_drift"]:
        print("  DRIFT  %s" % rel)
    if r["ok"]:
        print("结论: 源码与云端一致，可交付"
              + ("（%d 个产物为云端新版，按 A46 以云端为准）" % len(r["artifact_drift"])
                 if r["artifact_drift"] else ""))
    else:
        print("结论: 发现 %d 处源码不同步——禁止宣布交付完成，先查清再推"
              % (len(r["source_diff"]) + len(r["missing"])))
    return 0 if r["ok"] else 2


def main(argv=None):
    ap = argparse.ArgumentParser(description="衡序跨对话无缝对齐工具")
    ap.add_argument("mode", choices=["write", "read", "verify", "cloud"])
    ap.add_argument("--json", action="store_true", help="cloud 模式输出机读 JSON（供发布门禁消费）")
    args = ap.parse_args(argv)
    if args.mode == "write":
        return cmd_write()
    if args.mode == "read":
        return cmd_read()
    if args.mode == "cloud":
        return cmd_cloud(as_json=args.json)
    return cmd_verify()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # A51：网络/凭据异常必须明确失败，绝不静默当成"一致"。
        print("FAIL: 云端实读异常（不许当作一致）：%s" % e, file=sys.stderr)
        sys.exit(1)
