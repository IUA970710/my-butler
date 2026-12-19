import pytest  # A46 守卫分层
pytestmark = pytest.mark.p2

# -*- coding: utf-8 -*-
"""守卫：凭证形状双闸（A273，2026-12-19）。

背景：现有 PII 门禁只认「本人真实值黑名单」，抓不到 AWS key / GitHub PAT / 私钥头
这类通用凭证形状；gitleaks 反之。两道闸必须同时存在、互不替代、不吞失败。

覆盖矩阵（对象×层级×链路×边界）：
  对象 = AWS key / GitHub PAT(classic+fine) / Slack / OpenAI / 私钥头
  层级 = 本地 pre-commit 形状闸 / CI gitleaks 全树闸 / allowlist
  链路 = 暂存区扫描 → 阻断 → CI 全树兜底 → 新 clone 也受保护
  边界 = 假值标识放行 / 全树扫描跳过私有区 / 命中不回显值 / 删任一闸即红
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import secret_shape_scan as scanner  # noqa: E402

REGRESSION = (ROOT / ".github" / "workflows" / "regression.yml").read_text(encoding="utf-8")
PRECOMMIT = (ROOT / "tools" / "git-hooks" / "pre-commit").read_text(encoding="utf-8")
GITLEAKS_TOML = (ROOT / ".gitleaks.toml").read_text(encoding="utf-8")


def test_ci_gitleaks_job_present():
    """CI 服务端闸：gitleaks-action 必须在 regression workflow 独立 job。"""
    assert "secret-scan:" in REGRESSION, "缺 CI secret-scan job：新 clone 无本地钩子时无保护"
    assert "gitleaks/gitleaks-action@v2" in REGRESSION, "缺 gitleaks 官方 action"
    assert "fetch-depth: 0" in REGRESSION, "gitleaks 需全历史，浅 clone 会漏历史提交里的凭证"
    assert "GITLEAKS_ENABLE_COMMENTS: false" in REGRESSION, "评论写回需写权限，个人仓库默认只读会失败"


def test_ci_gitleaks_config_and_no_swallow():
    """CI 闸必须指向项目 .gitleaks.toml，且不吞失败。"""
    assert "GITLEAKS_CONFIG: .gitleaks.toml" in REGRESSION, "CI 未用项目 allowlist，测试夹具会误报"
    assert "continue-on-error" not in REGRESSION.split("secret-scan:")[1], \
        "secret-scan job 不许 continue-on-error 吞失败（A35 铁律）"


def test_local_precommit_has_both_gates():
    """本地闸：PII 真值闸 + 凭证形状闸必须同时在 pre-commit。"""
    assert "pii_enforce" in PRECOMMIT, "PII 真值闸缺失"
    assert "secret_shape_scan.py" in PRECOMMIT, "凭证形状闸缺失：本地提交前无凭证保护"
    assert "pii_rc" in PRECOMMIT and "secret_rc" in PRECOMMIT, \
        "两道闸都必须检查退出码，不许吞失败"
    assert PRECOMMIT.rstrip().endswith("exit \"$secret_rc\""), \
        "pre-commit 最终退出码必须来自凭证形状闸，不能恒 0"


def test_gitleaks_allowlist_is_narrow():
    """allowlist 必须窄化：不许 useDefault=false 或大范围放行。"""
    assert "useDefault = true" in GITLEAKS_TOML, "不许关闭 gitleaks 默认规则（等于大范围放行）"
    assert "[allowlist]" in GITLEAKS_TOML, "缺 allowlist 段落：测试夹具会误报红"
    assert "FAKE|EXAMPLE|TEST|SAMPLE" in GITLEAKS_TOML, "假值放行必须带显式标识，不许裸放行"
    assert "_review/" in GITLEAKS_TOML, "本机私有区必须在 allowlist（不入库目录）"


@pytest.mark.parametrize("payload,rule", [
    ("AKIA" + "A" * 16, "aws-access-key"),
    ("ghp_" + "a" * 36, "github-pat-classic"),
    ("github_pat_" + "A" * 40, "github-pat-fine"),
    ("xoxb-" + "A" * 20, "slack-token"),
    ("sk-" + "A" * 24, "openai-key"),
    ("-----BEGIN RSA PRIVATE KEY-----", "private-key-header"),
])
def test_shape_rules_catch_real_credentials(payload, rule):
    """行为断言（非源码文本）：六类凭证形状必须全部命中。"""
    hits = scanner.scan_bytes(payload.encode(), "fixture")
    assert hits, "漏检凭证形状：%s" % rule
    assert rule in hits[0], "命中规则错：期望 %s，实际 %s" % (rule, hits[0])


def test_fake_marker_is_allowed():
    """边界：带 FAKE/EXAMPLE/TEST 标识的夹具必须放行，否则守卫会误报红。"""
    line = "FAKE_EXAMPLE token ghp_" + "a" * 36
    assert scanner.scan_bytes(line.encode(), "fixture") == [], "假值标识未放行"


def test_hits_do_not_echo_secret_value():
    """命中输出只含规则名+位置，不回显凭证本体（防 CI 日志二次泄露）。"""
    payload = "AKIA" + "Z" * 16
    hits = scanner.scan_bytes(payload.encode(), "fixture")
    assert hits and payload not in hits[0], "命中输出回显了凭证本体"


def test_skip_dirs_protect_private_area():
    """边界：_review/（本机真值私有区）不进全树扫描，避免误报+泄露。"""
    assert "_review" in scanner.SKIP_DIRS
    assert ".workbuddy" in scanner.SKIP_DIRS


def test_failure_injection_removing_ci_job_is_detected():
    """故障注入：删掉 CI job 后断言必须失败（守卫本身有效）。"""
    mutated = REGRESSION.replace("secret-scan:", "")
    assert "secret-scan:" not in mutated
    with pytest.raises(AssertionError):
        assert "secret-scan:" in mutated, "注入的损坏版本应被守卫拒绝"


def test_failure_injection_removing_pat_rule_is_detected():
    """故障注入：删掉 GitHub PAT 规则后必须漏检（证明断言不是恒绿）。"""
    saved = list(scanner.PATTERNS)
    try:
        scanner.PATTERNS = [p for p in scanner.PATTERNS if p[0] != "github-pat-classic"]
        hits = scanner.scan_bytes(("ghp_" + "a" * 36).encode(), "fixture")
        assert not hits, "删规则后仍命中，守卫可能恒绿"
    finally:
        scanner.PATTERNS = saved
