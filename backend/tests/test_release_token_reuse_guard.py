#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A244 出包提速守卫：构建期已探活 Gitee token 必须经 env 复用到 publish/verify 子进程，
禁止二者各自重复解包 dex+探活（v116 探活 3 次，Gitee 段 17.1s 为最大单项）。

安全边界：token 只在进程树内存、不落盘、不进命令行（F15/A197 防假 token 机制不削弱）。
本守卫含故障注入，证明非假绿。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REL = (ROOT / "tools" / "release_local.py").read_text(encoding="utf-8")
PUB = (ROOT / "tools" / "publish_gitee.py").read_text(encoding="utf-8")
VER = (ROOT / "tools" / "verify_release.py").read_text(encoding="utf-8")
COMMON = (ROOT / "tools" / "_common.py").read_text(encoding="utf-8")


def test_build_tokens_not_discarded():
    """main 必须把 build_apk 返回的 tokens 传入 publish_and_deliver，不能丢弃。"""
    m = re.search(r"apk,\s*(\w+)\s*=\s*build_apk\(timer\)", REL)
    assert m, "build_apk 返回的 tokens 未被接收（无法复用）"
    var = m.group(1)
    assert var != "_", "main 把 tokens 丢弃成 _——子进程只能重新解密 dex 探活（v116 根因）"
    call = re.search(r"publish_and_deliver\([^)]*\)", REL)
    assert call and var in call.group(0), \
        "tokens 未传入 publish_and_deliver——复用链断裂"


def test_helper_passes_token_via_env_not_cmdline():
    """_gitee_env 必须走环境变量键 GITEE_TOKEN，且不得把 token 拼进命令/日志。"""
    assert "def _gitee_env(" in REL, "缺 _gitee_env 辅助函数"
    fn = REL[REL.index("def _gitee_env("):REL.index("def publish_and_deliver(")]
    assert '"GITEE_TOKEN"' in fn, "_gitee_env 未用 GITEE_TOKEN 环境变量键"
    assert "giteeToken" in fn, "_gitee_env 未从已验证 tokens 取 giteeToken"
    # 安全：token 不在命令行打印（Timer.run 只打印 cmd，env 不打印）
    assert "print" not in fn, "_gitee_env 内禁止 print token（F15 不打印）"


def test_both_subprocesses_get_env():
    """补推 Gitee 与双源核验两个子进程都必须 env=_gitee_env(tokens)。"""
    body = REL[REL.index("def publish_and_deliver("):REL.index("def main(")]
    # 用固定锚点切出每个 timer.run 调用块（下一个 timer.run 或 report/return 为边界）
    i_pub = body.index('"补推 Gitee"')
    i_ver = body.index('"双源核验"')
    pub_block = body[i_pub:i_ver]
    ver_block = body[i_ver:body.index("APK 校验", i_ver)]
    assert "env=_gitee_env(tokens)" in pub_block, "补推 Gitee 子进程未复用 token"
    assert "env=_gitee_env(tokens)" in ver_block, "双源核验子进程未复用 token"


def test_children_prefer_env_over_dex_probe():
    """子进程必须 env 优先（gitee_token() 先读环境变量，为空才 token_from_apk）。"""
    for name, src in (("publish_gitee", PUB), ("verify_release", VER)):
        assert "gitee_token()" in src, "%s 未走 gitee_token()（无法复用 env token）" % name
        g = src.index("gitee_token()")
        assert "token_from_apk" in src[g:], \
            "%s gitee_token 后无 dex 兜底——GITEE_TOKEN 为空时会断链" % name
    assert 'os.environ.get("GITEE_TOKEN"' in COMMON, \
        "_common.gitee_token 必须只读环境变量（不落盘）"


def test_fault_injection_breaking_reuse_turns_red():
    """故障注入：把 tokens 丢弃回 _，守卫断言必须红——证明非假绿。"""
    bad = REL.replace("apk, tokens = build_apk(timer)", "apk, _ = build_apk(timer)")
    assert bad != REL, "故障注入未生效（样本串不匹配）"
    m = re.search(r"apk,\s*(\w+)\s*=\s*build_apk\(timer\)", bad)
    assert m and m.group(1) == "_", "故障注入后守卫仍判绿——断言失效"
