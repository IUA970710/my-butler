# -*- coding: utf-8 -*-
"""A102b 行为守卫：云端 ETF 抓数必须有界并发，不能串行累加超时（A102 断更根因）。

用假 urlopen 让每个请求占用 0.12s，观测同时在途请求数：
串行实现 max_active==1 会红；并发实现 max_active>=2 才绿。
"""
from __future__ import annotations

import importlib.util
import json
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "backend" / "scripts" / "rebuild" / "fetch_all.py"
# 集合阶段抓真 sleep：其它守卫可能全局替换 time.sleep，运行时再取会拿到假函数。
_REAL_SLEEP = time.sleep


def _load():
    spec = importlib.util.spec_from_file_location("fetch_all_parallel_guard", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Resp:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return b'{"data":{}}'


def test_quotes_stage_uses_bounded_parallelism():
    fa = _load()
    state = {"active": 0, "max": 0, "urls": []}
    lock = threading.Lock()

    def fake_urlopen(url, timeout=None):
        with lock:
            state["active"] += 1
            state["max"] = max(state["max"], state["active"])
            state["urls"].append(url)
        try:
            _REAL_SLEEP(0.12)
            return _Resp()
        finally:
            with lock:
                state["active"] -= 1

    def fake_load(name):
        if name.startswith("sohu_"):
            return [["2026-12-02", 1, 2, 3, 4, 5, 6]]  # 指数缓存已最新，跳过网络
        return {"qfq": [["2020-01-02", 1]], "raw": []}  # 起点覆盖、日期旧 -> 走增量

    real_open, real_load, real_save = fa.urllib.request.urlopen, fa.load, fa.save
    fa.urllib.request.urlopen = fake_urlopen
    fa.load = fake_load
    fa.save = lambda name, obj: None
    try:
        fa.stage_quotes()
    finally:
        fa.urllib.request.urlopen, fa.load, fa.save = real_open, real_load, real_save

    # 2026-12-08：指数源扩到 11 个（hs300/sse50/chinext 三组），断言不能写死个数。
    # 语义仍是「每个 ALL_CODES 至少请求一次」且无漏源——数量 >= 代码数，且覆盖全部代码。
    # param=sz159915 / sh510300 —— 去市场前缀（2 字母）后才是代码本身。
    codes_queried = set()
    for u in state["urls"]:
        if "param=" not in u:
            continue
        token = u.split("param=")[1].split(",")[0]
        code = token[2:] if token[:2] in ("sh", "sz") else token
        codes_queried.add(code)
    missing = set(fa.ALL_CODES) - codes_queried
    assert not missing, "有 ETF 没被抓到——漏源会让看板缺数据：%s" % sorted(missing)
    assert len(state["urls"]) >= len(fa.ALL_CODES), \
        "请求数少于代码数：%d/%d" % (len(state["urls"]), len(fa.ALL_CODES))
    assert state["max"] >= 2, \
        "请求仍是串行的：max_active=%d，云端累加超时会让 ETF 断更（A102）" % state["max"]


def test_script_keeps_bounded_workers_not_unbounded():
    """并发必须有上限：无限并发会打死交易所接口。"""
    src = SCRIPT.read_text(encoding="utf-8")
    assert "ThreadPoolExecutor(max_workers=6)" in src, "ETF 行情并发上限丢失"
    assert "ThreadPoolExecutor(max_workers=3)" in src, "成分股并发上限丢失"
    for loop in ("for code in ALL_CODES:", "for key, (code, tcode) in INDEX.items():"):
        assert loop not in src, "仍有串行抓数循环：%s" % loop
