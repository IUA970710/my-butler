#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CI：构建成功后把 APK 同步到 Gitee 私有仓库 Release（A19/B10 国内加速源）。

用法（CI 内）：
    GITEE_TOKEN=xxx python tools/push_gitee.py \
        --apk app/app/build/outputs/apk/debug/app-debug.apk \
        --version-code 7 --version-name 0.1.6 --sha256 <sha>

设计：
  - 私有仓库仅存 APK，不碰任何用户数据（A6 数据边界不变）。
  - 以 tag = v{versionCode} 建 release；同版本重复构建先删旧 release 再重建，
    保证 releases/latest 永远指向最新包（Gitee latest 按创建时间取）。
  - token 由公共层 env 优先 / 本机凭据库回退读取（A348），不进仓库/APK/日志。
  - 纯标准库，urllib 上传 multipart/form-data。
"""
import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

from _common import gitee_token

BASE = "https://gitee.com/api/v5/repos/iua970710/haodong-apk"


def api(method, path, token, payload=None, timeout=60):
    url = f"{BASE}{path}"
    # A343：公开仓库只读可匿名；只有写入/带凭据调用才附加 access_token，绝不拼空 token。
    if token:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}access_token={token}"
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            return resp.status, (json.loads(body) if body.strip().startswith(("{", "[")) else body)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        return e.code, body


def list_releases(token, per_page=100):
    """分页拉全量 releases（Gitee 按创建时间升序，最新 tag 在末页）。"""
    out = []
    for page in range(1, 10):
        code, part = api("GET", "/releases?page=%d&per_page=%d" % (page, per_page), token)
        if code not in (200, 201) or not isinstance(part, list) or not part:
            break
        out.extend(part)
        if len(part) < per_page:
            break
    return out


def upload_asset(release_id, apk_path, token, timeout=180):
    """Gitee attach_files 上传：multipart/form-data，字段名 file。"""
    boundary = "----haodongBoundary7MA4YWxk"
    # 附件名必须恒为 haodong.apk（与 app_update.json 的 asset 字段一致）。
    # 2026-11-28 事故：手动补推传 /tmp/v6.apk，Gitee 存成 v6.apk → APP 精确匹配 MISS →
    # 静默回退 GitHub 慢源 43 秒。无论传入文件名是什么，上传都强制规范化。
    name = "haodong.apk"
    with open(apk_path, "rb") as f:
        file_bytes = f.read()
    parts = []
    parts.append(f"--{boundary}\r\n".encode())
    parts.append(f'Content-Disposition: form-data; name="file"; filename="{name}"\r\n'.encode())
    parts.append(b"Content-Type: application/vnd.android.package-archive\r\n\r\n")
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    body = b"".join(parts)
    url = f"{BASE}/releases/{release_id}/attach_files?access_token={token}"
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")
        return resp.status, (json.loads(raw) if raw.strip().startswith("{") else raw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apk", required=True)
    ap.add_argument("--version-code", type=int, required=True)
    ap.add_argument("--version-name", required=True)
    ap.add_argument("--sha256", default="")
    args = ap.parse_args()
    token = gitee_token()
    if not token:
        print("ERROR: GITEE_TOKEN 为空，且本机凭据库无 gitee.com 令牌", file=sys.stderr)
        return 2
    if not os.path.isfile(args.apk):
        print(f"ERROR: APK 不存在 {args.apk}", file=sys.stderr)
        return 2

    actual_sha = hashlib.sha256(open(args.apk, "rb").read()).hexdigest()
    if args.sha256 and actual_sha.lower() != args.sha256.lower():
        print(f"ERROR: SHA256 不符 expected={args.sha256} actual={actual_sha}", file=sys.stderr)
        return 2
    print(f"[gitee] APK sha256={actual_sha} size={os.path.getsize(args.apk)}", flush=True)

    tag = f"v{args.version_code}"

    # 1. 列出 releases，删掉同 tag 的旧 release（同版本重复构建可覆盖）
    rels = list_releases(token)
    for rel in rels:
        if rel.get("tag_name") == tag:
            dc, _ = api("DELETE", f"/releases/{rel['id']}", token)
            print(f"[gitee] 删除旧 release {tag} id={rel['id']} HTTP={dc}", flush=True)

    # 2. 建新 release
    code, rel = api("POST", "/releases", token, {
        "tag_name": tag,
        "name": f"衡序 APK {args.version_name}",
        "body": f"国内加速源，sha256={actual_sha}",
        "target_commitish": "master",
    })
    if code not in (200, 201) or not isinstance(rel, dict) or not rel.get("id"):
        print(f"ERROR: 建 release 失败 HTTP={code} {rel}", file=sys.stderr)
        return 1
    rid = rel["id"]
    print(f"[gitee] release 建好 id={rid} tag={tag}", flush=True)

    # 3. 上传 APK
    code, att = upload_asset(rid, args.apk, token)
    if code not in (200, 201):
        print(f"ERROR: 上传附件失败 HTTP={code} {att}", file=sys.stderr)
        return 1
    print(f"[gitee] APK 上传完成 asset_id={att.get('id') if isinstance(att, dict) else att}", flush=True)
    print("[gitee] DONE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
