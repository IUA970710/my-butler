#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""出包前自动读回云端 app_update.json 作为本地基线，根治陈旧副本坑。

背景：v61/v63 两次踩坑——本地清单停在旧版本，CI 只回填云端，
我手改 notes 时用了陈旧本地副本，导致版本守卫误红。
根因是"本地清单"与"云端真实已发布版本"没有单一权威源。

机制：云端 app_update.json 是"已发布版本"的唯一权威。本脚本在
出包前把它拉回本地（覆盖本地陈旧副本），notes 单独用 --notes 覆盖
（下一版的更新说明），不手改版本/sha/size 字段。

用法：
  python tools/sync_manifest.py                       # 拉云端清单回本地
  python tools/sync_manifest.py --notes "新版说明"     # 拉取并覆盖 notes
  python tools/sync_manifest.py --check               # 只核对本地==云端，不写
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL = "backend/data/app_update.json"
LOCAL = ROOT / REL
sys.path.insert(0, str(ROOT / "tools"))
import cloud_read


def main(argv=None):
    ap = argparse.ArgumentParser(description="出包前从云端读回清单基线")
    ap.add_argument("--notes", default=None, help="覆盖 notes 为下一版更新说明")
    ap.add_argument("--check", action="store_true", help="只核对本地==云端，不写文件")
    a = ap.parse_args(argv)

    cloud = cloud_read.read_json(REL)  # 失败直接抛，绝不吞成空
    local = json.loads(LOCAL.read_text(encoding="utf-8")) if LOCAL.exists() else None

    if a.check:
        same = local == cloud
        print("[MANIFEST] 本地%s云端（cloud v%s/%s）" %
              ("==" if same else "!=", cloud.get("versionCode"), cloud.get("versionName")))
        return 0 if same else 1

    # 以云端为基线；notes 单独覆盖，不动版本/sha/size（CI 构建后回填）
    target = dict(cloud)
    if a.notes:
        target["notes"] = a.notes
    if target != local:
        tmp = LOCAL.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(target, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(LOCAL)
        print("[MANIFEST] 已从云端读回基线 v%s/%s%s" %
              (cloud.get("versionCode"), cloud.get("versionName"),
               "，notes 已更新" if a.notes else ""))
    else:
        print("[MANIFEST] 本地已与云端基线一致 v%s/%s" %
              (cloud.get("versionCode"), cloud.get("versionName")))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[MANIFEST] FAIL: %s" % e)
        sys.exit(1)

# preflight fault injection
