#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地补推 Gitee 加速源（A343/A348）：环境变量或本机凭据库读写入令牌 → 建 release → 上传 APK。

替代 2026-11-28 反复手写的 /tmp/gitee_push*.py。CI 正常双推时用不到；
仅在 CI 未推 / 需手动补推时运行。

用法：
  python tools/publish_gitee.py --version-code 21 --version-name 0.3.0 --notes "A32 湿度对齐"
  python tools/publish_gitee.py --version-code 21 --version-name 0.3.0 --apk path/to.apk
  GITEE_TOKEN=xxx python tools/publish_gitee.py --version-code 21 --version-name 0.3.0

设计（固化 2026-11-28 三个踩坑）：
  - 写入令牌由 _common.gitee_token() 取（env GITEE_TOKEN 优先，其次本机 Windows 凭据库）；
    绝不再从 APK 解析或内嵌任何凭据，只在内存持有，不进仓库/APK/日志；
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
from push_gitee import api, list_releases, upload_asset

log = make_logger("publish_gitee")
DEFAULT_APK = "apk/hengxu/衡序.apk"


def main(argv=None):
    ap = argparse.ArgumentParser(description="本地补推 Gitee 加速源")
    ap.add_argument("--apk", default=DEFAULT_APK)
    ap.add_argument("--version-code", type=int, required=True)
    ap.add_argument("--version-name", required=True)
    ap.add_argument("--notes", default="")
    a = ap.parse_args(argv)

    if not os.path.isfile(a.apk):
        raise RuntimeError("APK 不存在: %s" % a.apk)
    # A343/A348：发布写入凭据只来自本机 env/凭据库，绝不从 APK 提取。
    tok = gitee_token()
    if not tok:
        raise RuntimeError("GITEE_TOKEN 为空：请配置本机发布凭据 gitee.com 或进程环境（绝不写入 APK/仓库）")

    tag = "v%d" % a.version_code
    # 分页拉全量，避免 tag 靠后时误判"不存在"
    rels = list_releases(tok)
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
