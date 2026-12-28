# -*- coding: utf-8 -*-
"""A359 耗时自检落地：缺发布凭据必须在完整门禁/构建前快失败。

A358 实测第2次 release 总127.0s，其中打包85.7s，最后才因便携Git未入PATH、Gitee token缺失退出。
本守卫锁：非dry-run先快速检查GH/Gitee，缺任一不跑run_gates/build_apk/publish；原发布时校验仍在。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


def _source():
    return (TOOLS / "release_local.py").read_text(encoding="utf-8")


def test_main_checks_credentials_before_any_gate_or_build():
    src = _source()
    main = src.split("def main(argv=None)", 1)[1]
    assert "check_publish_credentials(a.dry_run)" in main
    assert main.index("check_publish_credentials(a.dry_run)") < main.index("run_gates(timer, a.dry_run)") < main.index("build_apk(timer)") < main.index("publish_and_deliver(timer, apk")
    fn = src.split("def check_publish_credentials", 1)[1].split("def publish_and_deliver", 1)[0]
    assert "if dry:" in fn and "return" in fn.split("if dry:", 1)[1].split("if not github_token", 1)[0]
    assert fn.index("if not github_token():") < fn.index("if not gitee_token():")
    # 故障注入：如果只把快检放构建后或移回发布函数，main顺序断言必须失败。
    broken = src.replace("        check_publish_credentials(a.dry_run)\n        run_gates", "        run_gates")
    assert "check_publish_credentials(a.dry_run)" not in broken.split("def main(argv=None)", 1)[1].split("timer = Timer()", 1)[1]


def test_missing_gitee_or_github_stops_before_expensive_steps(monkeypatch):
    import release_local as r
    called = []
    monkeypatch.setattr(r, "run_gates", lambda *a, **k: called.append("gates"))
    monkeypatch.setattr(r, "build_apk", lambda *a, **k: called.append("build"))
    monkeypatch.setattr(r, "publish_and_deliver", lambda *a, **k: called.append("publish") or 0)
    cases = [("gh-only", lambda: "fake-gh", lambda: ""), ("gitee-only", lambda: "", lambda: "fake-gitee"), ("neither", lambda: "", lambda: "")]
    for _, gh, ge in cases:
        called.clear()
        monkeypatch.setattr(r, "github_token", gh)
        monkeypatch.setattr(r, "gitee_token", ge)
        assert r.main([]) == 1
        assert called == [], f"缺发布凭据却进入了昂贵阶段: {called}"


def test_dry_run_skips_credential_requirement_but_keeps_original_flow(monkeypatch):
    import release_local as r
    called = []

    def _must_not_query_token():
        raise AssertionError("dry-run不应读取或要求发布凭据")

    monkeypatch.setattr(r, "github_token", _must_not_query_token)
    monkeypatch.setattr(r, "gitee_token", _must_not_query_token)
    monkeypatch.setattr(r, "run_gates", lambda *a, **k: called.append("gates"))
    monkeypatch.setattr(r, "build_apk", lambda *a, **k: called.append("build") or Path("x"))
    monkeypatch.setattr(r, "publish_and_deliver", lambda *a, **k: called.append("publish") or 0)
    assert r.main(["--dry-run"]) == 0
    assert called == ["gates", "build", "publish"]


def test_publish_still_keeps_original_guards_as_defense_in_depth():
    src = _source()
    pub = src.split("def publish_and_deliver", 1)[1].split("def main(argv=None)", 1)[0]
    assert "if not github_token():" in pub and "raise RuntimeError" in pub
    assert "if not gitee_token():" in pub and 'GITEE_TOKEN 为空' in pub
    assert "token_from_apk" not in pub
    # 原守卫未删：两个关键运行时检查各至少出现两次（快检+发布时）。
    assert src.count("if not gitee_token():") >= 2 and src.count("if not github_token():") >= 2
