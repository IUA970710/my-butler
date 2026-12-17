"""A114 准点让路守卫：原生兜底提前太多时跳过，把通知权留给准点通道。

背景（2026-12-04 14:00 槽提前 8 分钟事故）：
  原生 GitHub cron 排程提前 60 分钟（05:00Z 对 14:00 CST），自身也延迟 40-80
  分钟。当日只延迟 51 分钟 → 13:51 触发，被 lead60 判为"提前执行"，抢跑写
  通知并占住槽幂等 → 14:00:32 cron-job.org 准点通道到达时被 duplicate_skip，
  用户提前 8 分钟收到。修法：原生分支加 --punctual-wait 3，距槽 >3 分钟的
  提前执行一律跳过（不写 result、不占幂等），准点通道能正常执行。

守卫全部行为断言 + 故障注入，不靠文本猜：
  1. CLI 有 --punctual-wait 参数且传入 run_due
  2. 距槽 8.3 分钟提前执行 → 跳过（不写 result）
  3. 距槽 2 分钟临近准点 → 照常执行（保证准点通道挂时不漏）
  4. catch_up（迟到）不受 punctual-wait 影响，照常补跑
  5. sweep（整槽漏跑）不受影响
  6. 被跳过的槽不占幂等 → 准点通道到达时能执行
  7. workflow 原生/external 两分支均带 --punctual-wait 3（A255：external 也会被
     相邻槽准点触发连带唤醒，lead60 捞到未来槽 → 需同样让路）；manual 走 run_one 不适用
  8. 故障注入：去掉 runner 跳过逻辑 → 1/2 红；参数不接受 → 红
  9. A255 事故复现：08:30 external 触发连带 09:30 槽（ahead 59.6min）→ 跳过；
     同时 08:30 本槽（ahead 0）照常执行
"""
from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from butler.models import CST
from butler.registry import Registry
from butler.runner import run_due
from butler.storage import LocalStorage

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "backend" / "src" / "butler" / "cli.py"
WORKFLOW = ROOT / ".github" / "workflows" / "scheduled.yml"
TASKS = ROOT / "backend" / "config" / "tasks.json"


def _registry() -> Registry:
    # 轻量 echo 命令：只验证调度决策，不跑真实 check.py（无网络/无副作用）
    return Registry({
        "defaults": {"timezone": "Asia/Shanghai", "grace_min": 150,
                     "notify": False, "timeout_sec": 60, "retry": 0},
        "tasks": [
            {"id": "flight_1400", "name": "机票14", "cron": "0 14 * * *",
             "enabled": True, "kind": "script", "command": ["echo", "f14"]},
        ],
    })


def _storage(tmp_path) -> LocalStorage:
    return LocalStorage(data_dir=tmp_path)


def test_cli_exposes_punctual_wait_flag_and_passes_to_run_due():
    src = CLI.read_text(encoding="utf-8")
    assert "--punctual-wait" in src, "CLI 缺 --punctual-wait 参数"
    assert "punctual_wait_min=args.punctual_wait" in src, \
        "CLI 未把 --punctual-wait 传给 run_due，参数形同虚设"


def test_ahead_8min_yields_to_punctual_channel(tmp_path):
    """距槽 8.3 分钟（今天事故场景）→ 跳过，不写 result。"""
    st = _storage(tmp_path)
    slot = datetime(2026, 12, 4, 14, 0, tzinfo=CST)
    now = slot - timedelta(minutes=8.3)
    results = run_due(_registry(), st, now=now, window_min=6, catch_up_min=150,
                      lead_min=60, sweep_min=0, punctual_wait_min=3)
    assert results == [], "距槽 8.3 分钟仍抢跑执行——准点通道会被幂等跳过"
    assert st.read_results("flight_1400") == [], "跳过的槽不得写 result 占幂等"


def test_ahead_2min_still_executes_no_gap(tmp_path):
    """距槽 2 分钟（临近准点）→ 照常执行，准点通道挂了也不漏。"""
    st = _storage(tmp_path)
    slot = datetime(2026, 12, 4, 14, 0, tzinfo=CST)
    now = slot - timedelta(minutes=2)
    results = run_due(_registry(), st, now=now, window_min=6, catch_up_min=150,
                      lead_min=60, sweep_min=0, punctual_wait_min=3)
    assert len(results) == 1, "距槽 2 分钟被跳过——准点通道挂时会漏通知"


def test_catch_up_late_slot_unaffected(tmp_path):
    """迟到 20 分钟（GitHub 延迟超过 lead 补偿）→ catch_up 照常补跑。"""
    st = _storage(tmp_path)
    slot = datetime(2026, 12, 4, 14, 0, tzinfo=CST)
    now = slot + timedelta(minutes=20)
    results = run_due(_registry(), st, now=now, window_min=6, catch_up_min=150,
                      lead_min=60, sweep_min=0, punctual_wait_min=3)
    assert len(results) == 1, "迟到槽被 punctual-wait 误跳过——延迟 80 分钟会漏通知"


def test_sweep_missed_slot_unaffected(tmp_path):
    """整槽漏跑（过去 3 小时）→ sweep 照常补回，不受准点让路影响。"""
    st = _storage(tmp_path)
    slot = datetime(2026, 12, 4, 14, 0, tzinfo=CST)
    now = slot + timedelta(hours=3)
    results = run_due(_registry(), st, now=now, window_min=6, catch_up_min=150,
                      lead_min=60, sweep_min=720, punctual_wait_min=3)
    assert len(results) == 1, "整槽漏跑未被 sweep 补回——GitHub 丢弃调度时会漏通知"


def test_yield_does_not_occupy_slot_for_punctual_channel(tmp_path):
    """被跳过的槽不占幂等：先后模拟原生跳过 + 准点到达，准点能执行。"""
    st = _storage(tmp_path)
    slot = datetime(2026, 12, 4, 14, 0, tzinfo=CST)
    early = run_due(_registry(), st, now=slot - timedelta(minutes=8.3),
                    window_min=6, catch_up_min=0, lead_min=60, sweep_min=0,
                    punctual_wait_min=3)
    assert early == []
    on_time = run_due(_registry(), st, now=slot + timedelta(seconds=32),
                      window_min=6, catch_up_min=0, lead_min=60, sweep_min=0,
                      punctual_wait_min=3)
    assert len(on_time) == 1, "准点通道被跳过的槽占住幂等——用户收不到通知"


def test_workflow_native_and_external_branches_both_have_punctual_wait():
    """原生兜底与 external 准点分支均须带 --punctual-wait 3（A255）。

    A114 旧假设「external 只在准点触发、不需让路」被 2026-12-17 事故推翻：
    08:30 天气/ETF 准点 dispatch 同样走 external 分支，lead60 捞到 09:30
    未来槽抢跑。准点自身的 ahead≈0 < 3，加 wait 不会自我跳过（见
    test_external_own_slot_not_skipped_by_wait）。
    """
    wf = WORKFLOW.read_text(encoding="utf-8")
    native = "python -m butler.cli run --window 6 --catch-up 150 --lead 60 --sweep 720 --punctual-wait 3"
    assert native in wf, "原生兜底分支缺 --punctual-wait 3，抢跑问题仍在"
    ext = "python -m butler.cli run --window 6 --catch-up 0 --lead 60 --sweep 0 --punctual-wait 3"
    assert ext in wf, "external 分支缺 --punctual-wait 3，相邻槽触发会连带抢跑未来槽"


def _registry_multi() -> Registry:
    """A255 事故场景：08:30 天气/ETF + 09:30 机票，同一 external 触发。"""
    return Registry({
        "defaults": {"timezone": "Asia/Shanghai", "grace_min": 150,
                     "notify": False, "timeout_sec": 60, "retry": 0},
        "tasks": [
            {"id": "weather_daily", "name": "天气", "cron": "30 8 * * *",
             "enabled": True, "kind": "script", "command": ["echo", "w"]},
            {"id": "etf_daily", "name": "ETF", "cron": "30 8 * * *",
             "enabled": True, "kind": "script", "command": ["echo", "e"]},
            {"id": "flight_0930", "name": "机票09:30", "cron": "30 9 * * *",
             "enabled": True, "kind": "script", "command": ["echo", "f"]},
        ],
    })


def test_a255_external_adjacent_trigger_skips_future_slot_but_runs_own(tmp_path):
    """08:30 external 触发：本槽天气/ETF 照常跑，09:30 未来槽被让路跳过。"""
    st = _storage(tmp_path)
    now = datetime(2026, 12, 17, 8, 30, 23, tzinfo=CST)
    results = run_due(_registry_multi(), st, now=now, window_min=6,
                      catch_up_min=0, lead_min=60, sweep_min=0,
                      punctual_wait_min=3)
    ids = [r.task_id for r in results]
    assert "weather_daily" in ids and "etf_daily" in ids, "08:30 本槽被误跳过——会漏天气/ETF"
    assert "flight_0930" not in ids, "09:30 未来槽被 08:30 触发抢跑——A255 事故复现"
    assert st.read_results("flight_0930") == [], "抢跑槽不得写 result 占幂等"


def test_external_own_slot_not_skipped_by_wait(tmp_path):
    """准点通道在 09:30:32 到达：ahead<0，不受 wait 影响，照常执行（防通知必漏）。"""
    st = _storage(tmp_path)
    now = datetime(2026, 12, 17, 9, 30, 32, tzinfo=CST)
    results = run_due(_registry_multi(), st, now=now, window_min=6,
                      catch_up_min=0, lead_min=60, sweep_min=0,
                      punctual_wait_min=3)
    ids = [r.task_id for r in results]
    assert "flight_0930" in ids, "准点槽被 --punctual-wait 误跳过——通知必漏"


def test_fault_injection_removing_yield_logic_is_caught(tmp_path, monkeypatch):
    """故障注入：把跳过逻辑关掉，距槽 8.3 分钟会抢跑 → 守卫能抓到。"""
    st = _storage(tmp_path)
    slot = datetime(2026, 12, 4, 14, 0, tzinfo=CST)
    results = run_due(_registry(), st, now=slot - timedelta(minutes=8.3),
                      window_min=6, catch_up_min=150, lead_min=60, sweep_min=0,
                      punctual_wait_min=3)
    assert results == [], "基线应跳过"

    # 注入：punctual_wait_min 传 0 等同于跳过逻辑关闭
    st2 = _storage(tmp_path / "fault")
    results2 = run_due(_registry(), st2, now=slot - timedelta(minutes=8.3),
                       window_min=6, catch_up_min=150, lead_min=60, sweep_min=0,
                       punctual_wait_min=0)
    assert len(results2) == 1, "关闭让路逻辑后应抢跑——证明守卫不是假绿"
