#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""双源核验一条龙：GitHub Release + Gitee 加速源 tag/sha/size 对齐。

替代 2026-11-28 反复手写的 /tmp/verify_both.py + verify_gitee*.py。

用法：
  python tools/verify_release.py                                  # 期望值从 GitHub 云端清单读
  python tools/verify_release.py --version-code 21 --sha256 <sha> --size 11008624

要点：
  - 期望值默认从 GitHub 云端 backend/data/app_update.json 读——本地那份 A24 故意不推，
    可能滞后（v20），不能当权威；
  - Gitee API 不返回内容哈希；A349 起必须实际下载附件流式实算 SHA-256 并比 size，禁止只查 tag/name 造成双源分叉假绿；
  - GitHub asset 的 digest 字段兼容 sha256:/原始 hex 两种格式；
  - token：GitHub 走 env/本机凭据库；Gitee 走 env/本机 Windows 凭据库（A343/A348：绝不再从交付 APK 解析）。
"""
import argparse
import base64
import hashlib
import json
import os
import sys
import time
import urllib.request

from _common import (GITHUB_API, DEFAULT_REPO, APK_ASSET_NAME,
                     github_token, gh_headers, gitee_token, make_logger)
from push_gitee import api

log = make_logger("verify_release")


def gh_get(path, tok, op):
    req = urllib.request.Request("%s%s" % (GITHUB_API, path),
                                 headers=gh_headers(tok, "haodong-verify"))
    with op.open(req, timeout=20) as r:
        return json.load(r)


def artifact_matches(downloaded_bytes, downloaded_sha, expected_bytes, expected_sha):
    """A349：双源交付同一字节流：下载实算字节数 + SHA-256 均逐字匹配才算 OK。"""
    return (downloaded_bytes == expected_bytes
            and downloaded_sha.lower() == expected_sha.lower())


def download_sha256(url, timeout=180):
    """A349：真实下载公开附件并流式实算 SHA-256，返回 (bytes, sha256_hex, seconds)。
    Gitee API 无内容哈希，只查 tag/name/size 曾在 v250 放过双源分叉假绿。"""
    h = hashlib.sha256()
    total = 0
    t0 = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": "haodong-verify", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            h.update(chunk)
    return total, h.hexdigest(), time.time() - t0


def cloud_gate(log):
    """A51 云端源码实读门禁；A362 可独立成段与制品下载重叠执行，判据/日志保持原样。"""
    import handoff
    rep = handoff.cloud_report()
    cloud_ok = rep["ok"] and not rep["empty"]
    log("云端实读: 源码一致 %d / 不同步 %d / 产物漂移 %d -> %s"
        % (len(rep["same"]), len(rep["source_diff"]),
           len(rep["artifact_drift"]), "OK" if cloud_ok else "FAIL"))
    for rel, why in rep["source_diff"][:8]:
        log("  BLOCK  %s  %s" % (rel, why))
    return cloud_ok


def main(argv=None):
    ap = argparse.ArgumentParser(description="双源核验 GitHub + Gitee")
    ap.add_argument("--version-code", type=int, default=0)
    ap.add_argument("--sha256", default="")
    ap.add_argument("--size", type=int, default=0)
    ap.add_argument("--apk", default="apk/hengxu/衡序.apk")
    ap.add_argument("--skip-cloud-gate", action="store_true",
                    help="A51：默认强制云端实读门禁；仅诊断时可跳过")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--assets-only", action="store_true",
                      help="A362：只做两源资产实下载/摘要门禁，供发布器与原子推送并行；云端源码门禁随后单独强制")
    mode.add_argument("--cloud-only", action="store_true",
                      help="A362：只做云端源码实读门禁；配合 --assets-only 两段共同等价于默认完整核验")
    a = ap.parse_args(argv)
    if a.cloud_only:
        return 0 if cloud_gate(log) else 2

    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    gtok = github_token()
    if not gtok:
        raise RuntimeError("未取到 GitHub 凭据")

    vc, sha, size = a.version_code, a.sha256, a.size
    if not (vc and sha and size):
        raw = gh_get("/repos/%s/contents/backend/data/app_update.json" % DEFAULT_REPO,
                     gtok, op)
        m = json.loads(base64.b64decode(raw["content"]))
        vc = vc or m["versionCode"]
        sha = sha or m["sha256"]
        size = size or m["size"]
        log("期望值来自云端清单 v%s size=%s sha=%s" % (vc, size, sha[:12]))

    ok = True
    # 1. GitHub Release
    rel = gh_get("/repos/%s/releases/latest" % DEFAULT_REPO, gtok, op)
    asset = next((x for x in rel["assets"] if x["name"] == APK_ASSET_NAME), None)
    gh_sha = ""
    if asset:
        gh_sha = (asset.get("sha256") or asset.get("digest", "").replace("sha256:", ""))
    # 项目约定：GitHub Release 用固定别名 tag=latest，CI 每次覆盖同一个 release
    # （不是 v{versionCode}）。版本正确性由 asset 的 sha/size 与云端清单比对保证。
    # 2026-11-28 首次实跑暴露：原按 v{versionCode} 判定导致误报 FAIL。
    gh_ok = (asset is not None
             and asset["size"] == size and gh_sha.lower() == sha.lower())
    log("GITHUB tag=%s size=%s sha=%s -> %s" % (
        rel["tag_name"], asset["size"] if asset else "?", gh_sha[:12],
        "OK" if gh_ok else "FAIL"))
    ok = ok and gh_ok

    # 2. Gitee
    # A343：公开 Gitee 镜像可匿名验证；有本机环境令牌则复用，绝不再从交付 APK 提取。
    gt = gitee_token()
    # A278（v126）：Gitee /releases 按 tag 升序返回，per_page=100 只到 v125，
    # 从此版本起 v126 落在第 101 条被截断 → 双源核验假 FAIL。
    # 优先按 tag 精确查（单 release 端点，不受分页影响），失败再翻页兜底。
    grel = None
    st_tag, by_tag = api("GET", "/releases/tags/v%d" % vc, gt)
    if st_tag == 200 and isinstance(by_tag, dict) and by_tag.get("tag_name") == "v%d" % vc:
        grel = by_tag
    else:
        page = 1
        while page <= 10 and grel is None:
            st, rels = api("GET", "/releases?per_page=100&page=%d" % page, gt)
            if st != 200 or not isinstance(rels, list) or not rels:
                break
            grel = next((r for r in rels if isinstance(r, dict)
                         and r.get("tag_name") == "v%d" % vc), None)
            page += 1
    gasset = None
    if grel:
        # 内嵌 assets 常缺 size；attach_files 端点更可靠
        st2, atts = api("GET", "/releases/%s/assets" % grel["id"], gt)
        if st2 != 200 or not isinstance(atts, list):
            st2, atts = api("GET", "/releases/%s/attach_files" % grel["id"], gt)
        if isinstance(atts, list):
            gasset = next((x for x in atts if x.get("name") == APK_ASSET_NAME), None)
    g_ok = bool(grel and gasset)
    if g_ok and gasset.get("browser_download_url"):
        try:
            nbytes, actual_sha, secs = download_sha256(gasset["browser_download_url"])
            g_ok = artifact_matches(nbytes, actual_sha, size, sha)
            log("GITEE tag=%s asset=%s bytes=%d sha=%s -> %s（实下载实算 %.1fs，期望 bytes=%d sha=%s）" % (
                grel["tag_name"], gasset.get("name"), nbytes, actual_sha, "OK" if g_ok else "FAIL",
                secs, size, sha.lower()))
        except Exception as e:
            g_ok = False
            log("GITEE tag=%s asset=%s -> FAIL（附件下载/实算失败：%s）" % (
                grel["tag_name"] if grel else "?", gasset.get("name") if gasset else "?", str(e)[:140]))
    else:
        log("GITEE tag=%s asset=%s -> FAIL（缺 release/附件/下载 URL）" % (
            grel["tag_name"] if grel else "?", gasset.get("name") if gasset else "?"))
    ok = ok and g_ok

    # 3. A51 云端实读门禁：双源 APK 对齐 ≠ 源码/配置已上云。
    # 假绿事故教训：verify 只比本地自拍指纹，云端被定时任务改或推送没落地都报绿。
    # 发布前必须实读 GitHub 逐文件比对；源码不同步直接阻塞，产物漂移仅提示。
    cloud_ok = True
    if not a.skip_cloud_gate and not a.assets_only:
        cloud_ok = cloud_gate(log)
    ok = ok and cloud_ok
    log("结论: %s" % ("双源 + 云端一致门禁通过" if ok else "发布门禁未通过"))
    return 0 if ok else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log("FAIL: %s" % e)
        sys.exit(1)
