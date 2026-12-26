#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A348 本机持久发布凭据守卫：env 优先 → Windows 凭据库（git credential fill）回退。

边界：凭证只供本机发布工具进程读取；不进仓库/APK/日志，不恢复 OAuth，不交互提示。
故障注入：模拟 git 不存在、返回非零、输出无关字段时只能返回空串，由调用方硬失败。
"""
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import _common  # noqa: E402


def _fake_ok(password, host):
    stdout = "protocol=https\nhost=%s\nusername=test-user\npassword=%s\n\n" % (host, password)
    return SimpleNamespace(returncode=0, stdout=stdout, stderr="")


def test_gitee_env_explicit_wins_without_calling_credential_helper(monkeypatch):
    monkeypatch.setenv("GITEE_TOKEN", "fake-explicit-env-token")
    def boom(*args, **kwargs):
        raise AssertionError("env 显式提供时不应触碰凭据库")
    monkeypatch.setattr(_common.subprocess, "run", boom)
    assert _common.gitee_token() == "fake-explicit-env-token"


def test_gitee_falls_back_to_windows_credential_manager(monkeypatch):
    monkeypatch.delenv("GITEE_TOKEN", raising=False)
    seen = {}
    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        seen.update(kwargs)
        return _fake_ok("fake-gcm-gitee-password", "gitee.com")
    monkeypatch.setattr(_common.subprocess, "run", fake_run)
    assert _common.gitee_token() == "fake-gcm-gitee-password"
    assert seen["cmd"] == ["git", "credential", "fill"]
    assert seen["input"] == "protocol=https\nhost=gitee.com\n\n"
    assert "fake-gcm-gitee-password" not in str(seen["cmd"]) and "fake-gcm-gitee-password" not in str(seen["input"])
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0" and seen["env"]["GCM_INTERACTIVE"] == "never"
    assert seen["timeout"] == 15 and seen["capture_output"] is True


def test_github_falls_back_to_windows_credential_manager(monkeypatch):
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    seen = {}
    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        seen.update(kwargs)
        return _fake_ok("fake-gcm-github-password", "github.com")
    monkeypatch.setattr(_common.subprocess, "run", fake_run)
    assert _common.github_token() == "fake-gcm-github-password"
    assert seen["cmd"] == ["git", "credential", "fill"]
    assert seen["input"] == "protocol=https\nhost=github.com\n\n"
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0" and seen["env"]["GCM_INTERACTIVE"] == "never"


def test_missing_or_broken_credential_helper_returns_empty_never_raises(monkeypatch):
    monkeypatch.delenv("GITEE_TOKEN", raising=False)
    for result in (SimpleNamespace(returncode=1, stdout="", stderr="fatal: could not read"),
                   SimpleNamespace(returncode=0, stdout="protocol=https\nusername=test-user\n", stderr="")):
        monkeypatch.setattr(_common.subprocess, "run", lambda *a, _r=result, **k: _r)
        assert _common.gitee_token() == ""
    def missing(*args, **kwargs):
        raise FileNotFoundError("git")
    monkeypatch.setattr(_common.subprocess, "run", missing)
    assert _common.gitee_token() == ""


def test_release_local_reads_credentials_but_keeps_them_out_of_argv():
    rel = (ROOT / "tools" / "release_local.py").read_text(encoding="utf-8")
    fn = rel[rel.index("def _github_env("):rel.index("def upload_github_release(")]
    assert "tok = github_token()" in fn and 'env["GH_TOKEN"] = tok' in fn and "print" not in fn
    assert "os.environ[" not in fn and "os.putenv" not in fn, "只能改子进程环境副本，不能改当前进程全局环境"
    for name in ("gh_env = _github_env()", "env=gh_env"):
        assert name in rel
    assert "GH_TOKEN" not in rel[rel.index("cmd = [str(gh_cli)"):rel.index("t = time.time()")], "令牌不得进入 gh 命令行"
    for bad in ("token_from_apk", "props=tokens", "-PgithubToken=", "-PgiteeToken="):
        assert bad not in rel


def test_gitee_consumers_share_credential_reader():
    for tool in ("publish_gitee.py", "push_gitee.py", "verify_release.py", "cleanup_gitee_releases.py"):
        src = (ROOT / "tools" / tool).read_text(encoding="utf-8")
        assert "gitee_token()" in src or "from _common import" in src, tool
    push = (ROOT / "tools" / "push_gitee.py").read_text(encoding="utf-8")
    assert "from _common import gitee_token" in push and "token = gitee_token()" in push
    assert 'os.environ.get("GITEE_TOKEN"' not in push
