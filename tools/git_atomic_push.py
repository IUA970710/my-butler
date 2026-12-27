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
import hashlib
import json
import os
import sys
import datetime
import urllib.error
import urllib.request

from _common import GITHUB_API as API_BASE, DEFAULT_REPO, github_token, make_logger
# A263：PII 强制门禁——Git Data API 绕过 git push，pre-push 钩子不触发，
# 必须在 blob 上传前逐文件内容拦截，真实个人信息不得进公开仓库。
from pii_enforce import enforce_bytes, PIIBlocked
from commitment_gate import enforce_push, record_push, CommitmentBlocked

PROJECT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
# 本地同步台账（A方案·2026-11-28）：记录每个已推送文件的本地 sha256 与云端 blob sha。
# 作用：下次核对「本地是否=云端」只做本地 hash 比对，不再逐文件走 API。
# 放在 .workbuddy/ 下（项目数据目录，不推送、不污染仓库）。
SYNC_LEDGER = os.path.join(PROJECT, '.workbuddy', 'sync_ledger.json')

log = make_logger('atomic_push')
token = github_token

# A259（2026-12-17）：APP 也会写这些文件（走 Contents API，不经本工具、不更新台账）。
# 若我拿着陈旧本地副本推送，就会把 APP 的删除/新增静默覆盖回去——当天 11:09 的推送
# 用本地 11 项 tasks.json 覆盖了 APP 10:55 已删成 5 项的云端版本，制造了「删除没同步」
# 的假象。推送前用台账里的云端基线 blob 做漂移检测，防止同类覆盖复发。
APP_WRITABLE = {'backend/config/tasks.json'}


def _local_sha256(path):
    # 规范化 CRLF→LF（与 artifact_manifest 一贯口径）：Windows 检出会把 LF 转 CRLF，
    # 若按原始字节比对会产生「内容相同却报 MODIFIED」的假阳性。
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        data = f.read().replace(b'\r\n', b'\n')
    h.update(data)
    return h.hexdigest()


def record_sync(rels, abs_paths, blob_shas, commit_sha, branch, deleted=None):
    """原子推送成功后记录本地→云端的同步指纹（只写本地，绝不推送）。"""
    ledger = {'branch': branch, 'commit': commit_sha,
              'synced_at': datetime.datetime.now().isoformat(timespec='seconds'),
              'files': {}}
    if os.path.isfile(SYNC_LEDGER):
        try:
            with open(SYNC_LEDGER, encoding='utf-8') as f:
                old = json.load(f)
            ledger['files'] = old.get('files', {})   # 保留历史指纹，累积全量
        except Exception:
            pass
    for rel, path, bsha in zip(rels, abs_paths, blob_shas):
        ledger['files'][rel] = {
            'local_sha256': _local_sha256(path),
            'cloud_blob_sha': bsha,
        }
    # 云端 --delete 成功后同步摘除台账条目，否则 handoff.cloud_report 把本地已删文件判为 missing 阻塞发版
    for rel in (deleted or []):
        ledger['files'].pop(rel, None)
    ledger['commit'] = commit_sha
    ledger['synced_at'] = datetime.datetime.now().isoformat(timespec='seconds')
    os.makedirs(os.path.dirname(SYNC_LEDGER), exist_ok=True)
    tmp = SYNC_LEDGER + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(ledger, f, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, SYNC_LEDGER)
    log('同步台账已更新：%d 文件（本地 hash 可离线核对，无需 API）' % len(ledger['files']))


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


def _cloud_blobs(tree_sha, base, repo, tok):
    """取云端当前 HEAD tree 的 path→blob sha 映射（Git Data API，只读、不触发 CI）。"""
    # 漂移保护必须 fail-closed：读取失败/截断树时不能假装“云端没有文件”而放行覆盖。
    tree = api('GET', base + '/git/trees/' + tree_sha + '?recursive=1', None, tok)
    if tree.get('truncated'):
        raise RuntimeError('云端 tree 被截断，无法确认 tasks.json 漂移，拒绝推送')
    return {it.get('path'): it.get('sha') for it in tree.get('tree', []) if it.get('path')}


def check_cloud_drift(rel_names, base, repo, tok, tree_sha=None):
    """A259：推送 APP 可写文件前，核对云端现值是否等于台账记录的基线 blob。

    相等（或无基线）→ 放行；不等 → 云端已被 APP/他人改过，本地副本陈旧，
    必须拒绝，否则会用旧内容静默覆盖 APP 的最新写入。返回漂移文件列表。
    """
    targets = [r for r in rel_names if r in APP_WRITABLE]
    if not targets:
        return []
    ledger = {}
    if os.path.isfile(SYNC_LEDGER):
        try:
            with open(SYNC_LEDGER, encoding='utf-8') as f:
                ledger = json.load(f).get('files', {})
        except Exception:
            ledger = {}
    cloud = _cloud_blobs(tree_sha, base, repo, tok) if tree_sha else {}
    drifted = []
    for rel in targets:
        baseline = (ledger.get(rel) or {}).get('cloud_blob_sha')
        if not baseline:
            continue  # 首次推送、无基线可比：放行（record_sync 会建立基线）
        current = cloud.get(rel)
        if not current:
            drifted.append((rel, baseline[:8], 'missing'))
        elif current != baseline:
            drifted.append((rel, baseline[:8], current[:8]))
    return drifted


def safe_rel(path, allow_missing=False):
    abs_path = os.path.abspath(path if os.path.isabs(path) else os.path.join(PROJECT, path))
    rel = os.path.relpath(abs_path, PROJECT).replace('\\', '/')
    if rel.startswith('..') or (not allow_missing and not os.path.isfile(abs_path)):
        raise RuntimeError('文件必须在仓库内且真实存在：%s' % path)
    return rel, abs_path


def push(repo, branch, message, files, tok, skip_ci=False, dry_run=False, delete=None,
         allow_cloud_drift=False):
    rels = [safe_rel(p) for p in files]
    rel_names = [r[0] for r in rels]
    # 删除的文件本地已不存在，allow_missing=True 只校验路径在仓库内
    dels = [safe_rel(p, allow_missing=True)[0] for p in (delete or [])]
    full_msg = ('[skip ci] ' if skip_ci else '') + message
    log('files=%d delete=%d branch=%s message=%s' % (len(rels), len(dels), branch, full_msg))
    for rel in rel_names:
        log('  + ' + rel)
    for rel in dels:
        log('  - ' + rel)
    # 常设承诺硬门禁：在任何 dry-run 返回、凭据读取、blob 上传之前执行。
    # 命中 OPEN 强制条款必须实际运行验收；通过后仅在真正提交成功才记证据。
    passed_commitments = enforce_push(rel_names + dels, message)
    if dry_run:
        log('dry-run：未发起网络请求；承诺门禁已演练，不改变条款状态')
        return
    if not tok:
        raise RuntimeError('未取到 GitHub 凭据（git credential fill 为空）')
    base = '/repos/%s' % repo

    # 1) 一次拿当前分支 HEAD，并取其 tree sha（Git Trees API 的 base_tree 要 tree sha）
    ref = api('GET', base + '/git/ref/heads/' + branch, None, tok)
    head_sha = ref['object']['sha']
    head_commit = api('GET', base + '/git/commits/' + head_sha, None, tok)
    base_tree_sha = head_commit['tree']['sha']

    # A259：APP 可写文件（tasks.json）若已被 APP 改过，本地陈旧副本会静默覆盖
    # APP 的删除/新增。推送前核对台账基线 ↔ 云端现值，漂移则拒绝（可显式放行）。
    drifted = check_cloud_drift(rel_names, base, repo, tok, base_tree_sha)
    if drifted:
        detail = '; '.join('%s 基线=%s 云端=%s' % d for d in drifted)
        if not allow_cloud_drift:
            raise RuntimeError(
                '云端任务文件已被 APP 改写，本地副本陈旧，拒绝覆盖：%s。'
                'A315：正确处置=把云端最新版 tasks.json 同步到本地（以云端为准），'
                '禁止用本地覆盖删除用户 APP 新增的任务。'
                '确需覆盖必须人工确认差异内容后再加 --allow-cloud-drift。' % detail)
        log('WARN: 显式放行云端漂移（A315 高风险，须人工确认差异非用户任务）：%s' % detail)

    # 1.5) A263 PII 门禁：blob 上传前逐文件扫描，命中即拒绝（非 warn）。
    #      仅扫本次要推的文件，不去全树，避免历史豁免文件的旧值误伤。
    if rels:
        from pii_enforce import enforce_files
        scanned = enforce_files(rel_names)
        log('PII 门禁通过：%d 文件零命中' % scanned)

    # 2) 所有文件内容做成 blob（不提交，不触发 CI）
    tree_items = []
    blob_shas = []
    abs_paths = []
    for rel, abs_path in rels:
        content = base64.b64encode(open(abs_path, 'rb').read()).decode('ascii')
        blob = api('POST', base + '/git/blobs',
                   {'content': content, 'encoding': 'base64'}, tok)
        tree_items.append({'path': rel, 'mode': '100644',
                           'type': 'blob', 'sha': blob['sha']})
        blob_shas.append(blob['sha'])
        abs_paths.append(abs_path)

    # 3) 基于 HEAD 生成一棵新树，未列出的文件不变。
    #    A110：删除文件用 {'sha': null}，Git Trees API 据此从新树移除该路径。
    for rel in dels:
        tree_items.append({'path': rel, 'mode': '100644',
                           'type': 'blob', 'sha': None})
    tree = api('POST', base + '/git/trees',
               {'base_tree': base_tree_sha, 'tree': tree_items}, tok)

    # 4) 生成一个 commit；此时还没有任何 ref 指向它，CI 不会跑中间态
    commit = api('POST', base + '/git/commits',
                 {'message': full_msg, 'tree': tree['sha'],
                  'parents': [head_sha]}, tok)

    # 5) 唯一一次 ref 更新 → CI 只触发一次，看到的是完整快照
    api('PATCH', base + '/git/refs/heads/' + branch,
        {'sha': commit['sha'], 'force': False}, tok)
    log('已原子提交 %s → %s' % (commit['sha'][:8], branch))
    if passed_commitments:
        record_push(passed_commitments, commit['sha'], rel_names + dels, full_msg)
        log('承诺门禁：已记录同次实现证据 %s → IMPLEMENTED_UNRELEASED' % ','.join(passed_commitments))

    # 6) A方案：成功后记录本地同步指纹（失败不影响推送结果）
    try:
        record_sync(rel_names, abs_paths, blob_shas, commit['sha'], branch, deleted=dels)
    except Exception as e:
        log('同步台账写入失败（不影响推送）：%s' % str(e)[-100:])


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--message', required=True)
    ap.add_argument('--repo', default=DEFAULT_REPO)
    ap.add_argument('--branch', default='master')
    ap.add_argument('--skip-ci', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--allow-cloud-drift', action='store_true',
                    help='放行 APP 可写文件(tasks.json)的云端漂移，确认要用本地覆盖时用')
    # 注意：不能用 nargs='*'，否则会贪婪吃掉后面的位置参数 files（全部文件被误当删除）。
    # 用 append 让每个 --delete 只接一个路径，可重复多次。
    ap.add_argument('--delete', action='append', default=[],
                    help='要从云端删除的文件路径（sha=null 从树移除，可重复）')
    ap.add_argument('files', nargs='*', default=[])
    a = ap.parse_args(argv)
    if not a.files and not a.delete:
        ap.error('至少提供一个 files 或 --delete 路径')
    push(a.repo, a.branch, a.message, a.files, token(),
         skip_ci=a.skip_ci, dry_run=a.dry_run, delete=a.delete,
         allow_cloud_drift=a.allow_cloud_drift)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except PIIBlocked as e:
        log('PII-BLOCKED: %s' % e)
        sys.exit(2)   # 门禁命中必须非零退出，让 CI/调用方感知拒绝
    except CommitmentBlocked as e:
        log('COMMITMENT-BLOCKED: %s' % e)
        sys.exit(3)
    except Exception as e:
        log('FAIL: %s' % e)
        sys.exit(1)
