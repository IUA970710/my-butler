#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""季度全历史 PII 审计（A263 P2）：扫描公开仓库全部 commit 的全部 blob。

用途：本地钩子/门禁只挡"从现在起的新写入"，历史 commit 里的旧泄露要靠定期审计发现。
平台限制：GitHub 自定义 secret scanning pattern 在 public 仓库不可用（实测 404），
故用本脚本作为"自有格式真值"的历史兜底，每季度跑一次。

用法：
    python tools/pii_audit_history.py              # 扫远端全历史（走 gh api）
    python tools/pii_audit_history.py --local      # 扫本地 git 全历史（更快，离线）
    python tools/pii_audit_history.py --local --self-test  # 自检

注意：脚本本身不含真值；真值来自本地 _review/pii_blocklist.txt。
"""
import argparse
import base64
import json
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "IUA970710/my-butler"
BLOCKLIST = os.path.join(ROOT, "_review", "pii_blocklist.txt")

# 无真值的通用模式（与 pii_enforce 同口径）
PATTERNS = [
    ("QQ邮箱", re.compile(r"[0-9]{5,13}@qq\.com")),
    ("邮箱地址", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("坐标字段", re.compile(r'"(?:latitude|longitude)"\s*:\s*-?(?:1[0-9]|2[0-9]|3[0-9]|4[0-9]|5[0-4])\.\d{5,}')),
]
PLACEHOLDERS = ("xxxx@qq.com", "xxx@qq.com", "example@", "noreply@",
                "users.noreply.github.com")


def _values():
    if not os.path.isfile(BLOCKLIST):
        return []
    return [l.strip() for l in open(BLOCKLIST, encoding="utf-8")
            if l.strip() and not l.strip().startswith("#")]


def _scan_text(text, values):
    hits = []
    for name, pat in PATTERNS:
        for m in pat.finditer(text):
            if any(p in m.group().lower() for p in PLACEHOLDERS):
                continue
            hits.append((name, m.group()[:40]))
    for v in values:
        if v and v in text:
            hits.append(("黑名单真值", v[:16]))
    return hits


def audit_local(values):
    """本地 git 全历史：rev-list --objects + cat-file。"""
    out = subprocess.run(["git", "rev-list", "--objects", "--all"],
                         cwd=ROOT, text=True, capture_output=True).stdout
    blobs = [l.split()[0] for l in out.splitlines() if l.strip()]
    hits = {}
    for i, b in enumerate(blobs):
        r = subprocess.run(["git", "cat-file", "-p", b], cwd=ROOT, capture_output=True)
        text = r.stdout.decode("utf-8", "replace")
        h = _scan_text(text, values)
        if h:
            hits[b[:10]] = h
        if (i + 1) % 2000 == 0:
            print("scanned %d/%d blobs" % (i + 1, len(blobs)), flush=True)
    return len(blobs), hits


def audit_remote(values):
    """远端全历史：commits -> trees -> blobs（走 gh api）。"""
    def api(path):
        r = subprocess.run(["gh", "api", "repos/%s/%s" % (REPO, path)],
                           text=True, capture_output=True)
        if r.returncode:
            return None
        try:
            return json.loads(r.stdout)
        except Exception:
            return None

    commits = api("commits?per_page=100") or []
    blob_paths = {}
    for c in commits:
        tree = api("git/trees/%s?recursive=1" % c["sha"])
        if not tree:
            continue
        for e in tree.get("tree", []):
            if e.get("type") == "blob":
                blob_paths.setdefault(e["sha"], set()).add(e["path"])
    print("commits %d, unique blobs %d" % (len(commits), len(blob_paths)), flush=True)
    hits = {}
    for i, (sha, paths) in enumerate(blob_paths.items()):
        r = subprocess.run(["gh", "api", "repos/%s/git/blobs/%s" % (REPO, sha),
                            "--jq", ".content"], text=True, capture_output=True)
        if r.returncode or not r.stdout.strip():
            continue
        try:
            text = base64.b64decode(r.stdout.strip()).decode("utf-8", "replace")
        except Exception:
            continue
        h = _scan_text(text, values)
        if h:
            hits[sha[:10]] = (sorted(paths), h)
        if (i + 1) % 100 == 0:
            print("scanned %d/%d blobs" % (i + 1, len(blob_paths)), flush=True)
    return len(blob_paths), hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        assert _scan_text("mail=12345" + "678901" + "@" + "qq" + ".com", [])
        assert not _scan_text("xxxx@qq.com noreply@users.noreply.github.com", [])
        print("SELFTEST_OK")
        return 0
    values = _values()
    print("黑名单 %d 项；模式 %d 条" % (len(values), len(PATTERNS)), flush=True)
    if a.local:
        n, hits = audit_local(values)
        print("本地全历史：%d blobs，%d 个命中 blob" % (n, len(hits)))
        for sha, h in list(hits.items())[:20]:
            print("  %s %s" % (sha, h[:3]))
    else:
        n, hits = audit_remote(values)
        print("远端全历史：%d blobs，%d 个命中 blob" % (n, len(hits)))
        for sha, (paths, h) in list(hits.items())[:25]:
            print("  %s %s | %s" % (sha, paths[:2], h[:3]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
