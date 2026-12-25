#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清理 Gitee APK 镜像仓库旧 release 附件，避免 1GB 仓库附件配额耗尽（A341b）。

Gitee 对每个仓库的附件总量限额 1GB，每个 release 的 haodong.apk 约 50MB；
历史 release 累积 200+ 份会令新版本 attach_files 报 400「文件大小已超出仓库附件配额」。
默认保留最近 N 个版本（N=3，足够 APP 更新与回滚），仅删旧 release 对象，不动 tag 与 GitHub 权威副本。
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import gitee_token, make_logger
from publish_gitee import token_from_apk
from push_gitee import api, list_releases

log = make_logger("cleanup_gitee")


def tag_num(rel):
    tag = str(rel.get("tag_name", "v0"))
    digits = "".join(ch for ch in tag.lstrip("v") if ch.isdigit())
    return int(digits or 0)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, default=3)
    ap.add_argument("--apk", default="app/app/build/outputs/apk/debug/app-debug.apk")
    ap.add_argument("--apply", action="store_true", help="真正删除；默认仅打印计划")
    a = ap.parse_args(argv)
    tok = gitee_token() or token_from_apk(a.apk)
    if not tok:
        raise RuntimeError("GITEE_TOKEN 为空且 dex 未提取到有效 token")
    rels = sorted(list_releases(tok), key=tag_num)
    stale = rels[:-a.keep] if a.keep > 0 else rels
    log("releases=%d keep=%d 待清理=%d" % (len(rels), min(a.keep, len(rels)), len(stale)))
    if not a.apply:
        log("dry-run: %s ... %s" % (stale[0].get("tag_name") if stale else "-",
                                   stale[-1].get("tag_name") if stale else "-"))
        return 0
    ok = 0
    for rel in stale:
        st, _ = api("DELETE", "/releases/%s" % rel["id"], tok)
        if st in (200, 204):
            ok += 1
        elif st != 404:
            log("WARN delete %s id=%s HTTP=%s" % (rel.get("tag_name"), rel["id"], st))
    log("已删除 %d/%d 个旧 release，保留最近 %d 个" % (ok, len(stale), min(a.keep, len(rels))))
    return 0 if ok + min(1, len(stale)) >= len(stale) else 1


if __name__ == "__main__":
    sys.exit(main())
