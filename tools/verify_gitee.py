#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 Gitee 私有仓库 Release 附件下载链路是否适合做 APP 更新源（B1）。

用法：
    GITEE_TOKEN=xxx python tools/verify_gitee.py --owner iua970710 --repo haodong-apk --asset haodong.apk

检查四件事：
1. releases/latest 能否用 token 读到（私有仓库权限是否够）
2. 附件的下载接口是否 302 到国内 CDN、Location 是否泄露 token
3. 是否支持 HTTP Range 分段（决定 APP 8 段并发能否生效）
4. 8 段并发真实速度（对比 GitHub 的 247 KB/s）

只读，不修改任何仓库内容；token 只从环境变量读，不落盘、不打印。
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from _common import no_redirect_opener

BASE = "https://gitee.com/api/v5/repos"


def _get(url, token, headers=None, follow=True):
    h = {"Accept": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    if follow:
        return urllib.request.urlopen(req, timeout=20)
    try:
        return no_redirect_opener().open(req, timeout=20)
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308):
            return e.headers.get("Location")
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--owner", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--asset", default="haodong.apk")
    args = ap.parse_args()
    token = os.environ.get("GITEE_TOKEN", "").strip()
    if not token:
        print("ERROR: 请设置环境变量 GITEE_TOKEN")
        return 2
    masked = token[:4] + "***" + token[-4:]
    print(f"token={masked} repo={args.owner}/{args.repo}")

    # 1. releases/latest
    try:
        resp = _get(f"{BASE}/{args.owner}/{args.repo}/releases/latest?access_token={token}", token)
        rel = json.load(resp)
        print(f"[1] releases/latest OK: id={rel.get('id')} tag={rel.get('tag_name')}")
    except Exception as e:
        print(f"[1] FAIL releases/latest: {type(e).__name__} {e}")
        return 1
    rid = rel.get("id")
    if not rid:
        print("[1] FAIL 没有 release，CI 尚未双推到 Gitee")
        return 1

    # 2. attach_files
    try:
        resp = _get(f"{BASE}/{args.owner}/{args.repo}/releases/{rid}/attach_files?access_token={token}", token)
        atts = json.load(resp)
        print(f"[2] attach_files OK: count={len(atts)}")
    except Exception as e:
        print(f"[2] FAIL attach_files: {type(e).__name__} {e}")
        return 1
    att = next((a for a in atts if a.get("name") == args.asset), None)
    if not att:
        print(f"[2] FAIL 找不到附件 {args.asset}，现有: {[a.get('name') for a in atts]}")
        return 1
    aid = att.get("id")
    total = int(att.get("file_size") or 0)
    print(f"[2] 目标附件: id={aid} size={total}")

    dl = f"{BASE}/{args.owner}/{args.repo}/releases/{rid}/attach_files/{aid}/download?access_token={token}"

    # 3. 302 Location
    try:
        loc = _get(dl, token, follow=False)
        host = loc.split("/")[2] if isinstance(loc, str) and "://" in loc else "?"
        leaked = "token" in loc.lower() or token in (loc or "")
        print(f"[3] 302 OK: host={host} location_leaks_token={leaked}")
    except Exception as e:
        print(f"[3] FAIL 302: {type(e).__name__} {e}")
        return 1

    # 4a. Range 是否生效（用最终 Location 或带 token 的 download URL）
    probe_url = loc if isinstance(loc, str) and "://" in loc else dl
    try:
        req = urllib.request.Request(probe_url, headers={"Range": "bytes=0-1023"})
        resp = urllib.request.urlopen(req, timeout=20)
        code = resp.status
        cr = resp.headers.get("Content-Range")
        n = len(resp.read(2048))
        resp.close()
        range_ok = code == 206
        print(f"[4a] Range: code={code} content_range={cr} bytes={n} -> {'OK 可分段' if range_ok else 'IGNORED 不可分段'}")
    except Exception as e:
        range_ok = False
        print(f"[4a] Range FAIL: {type(e).__name__} {e}")

    # 4b. 单连接 vs 8 段并发速度
    def seg(i, parts=8):
        if not total:
            return 0
        step = total // parts
        s = i * step
        e = min(s + step - 1, total - 1)
        req = urllib.request.Request(probe_url, headers={"Range": f"bytes={s}-{e}"})
        resp = urllib.request.urlopen(req, timeout=40)
        got = 0
        while True:
            b = resp.read(65536)
            if not b:
                break
            got += len(b)
        resp.close()
        return got

    t0 = time.time()
    got_single = seg(0, 1) if range_ok else 0
    if got_single:
        d = max(time.time() - t0, 0.01)
        print(f"[4b] 单连接: {got_single*8//1024//int(d)} KB/s（推算全量 {total/1024/d:.0f}KB/{d:.1f}s）")

    t0 = time.time()
    with ThreadPoolExecutor(8) as ex:
        got = sum(ex.map(seg, range(8)))
    d = max(time.time() - t0, 0.01)
    kb = got // 1024
    print(f"[4b] 8段并发: {kb//int(d)} KB/s, 实际下载 {got}/{total} bytes 用时 {d:.1f}s")
    print(f"[结论] {'适合 B1：Gitee 可作首选源' if range_ok and kb//int(d) >= 400 else '需谨慎：分段不可用或速度不足，考虑单连接 Gitee 回退'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
