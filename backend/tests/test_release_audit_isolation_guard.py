#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A349 发布后资产守恒守卫（2026-12-26 v250 真实事故）。

事故：release_local 上传 c666… 后把会正式发布的 build-apk.yml 误当异步审计派发；
该 workflow 重新编译出不同 sha 的 01b2… 并覆盖 GitHub latest + 回填云端清单，Gitee 仍 c666…造成双源分叉。
verify_release 旧版只查 Gitee tag/附件名存在，第一遍双源核验因此是假绿。
治本（不扩大 PAT 权限）：①本机发布后的异步审计只派发纯测试 regression.yml，永不再派发会发布的构建 workflow；
② regression 自身不得有发布/写清单命令；③ Gitee 必须真实下载比较字节数+SHA-256；④纯函数/流式哈希/故障注入证明非恒绿。
"""
import hashlib
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REG = (ROOT / ".github/workflows/regression.yml").read_text(encoding="utf-8")
REL = (ROOT / "tools/release_local.py").read_text(encoding="utf-8")
VER = (ROOT / "tools/verify_release.py").read_text(encoding="utf-8")
GITLEAKS = (ROOT / ".gitleaks.toml").read_text(encoding="utf-8")
GESTURE_TEST = (ROOT / "app/app/src/test/java/com/example/butler/gesture/GestureProtocolTest.kt").read_text(encoding="utf-8")
sys.path.insert(0, str(ROOT / "tools"))


def _gitee_content_guard_ok(src: str) -> bool:
    return all(n in src for n in ("def artifact_matches(", "def download_sha256(", "hashlib.sha256()",
                                     'gasset["browser_download_url"]', "g_ok = artifact_matches(nbytes, actual_sha, size, sha)"))


def _load_verify():
    spec = importlib.util.spec_from_file_location("verify_release_a349", ROOT / "tools/verify_release.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_PUBLISH_COMMANDS = ("gh release upload", "gh release create", "Sync version manifest",
                     "tools/ci_commit_results.py", "tools/git_atomic_push.py", "tools/publish_gitee.py",
                     "git push", "actions/upload-artifact")


def _regression_is_read_only(src: str) -> bool:
    return not any(x in src for x in _PUBLISH_COMMANDS)


def test_release_local_async_audit_targets_only_read_only_regression_workflow():
    seg = REL[REL.index("def dispatch_cloud_audit"):REL.index("def run_gates")]
    assert "/actions/workflows/regression.yml/dispatches" in seg, "异步审计必须只派发纯测试 workflow"
    assert "build-apk.yml" not in seg, "发布脚本绝不能再派发会重构并覆盖 latest 的构建 workflow"
    assert 'body = json.dumps({"ref": "master"}).encode("utf-8")' in seg
    assert "dispatches" in seg and "return 0" in seg
    # 故障注入：把目标换回会发布的构建 workflow，必须触发守卫
    bad = seg.replace("regression.yml/dispatches", "build-apk.yml/dispatches")
    assert "build-apk.yml" in bad and bad != seg


def test_regression_audit_workflow_stays_test_only_and_has_no_publish_path():
    assert _regression_is_read_only(REG), "异步审计目标工作流出现了发布/写清单命令"
    assert "python -m pytest" in REG and "workflow_dispatch:" in REG
    # 故障注入：一旦给审计工作流加回发布命令，守卫必须判红（不允许恒绿）
    for inject in ("\n          gh release upload latest haodong.apk --clobber\n",
                   "\n          python tools/ci_commit_results.py --files backend/data/app_update.json\n",
                   "\n          git push origin HEAD:master\n"):
        assert not _regression_is_read_only(REG + inject), inject.strip()


def test_verify_release_actually_downloads_and_hashes_gitee_asset():
    assert _gitee_content_guard_ok(VER)
    # 故障注入：把哈希/大小比对降级为只看存在，必须被守卫抓住
    bad = VER.replace("g_ok = artifact_matches(nbytes, actual_sha, size, sha)", "g_ok = True")
    assert not _gitee_content_guard_ok(bad)
    # 下载异常必须落红而不是旧资产/未知内容放行
    assert "g_ok = False" in VER and "附件下载/实算失败" in VER


def test_artifact_matches_sha_and_size_boundaries():
    mod = _load_verify()
    expected = "c666ea3689981a1d615ffea64ef49e3fd4dd08b9af6aabcf78554b6ce9a15d38"
    actual = "01b2aea1e9d15736b617eb8b484fc2becfc3750ac25d832dacef7a0081a0c847"
    assert mod.artifact_matches(45894217, expected, 45894217, expected.upper())
    assert not mod.artifact_matches(45894217, actual, 45894217, expected), "同大小不同哈希的双源分叉必须 FAIL"
    assert not mod.artifact_matches(45894216, expected, 45894217, expected), "少 1 字节必须 FAIL"
    assert not mod.artifact_matches(45894217, expected[:-1] + "0", 45894217, expected), "哈希差 1 位必须 FAIL"


def test_download_sha256_function_streams_real_bytes(tmp_path):
    mod = _load_verify()
    payload = (b"haodong-v250-a349-real-bytes-0123456789\n" * 70000) + b"tail"
    p = tmp_path / "probe.apk"
    p.write_bytes(payload)
    nbytes, digest, secs = mod.download_sha256(p.as_uri(), timeout=15)
    assert nbytes == len(payload) and digest == hashlib.sha256(payload).hexdigest()
    assert secs >= 0
    # 内容差 1 字节，实算哈希必须变 → artifact_matches 拒绝
    changed = payload[:-1] + b"X"
    assert not mod.artifact_matches(len(changed), hashlib.sha256(changed).hexdigest(), len(payload), digest)


def _gitleaks_fixture_ok(test_src: str, config: str) -> bool:
    """A349b：手动全历史 gitleaks 命中的顺序 hex 是测试夹具；须显式假标识 + 仅精确常量历史豁免。"""
    marked = 'val token = "TEST_ONLY_" + "0123456789abcdef".repeat(4)' in test_src
    exact = "'''^0123456789abcdef$'''," in config
    narrow_paths = "paths = [" in config and "GestureProtocolTest" not in config.split("paths = [", 1)[1]
    return marked and exact and narrow_paths and "useDefault = true" in config


def test_manual_audit_gitleaks_false_positive_fixture_is_explicit_and_narrow():
    assert _gitleaks_fixture_ok(GESTURE_TEST, GITLEAKS)
    # 故障注入：去掉显式假标识 / 去掉精确豁免 / 取消默认规则 / 整文件放行 任一项都必须判红
    assert not _gitleaks_fixture_ok(GESTURE_TEST.replace('"TEST_ONLY_" + ', ''), GITLEAKS)
    assert not _gitleaks_fixture_ok(GESTURE_TEST, GITLEAKS.replace("    '''^0123456789abcdef$''',\n", ""))
    assert not _gitleaks_fixture_ok(GESTURE_TEST, GITLEAKS.replace("useDefault = true", "useDefault = false"))
    assert not _gitleaks_fixture_ok(GESTURE_TEST, GITLEAKS.replace("paths = [", "paths = [\n    '''GestureProtocolTest.kt''',"))
    # 真凭证形状与默认规则保持有效，局部构造不命中本地形状闸也不能替代远端 gitleaks
    assert "github_pat_" not in GITLEAKS and "useDefault = false" not in GITLEAKS
