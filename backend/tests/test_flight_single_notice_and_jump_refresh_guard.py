"""A65/A66 守卫：本机机票任务不得重复写通知；通知直达报告页必须重拉。

根因（2026-11-30 14:00 用户截图）：
  A65 双弹：本机 run_local.py(14:00:02) 与云端 scheduled.yml(13:58 cron) 各跑一次
  check.py，两边独立写通知 → 14:00:29 / 14:00:44 两条内容完全相同的机票命中弹窗。
  修法：本机点火器注入 FLIGHT_NO_NOTICE=1，check.py 命中时跳过写入；云端不注入。
  A66 旧戳：通知点击只切 tab(jumpReport/jumpToken)，不重拉报告。APP 一直开着时
  reports 仍是启动那刻的缓存(02:08 戳)，14:00 云端已更新却显示旧数据。
  修法：通知直达 LaunchedEffect 内 lifecycleScope 定向重拉目标报告。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECK_PY = ROOT / "backend" / "scripts" / "rebuild" / "flight" / "check.py"
RUN_LOCAL = ROOT / "tools" / "local_morning" / "run_local.py"
SCHEDULED_YML = ROOT / ".github" / "workflows" / "scheduled.yml"
MAIN_ACTIVITY = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" /
                 "example" / "butler" / "MainActivity.kt")


def test_a65_local_igniter_disables_flight_notice():
    """本机点火器必须注入 FLIGHT_NO_NOTICE=1，切断本机通知写入。"""
    src = RUN_LOCAL.read_text(encoding="utf-8")
    assert "FLIGHT_NO_NOTICE='1'" in src or 'FLIGHT_NO_NOTICE="1"' in src, (
        "本机 run_local.py 未注入 FLIGHT_NO_NOTICE=1：本机与云端双写通知，同一命中弹两次"
    )


def test_a65_check_py_honors_no_notice_switch():
    """check.py 命中时必须判断 FLIGHT_NO_NOTICE，跳过写入但保留 state 推进。"""
    src = CHECK_PY.read_text(encoding="utf-8")
    assert "FLIGHT_NO_NOTICE" in src, "check.py 未实现 FLIGHT_NO_NOTICE 开关"
    # 判断必须在写 notices 的动作之前（防止开关被绕过）
    guard_at = src.find("FLIGHT_NO_NOTICE")
    write_at = src.find("append_app_notice(", guard_at)
    assert guard_at > 0 and write_at > guard_at, (
        "FLIGHT_NO_NOTICE 判断必须位于通知写入之前"
    )


def test_a65_cloud_workflow_must_not_disable_notice():
    """云端 workflow 不得注入 FLIGHT_NO_NOTICE，否则关机后无机票弹窗（违反 A58）。"""
    yml = SCHEDULED_YML.read_text(encoding="utf-8")
    assert "FLIGHT_NO_NOTICE" not in yml, (
        "云端 scheduled.yml 不能设 FLIGHT_NO_NOTICE：通知生产必须留在云端"
    )


def test_a66_notification_jump_refreshes_target_report():
    """通知直达报告页时必须重拉目标报告，不能只切 tab 显示旧戳。"""
    kt = MAIN_ACTIVITY.read_text(encoding="utf-8")
    assert "A66" in kt, "MainActivity 缺少 A66 修复标注"
    # 定位通知跳转的 LaunchedEffect 块
    start = kt.find("LaunchedEffect(incomingNotice.value)")
    assert start >= 0, "找不到通知跳转 effect"
    end = kt.find("// 启动即加载", start)
    block = kt[start:end if end > start else start + 2000]
    assert "loadReportHtml" in block, (
        "通知跳转块内必须调用 CloudData.loadReportHtml 重拉报告"
    )
    assert "lifecycleScope.launch" in block, (
        "重拉必须用独立协程：本 effect 会把 incomingNotice 置 null，"
        "在同一协程内重拉会被 effect 重启取消"
    )
    assert "reportKey" in block, "必须按通知 target 定向重拉对应报告"
    assert "reports = reports + (reportKey to fresh)" in block, (
        "重拉结果必须写回 reports，否则 Compose 不会重组、WebView 不刷新"
    )
