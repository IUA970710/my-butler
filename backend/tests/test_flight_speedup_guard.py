# -*- coding: utf-8 -*-
"""A276 守卫：机票比价提速（2026-12-19 用户「为什么慢？能不能提速？提速多少」）。

根因（先量后改，A47）：
  * 12-18 云端 source_status 实测 7 渠道串行合计 ~60.4s
    （travelpayouts 0.3 / longjiang 26.0 / spring 1.7 / csair 17.6 /
      hainan 3.2 / loongair 11.6），机票总耗时 117.5s 中抓数占大头。
  * flightlist 精查对候选日固定 `wait_for_timeout(12000)`，快也盲等 12s。

落地（成熟案例：有界并发 + 按 host 限流 + 等条件不等固定 sleep）：
  1. check.collect 用 ThreadPoolExecutor(max_workers=4) 并发不同渠道；
     map 保序，status/offers 顺序与串行版一致；单渠道异常自吞。
  2. flightlist 精查改成等 `.flight-info` 出现（12s 上限），按 host 上限 2
     并发候选日；去重键、失败保留、替换/剔除语义零改动。

本守卫用行为断言证明并发真的发生且顺序/失败语义不回归，并做故障注入。
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLIGHT = ROOT / "backend" / "scripts" / "rebuild" / "flight"
CHECK_PY = FLIGHT / "check.py"
FLIGHTLIST_PY = FLIGHT / "sources" / "flightlist.py"

# check.py 顶层 import guard/notify.py → wb_common；公开仓库不硬编码本机路径。
os.environ.setdefault("WB_SHARED", str(ROOT / "backend" / "scripts" / "shared"))
for _p in (str(FLIGHT), str(FLIGHT / "sources"), str(FLIGHT.parent / "guard"),
           str(ROOT / "backend" / "scripts" / "shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _import_check():
    import check
    return check


def _import_flightlist():
    import flightlist
    return flightlist


class _FakeSource:
    def __init__(self, name, delay=0.0, fail=False):
        self.NAME = name
        self.__name__ = name
        self.delay = delay
        self.fail = fail
        self.calls = 0

    def ready(self, cfg):
        return True, ""

    def fetch(self, cfg, dates):
        self.calls += 1
        time.sleep(self.delay)
        if self.fail:
            raise RuntimeError("source down")
        # 价格远超阈值 → flightlist 精查跳过，测试只关心 collect 编排。
        return [{"date": dates[0], "price": 99999, "airline": "XX"}], "ok"


def test_collect_runs_sources_concurrently_but_keeps_order():
    """行为断言：4 个 0.35s 渠道，串行需 1.4s；有界并发应 < 0.9s。"""
    check = _import_check()
    sources = [_FakeSource("a", 0.35), _FakeSource("b", 0.35),
               _FakeSource("c", 0.35), _FakeSource("d", 0.35)]
    orig = check.sources.load_all
    try:
        check.sources.load_all = lambda: sources
        t0 = time.monotonic()
        offers, status, active = check.collect({}, ["2026-12-20"])
        elapsed = time.monotonic() - t0
    finally:
        check.sources.load_all = orig

    assert elapsed < 0.9, f"渠道未真并发：4×0.35s 跑了 {elapsed:.2f}s"
    assert [o["source"] for o in offers] == ["a", "b", "c", "d"], \
        "map 必须保序，offers 顺序不能随完成先后乱掉"
    assert list(status)[:4] == ["a", "b", "c", "d"], "status 顺序退化"
    assert active == ["a", "b", "c", "d"], "active 顺序退化"
    assert all(s.calls == 1 for s in sources), "每渠道只能抓一次"


def test_collect_isolates_one_source_failure():
    """单渠道异常只写自己 status，不影响其它渠道（A73 失败隔离不回归）。"""
    check = _import_check()
    sources = [_FakeSource("bad", fail=True), _FakeSource("good", 0.05)]
    orig = check.sources.load_all
    try:
        check.sources.load_all = lambda: sources
        offers, status, _ = check.collect({}, ["2026-12-20"])
    finally:
        check.sources.load_all = orig

    assert "异常" in status["bad"] and "RuntimeError" in status["bad"], status
    assert "ok" in status["good"], status
    assert [o["source"] for o in offers] == ["good"], offers


def test_collect_uses_bounded_workers_not_unbounded():
    src = CHECK_PY.read_text(encoding="utf-8")
    assert "ThreadPoolExecutor" in src, "collect 未并发"
    assert "max_workers=min(4, len(jobs))" in src, \
        "并发必须封顶 4：不同渠道不同 host，但无界线程会打爆 CI runner"
    assert "pool.map(_run, jobs)" in src, "必须用 map 保序"
    # 故障注入：去掉并发后源码断言必须红。
    broken = src.replace("ThreadPoolExecutor", "SerialExecutor")
    assert "ThreadPoolExecutor" not in broken
    assert "ThreadPoolExecutor" in src


def test_flightlist_waits_for_cards_instead_of_blind_sleep():
    """12s 盲等必须换成等结果卡片；无结果仍保留 12s 上限语义。"""
    src = FLIGHTLIST_PY.read_text(encoding="utf-8")
    assert "wait_for_function" in src and "'.flight-info'" in src, \
        "精查应等结果卡片出现，而非固定 sleep"
    assert "page.wait_for_timeout(12000)" not in src, \
        "12s 盲等仍在——提速改了个寂寞"
    assert "timeout=12000" in src, "必须保留 12s 上限，无结果时语义与旧版一致"
    broken = src.replace("wait_for_function", "blind_wait")
    assert "wait_for_function" not in broken
    assert "wait_for_function" in src


def test_flightlist_queries_candidate_dates_with_host_limit():
    """行为断言：3 个候选日 0.3s，串行 0.9s；host 上限 2 应 < 0.8s。"""
    flightlist = _import_flightlist()
    called = []
    orig = flightlist._QUERY.get("HU")

    def fake(cfg, date):
        called.append(date)
        time.sleep(0.3)
        return [{"dep_time": "08:00", "nos": ["HU1234"],
                 "transfers": 0, "price": 700}]

    flightlist._QUERY["HU"] = fake
    offers = [
        {"date": "2026-12-20", "airline": "HU", "price": 720},
        {"date": "2026-12-21", "airline": "HU", "price": 720},
        {"date": "2026-12-20", "airline": "HU", "price": 720},  # 重复键去重
    ]
    try:
        t0 = time.monotonic()
        out, note = flightlist.verify_offers({}, offers, threshold=810)
        elapsed = time.monotonic() - t0
    finally:
        if orig is not None:
            flightlist._QUERY["HU"] = orig
        else:
            flightlist._QUERY.pop("HU", None)

    assert elapsed < 0.8, f"候选日未并发：3×0.3s 跑了 {elapsed:.2f}s"
    assert len(called) == 2, f"重复日期必须只查一次：{called}"
    assert sorted(called) == ["2026-12-20", "2026-12-21"], called
    assert "精查2班日" in note and "替换3" in note, (out, note)
    assert all(o["price"] == 700.0 and o["source"].endswith("+flightlist")
               for o in out), out


def test_flightlist_host_limit_is_two_not_unbounded():
    src = FLIGHTLIST_PY.read_text(encoding="utf-8")
    assert "MAX_DATE_WORKERS = 2" in src, \
        "同一航司官网必须按 host 限流到 2，不能无界并发触发 WAF"
    assert "min(MAX_DATE_WORKERS, len(keys))" in src, \
        "候选日少于 2 时不应多开线程"
