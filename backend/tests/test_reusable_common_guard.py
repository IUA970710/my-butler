# -*- coding: utf-8 -*-
"""守卫：公共复用基建必须存在且被工具脚本引用（2026-11-28 封装固化）。

防止后续改动把 _common / _paths 抽掉或改回重复实现，
导致「token 读取 / HTTP 头 / 无跳转 opener / 守卫路径」再次散落。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_tool_common_has_shared_helpers():
    src = _read(os.path.join(ROOT, "tools", "_common.py"))
    for name in ("github_token", "gitee_token", "gh_headers", "no_redirect_opener",
                 "make_logger", "project_root"):
        assert "def %s(" % name in src, "公共层缺少 %s" % name
    assert "GITHUB_API" in src and "APK_ASSET_NAME" in src, "公共常量缺失"
    # token 只走环境变量 / git credential，不硬编码
    assert "GITEE_TOKEN" in src and "credential" in src, "token 来源必须走凭证助手/环境变量"


def test_tool_scripts_reuse_common():
    for script, tokens in {
        "git_atomic_push.py": ("from _common import", "make_logger", "github_token"),
        "fetch_apk.py": ("from _common import", "gh_headers", "make_logger"),
        "verify_gitee.py": ("from _common import", "no_redirect_opener"),
    }.items():
        src = _read(os.path.join(ROOT, "tools", script))
        for token in tokens:
            assert token in src, "%s 未复用公共层 %s" % (script, token)


def test_test_paths_has_shared_helpers():
    src = _read(os.path.join(HERE, "_paths.py"))
    for name in ("read_src", "assert_tokens", "enable_module"):
        assert "def %s(" % name in src, "守卫公共基建缺少 %s" % name
    for const in ("ROOT", "APP", "TOOLS", "WORKFLOWS"):
        assert "%s =" % const in src, "守卫公共路径缺少 %s" % const


def test_fetch_apk_guard_redlines_preserved():
    """封装不得破坏既有守卫锁死的字面量。"""
    src = _read(os.path.join(ROOT, "tools", "fetch_apk.py"))
    for token in ("IUA970710/my-butler", "ProxyHandler({})", "bytes={start}-{end}",
                  "b\"\".join(parts)", "resolve_blob_url", "shutil.copy2"):
        assert token in src, "fetch_apk 守卫红线被破坏: %s" % token
    # fetch_range 段请求仍禁止带 Authorization
    start = src.find("def fetch_range(")
    end = src.find("\n\ndef ", start + 1)
    body = src[start:end if end != -1 else len(src)]
    hdr = body[body.find("headers={"):body.find("})")]
    assert "Authorization" not in hdr, "blob 段请求禁止带 Authorization"
