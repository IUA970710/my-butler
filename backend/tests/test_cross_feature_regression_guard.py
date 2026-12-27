# -*- coding: utf-8 -*-
"""SC-20261227-AB-GUARD / 用户红线：修 A 不得破坏 B。

本守卫是常设承诺的可执行落点：每输入一个共享模块改动，覆盖其不同消费方，真实子进程重跑跨功能守卫；
任一能力红/守卫缺失/矩阵为空都必须阻止通过。故障注入证明该机制不是永远为绿的摆设。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import cross_feature_regression_matrix as matrix

def test_red_line_matrix_has_distinct_critical_capabilities_with_existing_guards():
    ids = [e["id"] for e in matrix.MATRIX]
    assert len(ids) == len(set(ids)) >= 5
    for needed in ("report_refresh_readback", "notification_isolated", "flight_truth_and_resilience", "main_ui_responsiveness", "data_and_finance_integrity"):
        assert needed in ids, "缺少关键 B 能力登记: " + needed
    for e in matrix.MATRIX:
        assert e["triggers"] and e["guards"], "影响面/验收不得留空: " + e["id"]
        for g in e["guards"]:
            assert (matrix.TESTS / g).is_file(), "登记的回归守卫不能不存在: " + g

def test_shared_module_change_selects_all_consumers_not_only_changed_feature():
    api = matrix.select_for_files(["app/app/src/main/java/com/example/butler/data/GitHubApi.kt"])
    ids = {e["id"] for e in api}
    assert {"report_refresh_readback", "notification_isolated"} <= ids, "改共享 GitHubApi 必须同时验报告回读与通知两个消费方"
    rr = matrix.select_for_files(["app/app/src/main/java/com/example/butler/data/ReportRefresh.kt"])
    assert "report_refresh_readback" in {e["id"] for e in rr}
    assert "notification_isolated" not in {e["id"] for e in rr}, "无关能力不靠 claiming 全矩阵已覆盖；commit 仍会跑全矩阵"
    flight = matrix.select_for_files(["backend/scripts/rebuild/flight/check.py"])
    assert {"report_refresh_readback", "flight_truth_and_resilience"} <= {e["id"] for e in flight}
    assert matrix.select_for_files(["docs/notes.md"]) == [], "无登记路径应空，提醒为新增共享文件补登记"

def test_fault_injection_failing_guard_and_missing_guard_are_both_caught(tmp_path):
    bad_guard = tmp_path / "test_injected_broken_B.py"
    bad_guard.write_text("def test_B_regressed():\n    assert False, 'simulated B regression'\n", encoding="utf-8")
    rc, out = matrix.run_guard_files([bad_guard])
    assert rc != 0 and "simulated B regression" in out, "回归引擎必须能抓到真实失败守卫"
    rc2, out2 = matrix.run_guard_files([tmp_path / "test_guard_was_deleted.py"])
    assert rc2 != 0 and "test_guard_was_deleted.py" in out2, "缺文件不能被当成通过"

def test_actual_cross_feature_matrix_runs_green_now():
    """每次提交真实重跑：报告回读/新鲜防倒退/机票真值与兜底/通知时差/主线程/手势/任务保存/自动记账/原子推送。"""
    rc, out = matrix.run_matrix()
    assert rc == 0, "跨功能回归矩阵有红：\n" + out[-5000:]
    assert "passed" in out and "failed" not in out.lower().split("warnings summary")[0].split("passed")[-1], out[-1200:]
