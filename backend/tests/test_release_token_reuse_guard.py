#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A343 去内嵌凭据守卫：APK 内零 token，出包/发布/验证绝不从 APK dex 提取或向构建注入凭据。

背景：v247 及更早公开 APK 的 dex 含有效 GitHub（repo/workflow）与 Gitee（写）token。
拍板方案 B：Gitee 公开只读镜像 + GitHub 公开只读；读全匿名，写操作仅用用户本机录入的 fine-grained PAT。
本守卫锁死：release_local/publish_gitee/verify_release/cleanup 不得再有 token_from_apk / tokens_from_last_apk；
Gradle 不得再声明 GITHUB_TOKEN/GITEE_TOKEN BuildConfig；发布写入 token 只来自本机进程环境或
Windows 凭据库（A348，经 git credential 读取），绝不来自 APK。
含故障注入证明非假绿。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REL = (ROOT / "tools" / "release_local.py").read_text(encoding="utf-8")
PUB = (ROOT / "tools" / "publish_gitee.py").read_text(encoding="utf-8")
VER = (ROOT / "tools" / "verify_release.py").read_text(encoding="utf-8")
CLEAN = (ROOT / "tools" / "cleanup_gitee_releases.py").read_text(encoding="utf-8")
COMMON = (ROOT / "tools" / "_common.py").read_text(encoding="utf-8")
GRADLE = (ROOT / "app" / "app" / "build.gradle.kts").read_text(encoding="utf-8")


def _violations(gradle, rel, pub, ver, clean):
    bad = []
    for name, src in (("release_local", rel), ("publish_gitee", pub), ("verify_release", ver), ("cleanup", clean)):
        for needle in ("token_from_apk", "tokens_from_last_apk", "dex 提取"):
            if needle in src:
                bad.append("%s still has %s" % (name, needle))
    for name, needle in (("GRADLE", 'buildConfigField("String", "GITHUB_TOKEN"'),
                         ("GRADLE", 'buildConfigField("String", "GITEE_TOKEN"'),
                         ("GRADLE", 'project.findProperty("githubToken")'),
                         ("GRADLE", 'project.findProperty("giteeToken")'),
                         ("release_local", "-PgithubToken="),
                         ("release_local", "-PgiteeToken="),
                         ("release_local", "props=tokens")):
        if needle in (gradle if name == "GRADLE" else rel):
            bad.append("%s has %s" % (name, needle))
    return bad


def test_no_apk_token_extraction_anywhere():
    assert _violations(GRADLE, REL, PUB, VER, CLEAN) == [], _violations(GRADLE, REL, PUB, VER, CLEAN)


def test_build_gradle_injects_zero_tokens():
    # 仓库名是公开常量可以保留；token 字段一律不得存在
    assert 'buildConfigField("String", "GITHUB_REPO"' in GRADLE
    assert 'buildConfigField("String", "GITEE_REPO"' in GRADLE
    assert 'buildConfigField("String", "GITEE_TOKEN"' not in GRADLE
    assert 'buildConfigField("String", "GITHUB_TOKEN"' not in GRADLE
    assert 'findProperty("giteeToken")' not in GRADLE and 'findProperty("githubToken")' not in GRADLE


def test_release_local_gradle_cmdline_has_no_token_props():
    assert "def gradlew(*targets: str) -> list[str]:" in REL
    assert "-PgithubRepo=IUA970710/my-butler" in REL and "-PgiteeRepo=iua970710/haodong-apk" in REL
    assert "github_tok =" not in REL and "gitee_tok =" not in REL
    assert "props=tokens" not in REL and 'props={}' not in REL


def test_publish_and_verify_use_local_credentials_only():
    """A348：env 优先，否则从本机 Windows 凭据库取；仍禁止 APK 提取与打印令牌。"""
    assert "def _gitee_env() -> dict | None:" in REL
    fn = REL[REL.index("def _gitee_env("):REL.index("def publish_and_deliver(")]
    assert "tok = gitee_token()" in fn and '"GITEE_TOKEN"' in fn
    assert "os.environ.get(" not in fn, "_gitee_env 不得绕过公共凭据层"
    assert "print" not in fn, "_gitee_env 内禁止 print token"
    assert 'if not gitee_token():' in REL, "发布前必须检查 Gitee 凭据"
    assert 'if not github_token():' in REL, "发布前必须检查 GitHub 凭据"
    assert "def _github_env() -> dict:" in REL and 'env["GH_TOKEN"] = tok' in REL
    assert "env=gh_env" in REL, "gh 子进程必须收到会话内凭据，不能依赖已撤销的 OAuth"
    assert "token_from_apk" not in PUB and "tok = gitee_token()" in PUB
    assert 'raise RuntimeError("GITEE_TOKEN 为空' in PUB
    assert "token_from_apk" not in VER and "gt = gitee_token()" in VER
    assert 'os.environ.get("GITEE_TOKEN"' in COMMON, "_common.gitee_token 必须环境变量优先"
    assert 'return _git_credential_password("gitee.com")' in COMMON, "Gitee 缺少本机凭据库回退"
    assert 'value = _git_credential_password("github.com", root)' in COMMON, "GitHub 缺少本机凭据库回退"


def test_app_runtime_never_reads_build_time_tokens():
    app = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
    hits = []
    for p in app.rglob("*.kt"):
        s = p.read_text(encoding="utf-8")
        for needle in ("BuildConfig.GITEE_TOKEN", "BuildConfig.GITHUB_TOKEN", "access_token=$token", "access_token="):
            if needle in s:
                hits.append("%s: %s" % (p.name, needle))
    assert hits == [], "App 仍在读取/拼接内嵌 token: %s" % hits


def test_fault_injection_reintroducing_token_turns_red():
    bad_g = GRADLE + '\n        buildConfigField("String", "GITEE_TOKEN", "\\"x\\"")\n'
    assert _violations(bad_g, REL, PUB, VER, CLEAN), "回灌 Gradle token 未被守卫抓到"
    bad_p = PUB + "\ndef token_from_apk(p): return 'x'\n"
    assert _violations(GRADLE, REL, bad_p, VER, CLEAN), "回灌 APK 提取未被守卫抓到"
    bad_r = REL.replace("def gradlew(*targets: str) -> list[str]:", "def gradlew(*targets: str) -> list[str]:\n    x = '-PgithubToken='", 1)
    assert _violations(GRADLE, bad_r, PUB, VER, CLEAN), "回灌命令行 token 属性未被守卫抓到"
