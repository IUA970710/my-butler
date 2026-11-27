#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""并发分段下载云端 APK 产物，解决海外 Azure 节点单连接慢的问题。

背景（2026-11-27 实测）：
  GitHub Actions 的产物下载会 303 跳转到 Azure blob
  （productionresultssa5.blob.core.windows.net）。国内到该节点的单连接
  只有 43~49 KB/s，10.5MB 要 4 分钟。并发 4 段实测 175 KB/s（4 倍），
  本脚本默认 8 段，进一步压到约 1 分钟。

用法：
  python tools/fetch_apk.py                       # 自动取最新成功构建的 APK
  python tools/fetch_apk.py --run 45986122421     # 指定 run id
  python tools/fetch_apk.py --workers 12          # 自定义并发段数
  python tools/fetch_apk.py --dry-run             # 只探测，不下载

特性：
  - 纯标准库（urllib/concurrent.futures/zipfile），无第三方依赖
  - 自动绕开本地 502 代理（显式禁用 proxy handler）
  - 校验：zip CRC + APK 结构（dex/manifest）+ 大小，坏包不落盘
  - 覆盖前自动备份旧包为 昊动_备份_MMDD_HHMM.apk
"""
import argparse
import concurrent.futures
import datetime as dt
import io
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
DEFAULT_REPO = "IUA970710/my-butler"
OUTPUT = PROJECT / "apk" / "haodong" / "昊动.apk"
API = "https://api.github.com"
WORKERS = 8
CONNECT_TIMEOUT = 30
READ_TIMEOUT = 120


def log(msg):
    print("[fetch_apk]", msg, flush=True)


def github_token():
    """从 git 凭证助手取 token，不依赖 gh CLI 是否在 PATH。"""
    r = subprocess.run(
        ["git", "credential", "fill"], cwd=PROJECT,
        input="protocol=https\nhost=github.com\n\n",
        capture_output=True, text=True,
    )
    for line in (r.stdout or "").splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1].strip()
    return ""


def opener():
    """显式禁用系统代理——本地代理 502，且实测直连/代理单连接都慢，并发均可提速。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api_get(url, tok, op):
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + tok,
        "Accept": "application/vnd.github+json",
        "User-Agent": "haodong-fetch-apk",
    })
    with op.open(req, timeout=CONNECT_TIMEOUT) as resp:
        import json
        return json.loads(resp.read())


def find_artifact(repo, run_id, tok, op):
    """定位 haodong-apk artifact；run_id 为空则取最近成功构建。"""
    if run_id:
        runs = [api_get(f"{API}/repos/{repo}/actions/runs/{run_id}", tok, op)]
    else:
        data = api_get(f"{API}/repos/{repo}/actions/runs?status=success&per_page=10", tok, op)
        runs = data.get("workflow_runs", [])
    for run in runs:
        arts = api_get(f"{API}/repos/{repo}/actions/runs/{run['id']}/artifacts", tok, op)
        for art in arts.get("artifacts", []):
            if art["name"] == "haodong-apk":
                return run["id"], art
    raise RuntimeError("未找到 haodong-apk 产物（指定 run=%s）" % run_id)


def resolve_blob_url(api_url, tok, op):
    """把 artifact API 地址解析成带签名的 blob 直链。

    GitHub 返回 303 -> Azure blob。urllib 自动跳转时会把 Authorization 头
    带到 blob，Azure 不认 GitHub token（401），故这里手动拦截 303 拿 Location，
    后续对 blob 的请求一律不带 Authorization。
    """
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    no_op = urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({}))
    req = urllib.request.Request(api_url, headers={
        "Authorization": "Bearer " + tok,
        "Accept": "application/vnd.github+json",
        "User-Agent": "haodong-fetch-apk",
    })
    cur = api_url
    for _ in range(5):  # API 可能 302 -> objects.githubusercontent.com -> 303 -> blob
        req = urllib.request.Request(cur, headers={
            "Authorization": "Bearer " + tok,
            "Accept": "application/vnd.github+json",
            "User-Agent": "haodong-fetch-apk",
        })
        try:
            no_op.open(req, timeout=CONNECT_TIMEOUT)
        except urllib.error.HTTPError as e:
            if e.code in (302, 303) and e.headers.get("Location"):
                nxt = e.headers["Location"]
                log(f"跳转 {e.code} -> {nxt.split('/')[2] if '//' in nxt else nxt[:40]}")
                # 后续跳不再带 Authorization（Azure blob 不认 GitHub token）
                if "blob.core.windows.net" in nxt:
                    return nxt
                cur = nxt
                continue
            raise
    raise RuntimeError("跳转次数超限，未拿到 blob 直链")


def fetch_range(url, op, start, end):
    """从 blob 直链下载单个 Range 段，返回 bytes（不带 Authorization）。"""
    req = urllib.request.Request(url, headers={
        "User-Agent": "haodong-fetch-apk",
        "Range": f"bytes={start}-{end}",
    })
    last = None
    for attempt in range(3):  # 单段失败重试 3 次
        try:
            with op.open(req, timeout=READ_TIMEOUT) as resp:
                data = resp.read()
            if len(data) != end - start + 1:
                raise RuntimeError(f"段长度不符: {len(data)} != {end-start+1}")
            return data
        except Exception as e:
            last = e
            if attempt < 2:
                import time
                time.sleep(1 + attempt)
    raise RuntimeError(f"段 {start}-{end} 下载失败: {last}")


def validate_apk(raw_zip):
    """校验 zip + APK 结构，返回 APK 字节。"""
    zf = zipfile.ZipFile(io.BytesIO(raw_zip))
    bad = zf.testzip()
    if bad is not None:
        raise RuntimeError(f"zip CRC 损坏: {bad}")
    names = zf.namelist()
    apk_names = [n for n in names if n.lower().endswith(".apk")]
    if not apk_names:
        raise RuntimeError(f"产物里没有 apk: {names[:5]}")
    apk = zf.read(apk_names[0])
    inner = zipfile.ZipFile(io.BytesIO(apk))
    inner_names = inner.namelist()
    if inner.testzip() is not None:
        raise RuntimeError("APK zip CRC 损坏")
    if not any(n.endswith(".dex") for n in inner_names) or "AndroidManifest.xml" not in inner_names:
        raise RuntimeError("APK 结构异常（缺 dex/manifest）")
    return apk


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--run", default=None, help="指定 workflow run id，默认取最近成功构建")
    ap.add_argument("--artifact-id", default=None, help="直接指定 artifact id，跳过查询")
    ap.add_argument("--workers", type=int, default=WORKERS)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    tok = github_token()
    if not tok:
        raise RuntimeError("未取到 GitHub 凭据（git credential fill 为空）")
    op = opener()

    if a.artifact_id:
        run_id, art = "(指定)", {"id": int(a.artifact_id), "name": "haodong-apk"}
    else:
        run_id, art = find_artifact(a.repo, a.run, tok, op)
    log(f"run={run_id} artifact={art['name']} id={art['id']}")

    import json
    meta = api_get(f"{API}/repos/{a.repo}/actions/artifacts/{art['id']}", tok, op)
    total = meta.get("size_in_bytes") or 0
    if not total:
        raise RuntimeError("artifact 元数据无大小，无法分段")
    log(f"产物大小 {total/1024/1024:.2f} MB，并发 {a.workers} 段")

    if a.dry_run:
        log("dry-run：未下载")
        return

    # 先解析 303 拿到带签名的 blob 直链（签名有时效，每次现取）
    api_url = f"{API}/repos/{a.repo}/actions/artifacts/{art['id']}/zip"
    url = resolve_blob_url(api_url, tok, op)
    log("已解析 blob 直链（带签名）")
    seg_size = 1 << 20  # 每段 1MB
    segments = []
    for start in range(0, total, seg_size):
        end = min(start + seg_size - 1, total - 1)
        segments.append((start, end))

    import time
    t0 = time.time()
    parts = [None] * len(segments)
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
        futs = {pool.submit(fetch_range, url, op, s, e): i
                for i, (s, e) in enumerate(segments)}
        for fut in concurrent.futures.as_completed(futs):
            i = futs[fut]
            parts[i] = fut.result()
    raw = b"".join(parts)
    if len(raw) != total:
        raise RuntimeError(f"合并长度不符: {len(raw)} != {total}")
    elapsed = time.time() - t0
    log(f"下载完成 {elapsed:.1f}s，聚合速率 {len(raw)/elapsed/1024:.0f} KB/s")

    apk = validate_apk(raw)
    log(f"校验通过：APK {len(apk)/1024/1024:.2f} MB")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    if OUTPUT.exists():
        stamp = dt.datetime.now().strftime("%m%d_%H%M")
        backup = OUTPUT.with_name(f"昊动_备份_{stamp}.apk")
        shutil.copy2(OUTPUT, backup)
        log(f"旧包已备份: {backup.name}")
    OUTPUT.write_bytes(apk)
    log(f"已写出: {OUTPUT} （{len(apk)} bytes）")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception as e:
        log("FAIL: %s" % e)
        sys.exit(1)
