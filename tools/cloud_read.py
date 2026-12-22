#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云端只读工具：统一封装 GitHub 内容 / 通知 / 运行记录读取。

背景（2026-11-30）：排查机票双弹、APP 旧戳、一次性 cron 不触发时，
反复手写 `git credential fill` + base64 解码 + urllib 请求，既易错又不复用。
本工具**只读**，绝不修改任何云端文件。

用法：
  python tools/cloud_read.py file <repo-relative-path>
  python tools/cloud_read.py notices [n]                 # 默认最近 8 条
  python tools/cloud_read.py runs [workflow] [n]         # 默认 scheduled.yml 最近 12 次

也可作为模块 import：read_file / read_json / notices / runs。
"""
from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import urllib.parse
import urllib.request

REPO = "IUA970710/my-butler"
BRANCH = "master"
API = "https://api.github.com"


def token() -> str:
    """取 GitHub token：环境变量优先（CI 注入 GH_TOKEN），再 git credential。

    A142：CI 无 git credential，旧版只读 credential 导致 token 空、
    contents API 匿名限流/404，preflight 把全部文件误判 missing。
    """
    import os
    for key in ("GH_TOKEN", "GITHUB_TOKEN"):
        value = os.environ.get(key, "").strip()
        if value:
            return value
    try:
        r = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            capture_output=True, text=True, timeout=12,
        )
        return next((l.split("=", 1)[1] for l in (r.stdout or "").splitlines()
                     if l.startswith("password=")), "")
    except Exception:
        return ""


def opener():
    """显式空代理：部分环境系统代理会拦截 api.github.com 导致误判云端不可达。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _get(path: str, params: dict | None = None):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {"User-Agent": "haodong-cloud-read", "Accept": "application/vnd.github+json"}
    t = token()
    if t:
        headers["Authorization"] = "Bearer " + t
    with opener().open(urllib.request.Request(url, headers=headers), timeout=30) as resp:
        return json.load(resp)


def read_file(rel: str, branch: str = BRANCH) -> str:
    """读仓库文件原文（自动 base64 解码），失败直接抛异常，绝不吞成空内容。"""
    data = _get("/repos/%s/contents/%s" % (REPO, urllib.parse.quote(rel, safe="/")),
                {"ref": branch})
    return base64.b64decode(data["content"].replace("\n", "")).decode("utf-8", "replace")


def read_json(rel: str, branch: str = BRANCH):
    return json.loads(read_file(rel, branch))


def notices() -> list:
    return read_json("backend/data/notifications/notices.json")


def runs(workflow: str = "scheduled.yml", per_page: int = 20) -> list:
    return _get("/repos/%s/actions/workflows/%s/runs" % (REPO, workflow),
                {"per_page": per_page}).get("workflow_runs", [])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="衡序云端只读工具")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("file"); p.add_argument("path")
    p = sub.add_parser("notices"); p.add_argument("n", type=int, nargs="?", default=8)
    p = sub.add_parser("runs")
    p.add_argument("workflow", nargs="?", default="scheduled.yml")
    p.add_argument("n", type=int, nargs="?", default=12)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "file":
            sys.stdout.write(read_file(args.path))
        elif args.cmd == "notices":
            arr = notices()
            print("TOTAL", len(arr))
            for x in arr[-args.n:]:
                print(x.get("created_at"), "|", x.get("task_id"), "|", x.get("title", "")[:60])
        elif args.cmd == "runs":
            for r in runs(args.workflow, args.n):
                print(r["created_at"], "|", r["event"], "|", r["conclusion"], "|", r["id"])
    except Exception as e:
        print("CLOUD_READ_ERROR", type(e).__name__, str(e)[:200], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
