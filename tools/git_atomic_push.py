#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码推送专用：一次 commit 推完所有文件，杜绝逐文件 PUT 触发 CI 失败邮件风暴。

背景（2026-11-27 17:17 六封失败邮件）：
  代码走 REST Contents API 逐文件 PUT 时，每 PUT 一个文件就触发一次 CI，
  中间态必然缺文件 → Regression Tests 连发 6 封 Run failed。
  数据发布（publish_app.py）已有 [skip ci] 保护，代码推送没有，故补此工具。

用法：
  python tools/git_atomic_push.py --message "fix: xxx" --skip-ci \
      path/to/a.py path/to/b.py
  python tools/git_atomic_push.py --message "..." --dry-run <files>

实现：Git Data API 一次 blob → tree → commit → ref 更新，
      全程只有一次 ref 变更，CI 只跑一次完整代码快照。
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

PROJECT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
DEFAULT_REPO = 'IUA970710/my-butler'
API_BASE = 'https://api.github.com'


def log(msg):
    print('[atomic_push]', msg, flush=True)


def token():
    r = subprocess.run(['git', 'credential', 'fill'], cwd=PROJECT,
                       input='protocol=https\nhost=github.com\n\n',
                       capture_output=True, text=True)
    for line in (r.stdout or '').splitlines():
        if line.startswith('password='):
            return line.split('=', 1)[1].strip()
    return ''


def api(method, path, body, tok):
    payload = json.dumps(body).encode('utf-8') if body is not None else None
    req = urllib.request.Request(
        API_BASE + path, data=payload, method=method,
        headers={'Authorization': 'Bearer ' + tok,
                 'Accept': 'application/vnd.github+json',
                 'Content-Type': 'application/json',
                 'User-Agent': 'haodong-atomic-push'})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8', 'replace')[:400]
        raise RuntimeError('GitHub API %s %s -> HTTP %d: %s'
                           % (method, path, e.code, detail)) from e


def safe_rel(path):
    abs_path = os.path.abspath(path if os.path.isabs(path) else os.path.join(PROJECT, path))
    rel = os.path.relpath(abs_path, PROJECT).replace('\\', '/')
    if rel.startswith('..') or not os.path.isfile(abs_path):
        raise RuntimeError('文件必须在仓库内且真实存在：%s' % path)
    return rel, abs_path


def push(repo, branch, message, files, tok, skip_ci=False, dry_run=False):
    rels = [safe_rel(p) for p in files]
    rel_names = [r[0] for r in rels]
    full_msg = ('[skip ci] ' if skip_ci else '') + message
    log('files=%d branch=%s message=%s' % (len(rels), branch, full_msg))
    for rel in rel_names:
        log('  ' + rel)
    if dry_run:
        log('dry-run：未发起网络请求')
        return
    if not tok:
        raise RuntimeError('未取到 GitHub 凭据（git credential fill 为空）')
    base = '/repos/%s' % repo

    # 1) 一次拿当前分支 HEAD
    ref = api('GET', base + '/git/ref/heads/' + branch, None, tok)
    head_sha = ref['object']['sha']

    # 2) 所有文件内容做成 blob（不提交，不触发 CI）
    tree_items = []
    for rel, abs_path in rels:
        content = base64.b64encode(open(abs_path, 'rb').read()).decode('ascii')
        blob = api('POST', base + '/git/blobs',
                   {'content': content, 'encoding': 'base64'}, tok)
        tree_items.append({'path': rel, 'mode': '100644',
                           'type': 'blob', 'sha': blob['sha']})

    # 3) 基于 HEAD 生成一棵新树，未列出的文件不变
    tree = api('POST', base + '/git/trees',
               {'base_tree': head_sha, 'tree': tree_items}, tok)

    # 4) 生成一个 commit；此时还没有任何 ref 指向它，CI 不会跑中间态
    commit = api('POST', base + '/git/commits',
                 {'message': full_msg, 'tree': tree['sha'],
                  'parents': [head_sha]}, tok)

    # 5) 唯一一次 ref 更新 → CI 只触发一次，看到的是完整快照
    api('PATCH', base + '/git/refs/heads/' + branch,
        {'sha': commit['sha'], 'force': False}, tok)
    log('已原子提交 %s → %s' % (commit['sha'][:8], branch))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--message', required=True)
    ap.add_argument('--repo', default=DEFAULT_REPO)
    ap.add_argument('--branch', default='master')
    ap.add_argument('--skip-ci', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('files', nargs='+')
    a = ap.parse_args(argv)
    push(a.repo, a.branch, a.message, a.files, token(),
         skip_ci=a.skip_ci, dry_run=a.dry_run)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Exception as e:
        log('FAIL: %s' % e)
        sys.exit(1)
