# -*- coding: utf-8 -*-
"""A378（2027-01-01）：跨半年边界深交所份额增量补抓守卫。

事故：1 月 1 日 cur_half 切到 20270101，上一半年段（含 12-30/12-31）被当历史跳过；
新半年段当天休市为空；且基线段键停在 20261202，导致 fallback 拉 184 天半年整段
被深交所拒为空表 → 深份额停在 12-01 → F14 拒绝重建，ETF 卡在 12-30。

本守卫锁定修复契约：当前/上一半年一律按最近 15 天增量抓并合并旧值；
F14 覆盖门禁本身不许放宽。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
FETCH = ROOT / "backend" / "scripts" / "rebuild" / "fetch_all.py"


def _load_fetch():
    spec = importlib.util.spec_from_file_location("etf_fetch_halfyear", FETCH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_previous_half_refreshes_recent_window_and_merges(monkeypatch):
    f = _load_fetch()
    monkeypatch.setattr(f, "END", "20270101")
    monkeypatch.setattr(f, "trading_dates", lambda: [])
    monkeypatch.setattr(f, "time", type("T", (), {"sleep": staticmethod(lambda _: None)})())
    saved = {}
    cache = {
        "shares_sse.json": {},
        "shares_szse.json": {"20260701_20261202": {"20261201": {"159919": 100.0}}},
    }
    monkeypatch.setattr(f, "load", lambda name: cache.get(name))
    monkeypatch.setattr(f, "save", lambda name, val: saved.__setitem__(name, val))
    calls = []

    def fake_szse(start_date, end_date, symbol="ETF"):
        calls.append((start_date, end_date, symbol))
        if start_date != "20260701":  # 半年整段超窗口会返空，拒绝复现
            return pd.DataFrame([
                {"日期": "2026-12-31", "基金代码": "159919", "基金份额": 123.0},
                {"日期": "2026-12-31", "基金代码": "159915", "基金份额": 456.0},
            ])
        return pd.DataFrame()

    monkeypatch.setattr(f.ak, "fund_scale_daily_szse", fake_szse)
    f.stage_shares()

    # 上一半年段必须按最近 15 天增量抓，绝不放宽为半年整段
    prev = [c for c in calls if c[1] == "20261231"]
    assert prev, "跨年时上一半年段被跳过，深份额无法更新"
    assert all(c[0] >= "20261217" for c in prev), "深交所份额查询窗口超 15 天，会被接口拒为空表"
    rec = saved["shares_szse.json"]["20260701_20261231"]
    assert rec["20261231"]["159919"] == 123.0
    assert rec["20261231"]["159915"] == 456.0
    assert cache["shares_szse.json"]["20260701_20261202"]["20261201"]["159919"] == 100.0


def test_empty_szse_retry_keeps_old_cache(monkeypatch):
    f = _load_fetch()
    monkeypatch.setattr(f, "END", "20270101")
    monkeypatch.setattr(f, "trading_dates", lambda: [])
    monkeypatch.setattr(f, "time", type("T", (), {"sleep": staticmethod(lambda _: None)})())
    saved = {}
    old = {"20260701_20261202": {"20261201": {"159919": 100.0}}}
    monkeypatch.setattr(f, "load", lambda name: {} if name == "shares_sse.json" else old)
    monkeypatch.setattr(f, "save", lambda name, val: saved.__setitem__(name, val))
    calls = []
    monkeypatch.setattr(f.ak, "fund_scale_daily_szse",
                        lambda *a, **kw: (calls.append(kw["start_date"]), pd.DataFrame())[1])
    f.stage_shares()
    assert sum(1 for s in calls if s.startswith("202612")) == 3, "深交所瞬时空表必须有界重试 3 次"
    assert saved["shares_szse.json"]["20260701_20261202"] == old["20260701_20261202"]


def test_f14_gap_guard_not_weakened():
    du_path = ROOT / "backend" / "scripts" / "rebuild" / "daily_update.py"
    spec = importlib.util.spec_from_file_location("etf_daily_guard_halfyear", du_path)
    du = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(du)
    assert not du.shares_coverage_ok("2026-12-31", "2026-12-31", "2026-12-01"), \
        "F14 不得放宽：深份额停在 12-01 必须拒绝重建"
    assert du.shares_coverage_ok("2026-12-31", "2026-12-31", "2026-12-31")
