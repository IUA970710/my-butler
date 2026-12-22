#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地补推 Gitee 加速源：从 APK dex 提取构建期 token → 建 release → 上传 APK。

替代 2026-11-28 反复手写的 /tmp/gitee_push*.py。CI 正常双推时用不到；
仅在 CI 未推 / 需手动补推时运行。

用法：
  python tools/publish_gitee.py --version-code 21 --version-name 0.3.0 --notes "A32 湿度对齐"
  python tools/publish_gitee.py --version-code 21 --version-name 0.3.0 --apk path/to.apk
  GITEE_TOKEN=xxx python tools/publish_gitee.py --version-code 21 --version-name 0.3.0

设计（固化 2026-11-28 三个踩坑）：
  - token 优先环境变量；为空时从 APK dex 提取 32-hex 候选，用 /user 探活命中，
    只在内存持有，不落盘、不打印 token 值；
  - 建 release 必带 target_commitish=master（Gitee 必需，缺了报 400）；
  - 列 releases 用 per_page=100（历史踩坑：v21 不在前 5 条导致误判不存在）；
  - 同名 tag 旧 release 先删后建，保证 releases/latest 指向本次包；
  - 复用 push_gitee.upload_asset，附件名强制 haodong.apk（APP 精确匹配）。
"""
import argparse
import json
import os
import re
import sys
import urllib.request
import zipfile

from _common import APK_ASSET_NAME, make_logger, gitee_token
from push_gitee import api, upload_asset

log = make_logger("publish_gitee")
DEFAULT_APK = "apk/haodong/昊动.apk"


def token_from_apk(apk_path):
    """从 APK dex 提取构建期注入的 Gitee token（内存操作，不打印 token）。"""
    cands = set()
    with zipfile.ZipFile(apk_path) as z:
        for n in z.namelist():
            if n.endswith(".dex"):
                for m in re.finditer(rb"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", z.read(n)):
                    cands.add(m.group().decode())
    log("dex 32-hex 候选 %d 个，逐个探活" % len(cands))
    for c in cands:
        try:
            req = urllib.request.Request(
                "https://gitee.com/api/v5/user?access_token=%s" % c,
                headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                d = json.load(resp)
            if d.get("login"):
                log("token 探活成功 login=%s" % d["login"])
                return c
        except Exception:
            continue
    return ""


def main(argv=None):
    ap = argparse.ArgumentParser(description="本地补推 Gitee 加速源")
    ap.add_argument("--apk", default=DEFAULT_APK)
    ap.add_argument("--version-code", type=int, required=True)
    ap.add_argument("--version-name", required=True)
    ap.add_argument("--notes", default="")
    a = ap.parse_args(argv)

    if not os.path.isfile(a.apk):
        raise RuntimeError("APK 不存在: %s" % a.apk)
    tok = gitee_token() or token_from_apk(a.apk)
    if not tok:
        raise RuntimeError("GITEE_TOKEN 为空且 dex 未提取到有效 token")

    tag = "v%d" % a.version_code
    # 分页拉全量，避免 tag 靠后时误判"不存在"
    st, rels = api("GET", "/releases?per_page=100", tok)
    if st not in (200, 201) or not isinstance(rels, list):
        raise RuntimeError("列 releases 失败 HTTP=%s %s" % (st, str(rels)[:120]))
    for rel in rels:
        if rel.get("tag_name") == tag:
            dc, _ = api("DELETE", "/releases/%s" % rel["id"], tok)
            log("删旧 release %s id=%s HTTP=%s" % (tag, rel["id"], dc))

    payload = {
        "tag_name": tag,
        "name": "v%d / %s" % (a.version_code, a.version_name),
        "body": a.notes or ("衡序 APK %s" % a.version_name),
        "prerelease": False,
        "target_commitish": "master",
    }
    st, rel = api("POST", "/releases", tok, payload)
    if st not in (200, 201) or not isinstance(rel, dict) or not rel.get("id"):
        raise RuntimeError("建 release 失败 HTTP=%s %s" % (st, str(rel)[:150]))
    rid = rel["id"]
    log("release 建好 id=%s tag=%s" % (rid, tag))

    st2, up = upload_asset(rid, a.apk, tok)
    if st2 not in (200, 201):
        raise RuntimeError("上传附件失败 HTTP=%s %s" % (st2, str(up)[:150]))
    aid = up.get("id") if isinstance(up, dict) else "?"
    log("DONE tag=%s release_id=%s asset_id=%s name=%s" % (tag, rid, aid, APK_ASSET_NAME))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log("FAIL: %s" % e)
        sys.exit(1)
