# -*- coding: utf-8 -*-
"""守卫：A263 全通道 PII 门禁不可退化（2026-12-17）。

背景：邮箱曾因 git_atomic_push 绕过 pre-push 钩子泄露到公开仓库。
本守卫锁死：
  1. 三条 Python 推云通道在上传前强制调用 PII 门禁；
  2. CI regression 有全树扫描 job（新 clone 也受保护）；
  3. 钩子源码与安装脚本入库（可被每个 clone 安装）；
  4. 门禁模块行为正确（含故障注入：真值/邮箱/坐标命中，占位符不误报）。

所有断言为行为断言（喂文本给纯函数），不是源码文本匹配——避免"逻辑埋在 main() 里
无法测试"的 A245 教训。源码级断言只用于"通道是否接线"，且明确标注。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from pii_enforce import (  # noqa: E402
    find_hits, enforce_bytes, PIIBlocked, scan_all,
    BASELINE, self_test, _fake_mail, is_historical,
)


def test_enforce_module_selftest():
    assert self_test() == "SELFTEST_OK"


def test_detects_email_and_coordinate():
    # 行为断言：通用模式命中 QQ邮箱 / 邮箱 / 坐标字段
    assert any(k == "QQ邮箱" for k, _ in find_hits("to=" + _fake_mail()))
    assert any(k == "邮箱地址" for k, _ in find_hits("user@" + "example.org"))
    assert any(k == "坐标字段" for k, _ in find_hits('{"latitude":22.71' + '262}'))


def test_detects_blacklist_exact_value():
    # 行为断言：真值黑名单项用注入值命中，纯数字带边界
    fake = "31415.92"
    assert find_hits("amount=" + fake, values=[fake])
    assert not find_hits("amount=314159.26", values=[fake]), "数字子串不应误伤"


def test_placeholders_not_flagged():
    assert find_hits("示例 xxxx@qq.com / noreply@users.noreply.github.com") == []
    assert find_hits("普通小数 22.7 与 lon 114.5") == []


def test_enforce_bytes_blocks_and_passes():
    try:
        enforce_bytes(("x=" + _fake_mail()).encode(), "inject", values=[])
    except PIIBlocked:
        pass
    else:
        raise AssertionError("邮箱必须被拦截")
    assert enforce_bytes(b"clean content", "inject", values=[]) is True


def test_all_three_push_channels_wired():
    """源码接线断言：三条通道都必须 import 并调用门禁（含 APP 通道说明）。"""
    files = {
        "tools/git_atomic_push.py": "pii_enforce",
        "tools/ci_commit_results.py": "pii_enforce",
        "tools/local_morning/publish_app.py": "pii_enforce",
    }
    for rel, needle in files.items():
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert needle in text, "%s 未接入 PII 门禁" % rel
        assert "enforce_files" in text, "%s 未调用 enforce_files" % rel


def test_ci_has_full_tree_scan_job():
    wf = (ROOT / ".github" / "workflows" / "regression.yml").read_text(encoding="utf-8")
    assert "pii-scan:" in wf, "CI 缺 PII 全树扫描 job"
    assert "pii_enforce.py --all" in wf, "CI 未跑全树扫描"


def test_hooks_and_installer_are_in_repo():
    """钩子源码入库——新 clone 可安装，不比本机私有状态。"""
    for rel in ("tools/git-hooks/pre-push", "tools/git-hooks/pre-commit",
                "tools/install_pii_guard.py"):
        assert (ROOT / rel).is_file(), "%s 必须入库" % rel
    installer = (ROOT / "tools" / "install_pii_guard.py").read_text(encoding="utf-8")
    assert "pre-commit" in installer and "pre-push" in installer, "安装脚本必须装两个钩子"


def test_baseline_has_justification():
    """baseline 豁免必须写明原因与清理计划，禁止无理由永久豁免。"""
    for rel, reason in BASELINE.items():
        assert reason.strip(), "baseline 项 %s 缺豁免理由" % rel
        assert ("待" in reason or "计划" in reason or "清理" in reason), \
            "baseline 项 %s 缺清理计划" % rel


def test_historical_logs_skip_pattern_but_keep_blacklist():
    """边界：历史日志含旧邮箱，只跑真值黑名单不跑通用模式——否则阻断 CI 结果提交。"""
    assert is_historical("backend/data/runs/flight_1400.jsonl")
    assert is_historical("docs/台账历史/2026-11-30-A70归档.md")
    assert not is_historical("backend/data/notifications/notices.json")
    # 行为：活跃路径里的邮箱必被通用模式拦（历史路径靠 is_historical 跳过通用模式）
    try:
        enforce_bytes(("旧邮箱 " + _fake_mail()).encode(), "active", values=[])
    except PIIBlocked:
        pass
    else:
        raise AssertionError("活跃文件邮箱必须被拦")


def test_scan_all_respects_baseline_and_scope():
    """行为断言：scan_all 只扫活跃区，baseline 文件被跳过。"""
    hits = scan_all(values=[])  # 不加载本地黑名单，纯通用模式
    # 命中里不得出现 baseline 豁免文件
    assert all(rel not in BASELINE for rel, _, _ in hits), "baseline 文件不得被扫出"
    # 不得扫到本机材料/缓存目录
    assert all(not rel.startswith(("_review/", "backend/scripts/rebuild/cache/", ".git/"))
               for rel, _, _ in hits), "扫描范围越界"
