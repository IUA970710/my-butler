# -*- coding: utf-8 -*-
"""A336 守卫：手动下拉刷新不得误报「漏跑/补跑」，补跑提示不得臆测「设备关机/休眠」。

事故（2026-12-24 20:09 用户手动下拉机票页）：报告顶部出现
「⚠ 距上次运行已 44 小时，中间漏跑（设备关机/休眠），本次为补跑，已覆盖整个窗口。」
根因：
  1. check.py 仅凭 state.json 的 last_run 间隔 > 26h 判漏跑，不看触发来源；
     APP 下拉刷新走 refresh-report.yml 的 check.py --dry --force，是用户主动重算。
  2. 文案把原因归为「设备关机/休眠」，但三个机票任务由云端 cron 调度，
     设备开关机不影响云端执行（旧 heartbeat.py 本机时代遗留）。
  3. state.json 的 last_run 曾被旧版本同步回退到 12-22，制造 44h 假空档；
     同期定时任务实际正常运行（12-23/12-24 均有 task results 提交）。

矩阵：对象(去程/返程 check.py) × 层级(判据→文案→报告 HTML→守卫)
      × 链路(APP 下拉/强制重抓 --dry / 定时 scheduled.yml 非 dry)
      × 边界(首次运行/时间戳损坏/时区/故障注入)
"""
from __future__ import annotations

import datetime
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "scripts" / "shared"))
sys.path.insert(0, str(ROOT / "backend" / "scripts" / "rebuild" / "flight"))
sys.path.insert(0, str(ROOT / "backend" / "scripts" / "rebuild" / "guard"))

import check  # noqa: E402

CHECK_SRC = (ROOT / "backend/scripts/rebuild/flight/check.py").read_text(encoding="utf-8")
REFRESH_WF = (ROOT / ".github/workflows/refresh-report.yml").read_text(encoding="utf-8")


def test_manual_dry_refresh_never_claims_missed_run():
    """APP 下拉/强制重抓走 --dry，距上次再久也不得输出补跑横幅。"""
    note = check.catchup_gap_note(
        "2026-12-22T15:31:27",
        now=datetime.datetime(2026, 12, 24, 12, 9, 0),
        dry=True,
    )
    assert note == "", f"手动刷新误报补跑: {note}"


def test_scheduled_run_with_real_gap_still_reports_catchup():
    """真实定时运行间隔 > 26h 仍保留补跑提示，不丢告警能力。"""
    note = check.catchup_gap_note(
        "2026-12-22T15:31:27",
        now=datetime.datetime(2026, 12, 24, 12, 9, 0),
        dry=False,
    )
    assert "44 小时" in note, f"真实长间隔未报告: {note}"
    assert "补跑" in note or "补查" in note


def test_catchup_text_never_blames_device_sleep():
    """云端 cron 调度，设备关机/休眠不是漏跑原因，文案不得臆测归因。"""
    note = check.catchup_gap_note(
        "2026-12-22T15:31:27",
        now=datetime.datetime(2026, 12, 24, 12, 9, 0),
        dry=False,
    )
    assert "设备关机" not in note and "休眠" not in note, note


def test_first_run_and_broken_stamp_are_silent():
    """首次运行、损坏时间戳均不报警（边界）。"""
    now = datetime.datetime(2026, 12, 24, 20, 9, 0)
    assert check.catchup_gap_note(None, now=now, dry=False) == ""
    assert check.catchup_gap_note("not-a-timestamp", now=now, dry=False) == ""
    assert check.catchup_gap_note("2026-12-24T11:00:00", now=now, dry=False) == ""


def test_check_main_uses_pure_function_with_dry_flag():
    """故障注入：main 必须把 dry 传入判据，不能绕开纯函数裸算 26h。"""
    assert "catchup_gap_note(" in CHECK_SRC
    assert "gap_note = catchup_gap_note(st.get('last_run'), dry=dry)" in CHECK_SRC
    main_src = CHECK_SRC[CHECK_SRC.index("def main("):]
    assert "gap_h > 26" not in main_src, "裸 26h 判据必须收敛到 catchup_gap_note"
    assert "dry=dry" in CHECK_SRC, "main 未把 dry 传入补跑判据"
    assert "python check.py --dry --force" in REFRESH_WF, "APP 手动刷新仍走 --dry"


def test_timezone_aware_stamps_do_not_shift_gap():
    """带时区的时间戳与 naive 时间戳混用时不得产生 8h 偏差。"""
    note = check.catchup_gap_note(
        "2026-12-22T15:31:27+00:00",
        now=datetime.datetime(2026, 12, 24, 12, 9, 0),
        dry=False,
    )
    assert "44 小时" in note, note
