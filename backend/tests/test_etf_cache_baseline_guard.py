# -*- coding: utf-8 -*-
"""A102c 守卫：云端必须有 ETF 缓存基线，否则每次全新 checkout 从 2020 抓全量必超时。"""
from __future__ import annotations

import importlib.util
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "backend" / "scripts" / "rebuild" / "cache.baseline.tar.gz"
WF = ROOT / ".github" / "workflows" / "refresh-report.yml"
DAILY = ROOT / "backend" / "scripts" / "rebuild" / "daily_update.py"


def test_baseline_exists_and_is_lightweight():
    assert BASELINE.exists(), "缺 ETF 缓存基线，云端每次都会全量抓数超时（A102c）"
    assert BASELINE.stat().st_size < 6_000_000, "基线过大，会把仓库拖垮"


def test_baseline_has_filtered_margin_not_full_95mb():
    """两融也必须入基线（否则云端从零抓 1675 天必超时），但只留重建需要的代码。"""
    with tarfile.open(BASELINE, "r:gz") as t:
        members = {Path(m.name).name: m for m in t.getmembers()}
        names = sorted(members)
        for required in ("tx_510300.json", "shares_sse.json", "shares_szse.json",
                         "constituents.json", "sohu_hs300.json",
                         "margin_sse.json", "margin_szse.json"):
            assert required in names, "基线欠缺 %s，云端仍需全量抓" % required
        for market in ("sse", "szse"):
            raw = t.extractfile(members["margin_%s.json" % market]).read()
            assert len(raw) < 8_000_000, "两融基线未做代码过滤，仍会把仓库拖垮"
            data = __import__("json").loads(raw)
            assert len(data) > 1500, "两融基线天数不足，历史图会缺数据"
            sample = next(iter(data.values()))
            assert len(sample["code"]) < 600, "两融未按目标代码过滤"


def test_workflow_restores_baseline_before_etf_refresh():
    wf = WF.read_text(encoding="utf-8")
    assert "cache.baseline.tar.gz" in wf, "workflow 没有恢复缓存基线"
    restore_at = wf.find("tar -xzf")
    refresh_at = wf.find("python daily_update.py --force")
    assert 0 <= restore_at < refresh_at, "基线必须在 ETF 重建之前恢复"


def test_timeout_keeps_partial_stage_logs():
    """行为断言：超时也要把子进程已输出的 stage 日志打出来，否则无法定位卡点。"""
    spec = importlib.util.spec_from_file_location("daily_update_guard", DAILY)
    du = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(du)

    logged = []
    du.log = lambda msg: logged.append(msg)

    class _FakeProc:
        returncode = -9

        def __init__(self):
            self.calls = 0

        def communicate(self, timeout=None):
            self.calls += 1
            if self.calls == 1:
                raise subprocess.TimeoutExpired("fetch_all.py", timeout)
            return "[shares] sse todo 3\n[margin] ignored\n", None

        def kill(self):
            return None

    real_popen = du.subprocess.Popen
    du.subprocess.Popen = lambda *a, **kw: _FakeProc()
    try:
        assert du.run("fetch_all.py", "quotes", timeout_sec=1) == -2
    finally:
        du.subprocess.Popen = real_popen

    joined = "\n".join(logged)
    assert "[shares] sse todo 3" in joined, "超时后子进程日志被吞，无法定位卡在哪个 stage"
    assert "超时(1s)" in joined, "超时原因没有记录"
