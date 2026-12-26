#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""衡序项目工具脚本公共层：token / 日志 / HTTP 样板 / 常量。

复用背景（2026-11-28）：
  git_atomic_push / fetch_apk / verify_gitee / push_gitee 四个脚本重复实现
  git credential 取 token、print 前缀包装、GitHub 请求头、禁止重定向 opener。
  抽到这里统一，新增脚本直接 import，改一处全局生效。

边界（A343/A348）：环境变量优先，其次本机 git credential（Windows 凭据管理器）；
token 不进仓库/APK/日志。命令行不携带明文，只经 stdin 交给 credential helper。
纯标准库，无第三方依赖。
"""
import os
import subprocess
import urllib.request

GITHUB_API = "https://api.github.com"
GITEE_API = "https://gitee.com/api/v5/repos"
DEFAULT_REPO = "IUA970710/my-butler"
APK_ASSET_NAME = "haodong.apk"
USER_AGENT = "haodong-tool"


def project_root():
    """仓库根目录（tools/ 的上一级）。"""
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def make_logger(prefix):
    """生成带固定前缀的 flush 日志函数，替代各脚本重复的 print 包装。"""
    def log(msg):
        print("[%s]" % prefix, msg, flush=True)
    return log


def github_token(root=None):
    """多源取 GitHub token（A53/A348）：环境变量 → git credential → gh CLI。
    任一来源缺失或抛异常只降级到下一来源，绝不让 WinError 2 打断发布链。"""
    for key in ("GH_TOKEN", "GITHUB_TOKEN"):
        value = os.environ.get(key, "").strip()
        if value:
            return value
    value = _git_credential_password("github.com", root)
    if value:
        return value
    gh = os.environ.get("GH_CLI_PATH", r"C:/Program Files/GitHub CLI/gh.exe")
    if os.path.exists(gh):
        try:
            r = subprocess.run([gh, "auth", "token"], capture_output=True,
                               text=True, timeout=15)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip().splitlines()[0].strip()
        except Exception:
            pass
    return ""


def gitee_token():
    """取 Gitee 令牌（A348）：环境变量优先，其次本机 Windows 凭据库的 gitee.com。
    仅发布工具进程内使用，不写仓库/APK/日志；无凭据返回空串由调用方硬失败。"""
    value = os.environ.get("GITEE_TOKEN", "").strip()
    if value:
        return value
    return _git_credential_password("gitee.com")


def _git_credential_password(host, root=None):
    """A348：经 git credential fill 从本机凭据库读指定主机密码，失败静默降级。
    禁交互、限时 15s；仅解析 stdout 的 password=，不打印/不记录 stderr。"""
    try:
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GCM_INTERACTIVE"] = "never"
        r = subprocess.run(
            ["git", "credential", "fill"], cwd=root or project_root(),
            input="protocol=https\nhost=%s\n\n" % host,
            capture_output=True, text=True, timeout=15, env=env,
        )
        if r.returncode != 0:
            return ""
        for line in (r.stdout or "").splitlines():
            if line.startswith("password="):
                return line.split("=", 1)[1].strip()
    except Exception:
        pass
    return ""


def gh_headers(tok, user_agent=USER_AGENT, accept="application/vnd.github+json"):
    """GitHub API 统一请求头。"""
    return {
        "Authorization": "Bearer " + tok,
        "Accept": accept,
        "User-Agent": user_agent,
    }


def no_redirect_opener(disable_proxy=False):
    """拿 302/303 Location 用；disable_proxy=True 时绕开本地 502 代理。

    fetch_apk / verify_gitee 语义一致（都要拦截跳转拿 Location），
    差异只在是否显式禁用系统代理。
    """
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    handlers = [NoRedirect]
    if disable_proxy:
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)
