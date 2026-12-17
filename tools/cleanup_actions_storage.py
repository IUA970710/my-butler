#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GitHub Actions 存储清理器（A249）。

背景：2026-12-15 收到 GitHub 告警「Actions storage 已用 90%/0.5GB」。
实测本仓库 artifacts 239 个/1354MB（其中 haodong-apk 127 个/1323MB，
retention-days=30），caches 141 个/9901MB（gradle-transforms-v1 22 份
×382MB=8.4GB——每次 build.gradle 变更生成新 key，旧 key 不自动清）。
artifacts 配额（0.5GB）与 caches 配额（10GB）是两份独立额度，均已近满。

策略（只删可再生 CI 产物，绝不碰仓库内容/发布资产）：
- 缓存：按 key 归组，每组保留最新 1 份；6 小时内新建的一律保留（避免
  与正在运行的构建竞态）；其余删除，下次构建自动重建。
- 产物：按名称归组，每组保留最新 N 份（默认 3，供 fetch_apk.py 取最近
  成功构建）；超过 M 天（默认 3）的旧产物删除。APK 权威副本在
  GitHub Release / Gitee asset，删 artifact 不影响 APP 更新下载。

默认 dry-run；只有显式 --apply 才执行 DELETE。
用法：
  python tools/cleanup_actions_storage.py                 # 看计划
  python tools/cleanup_actions_storage.py --apply         # 执行清理
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from cloud_read import API, REPO, opener, token  # noqa: E402

HASH_RE = re.compile(r'[0-9a-f]{32,64}')
RESULT_SUFFIX_RE = re.compile(r'-\d+$')


def _dt(value):
    """GitHub ISO 时间 -> aware datetime。"""
    if isinstance(value, dt.datetime):
        return value
    return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))


def cache_group(key: str) -> str:
    """把带随机 hash 的 cache key 归到同一族，例如 22 份 transforms 合成 1 组。"""
    k = str(key).split('|', 1)[0]
    k = re.sub(r'-v\d+$', '', k)  # playwright-...-v1
    return HASH_RE.sub('HASH', k)


def artifact_group(name: str) -> str:
    """butler-results-236 -> butler-results；haodong-apk 原样。"""
    return RESULT_SUFFIX_RE.sub('', str(name))


def plan_cleanup(caches, artifacts, now, cache_keep=1, cache_min_age_hours=6,
                 artifact_keep=3, artifact_max_age_days=3):
    """纯函数：返回 (待删 cache id 列表, 待删 artifact id 列表)。供守卫直接喂假数据。"""
    now = _dt(now)
    groups = collections.defaultdict(list)
    for c in caches:
        groups[cache_group(c['key'])].append(c)
    del_caches = []
    for items in groups.values():
        items.sort(key=lambda x: _dt(x['created_at']), reverse=True)
        for c in items[cache_keep:]:
            age_h = (now - _dt(c['created_at'])).total_seconds() / 3600
            if age_h >= cache_min_age_hours:
                del_caches.append(c['id'])

    groups = collections.defaultdict(list)
    for a in artifacts:
        groups[artifact_group(a['name'])].append(a)
    del_artifacts = []
    for items in groups.values():
        items.sort(key=lambda x: _dt(x['created_at']), reverse=True)
        for a in items[artifact_keep:]:
            age_days = (now - _dt(a['created_at'])).total_seconds() / 86400
            if age_days >= artifact_max_age_days:
                del_artifacts.append(a['id'])
    return sorted(del_caches), sorted(del_artifacts)


def _api(path, tok, op, method='GET'):
    req = urllib.request.Request(
        API + path,
        headers={'User-Agent': 'haodong-actions-cleanup',
                 'Accept': 'application/vnd.github+json',
                 'Authorization': 'Bearer ' + tok},
        method=method)
    with op.open(req, timeout=40) as resp:
        raw = resp.read()
        return json.loads(raw) if raw else {}


def _paginate(path, tok, op, field):
    rows, page = [], 1
    while True:
        sep = '&' if '?' in path else '?'
        data = _api(f'{path}{sep}per_page=100&page={page}', tok, op)
        batch = data.get(field, [])
        rows += batch
        if len(rows) >= data.get('total_count', 0) or not batch:
            break
        page += 1
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo', default=REPO)
    ap.add_argument('--apply', action='store_true', help='真正执行 DELETE；默认只打印计划')
    ap.add_argument('--cache-keep', type=int, default=1)
    ap.add_argument('--cache-min-age-hours', type=int, default=6)
    ap.add_argument('--artifact-keep', type=int, default=3)
    ap.add_argument('--artifact-max-age-days', type=int, default=3)
    args = ap.parse_args(argv)

    tok, op = token(), opener()
    if not tok:
        print('ERROR: 未找到 GitHub token', file=sys.stderr)
        return 2
    caches = _paginate(f'/repos/{args.repo}/actions/caches', tok, op, 'actions_caches')
    artifacts = _paginate(f'/repos/{args.repo}/actions/artifacts', tok, op, 'artifacts')
    cids, aids = plan_cleanup(
        caches, artifacts, dt.datetime.now(dt.timezone.utc),
        cache_keep=args.cache_keep, cache_min_age_hours=args.cache_min_age_hours,
        artifact_keep=args.artifact_keep, artifact_max_age_days=args.artifact_max_age_days)
    total_cache = sum(c.get('size_in_bytes', 0) for c in caches)
    total_art = sum(a.get('size_in_bytes', 0) for a in artifacts)
    freed_cache = sum(c.get('size_in_bytes', 0) for c in caches if c['id'] in set(cids))
    freed_art = sum(a.get('size_in_bytes', 0) for a in artifacts if a['id'] in set(aids))
    print(f'caches: {len(caches)} / {total_cache/1048576:.1f}MB -> 删 {len(cids)} / 释放 {freed_cache/1048576:.1f}MB')
    print(f'artifacts: {len(artifacts)} / {total_art/1048576:.1f}MB -> 删 {len(aids)} / 释放 {freed_art/1048576:.1f}MB')
    if not args.apply:
        print('DRY-RUN：加 --apply 才真正删除')
        return 0

    ok = fail = 0
    for kind, ids in (('caches', cids), ('artifacts', aids)):
        for rid in ids:
            try:
                _api(f'/repos/{args.repo}/actions/{kind}/{rid}', tok, op, method='DELETE')
                ok += 1
            except Exception as exc:  # 单个失败不阻断其余清理
                fail += 1
                print(f'WARN delete {kind}/{rid}: {type(exc).__name__} {str(exc)[:120]}')
    print(f'DONE deleted={ok} failed={fail}')
    return 0 if fail == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
