# -*- coding: utf-8 -*-
"""A99 守卫（2026-12-02 用户拍板"三家同步加防护"）：

事故：A73（12-01）只给南航加 405 会话重建，龙江/春秋同一抓取框架没同步；
12-02 龙江官网返回 HTTP 400 整源降级、66 天窗口零报价。用户定性"低级错误、按点修没按类修"。

本守卫锁四条回归（行为断言为主、零网络）：
  1. 三家 fetch 源码都引用 resilience（杜绝再出现"一家有防护两家裸奔"）；
  2. 共享判定 is_transient_http_failure 对 400/403/405/429/非JSON 为真，
     对 200+JSON/404/500 为假（不过度重建）；
  3. 三家导入 resilience 兼容包上下文与顶层 sys.path 两种加载；
  4. 上限耗尽 note 留 "HTTP" 字样（降级横幅必须亮，用户拍板）。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "backend" / "scripts" / "rebuild" / "flight" / "sources"


def _import_resilience():
    sys.path.insert(0, str(SOURCES))
    import resilience
    return resilience


def _src(name: str) -> str:
    return (SOURCES / (name + ".py")).read_text(encoding="utf-8")


AIRCRAFT = ("csair", "longjiang", "spring", "hainan", "loongair")


def test_all_three_airlines_wire_shared_resilience():
    """五家官网 fetch 都必须接入 resilience——A99 核心契约（2026-12-16 扩至五家）。"""
    for name in AIRCRAFT:
        src = _src(name)
        assert "resilience" in src, "%s 未接入共享韧性模块（A99 低级错误会复发）" % name
        assert ("is_transient_http_failure" in src
                or "resilience." in src), "%s 未用共享判定" % name


def test_transient_classifier_covers_a99_400_and_waf():
    r = _import_resilience()
    for code in (400, 403, 405, 429):
        assert r.is_transient_http_failure(code, '{"e":1}'), \
            "HTTP %d 应判为临时拒绝（A99 龙江 400 事故）" % code
    assert r.is_transient_http_failure(200, "<html>WAF拦截</html>"), \
        "2xx 非 JSON（拦截页）应判为临时拒绝"
    assert not r.is_transient_http_failure(200, '{"ok":1}'), \
        "2xx 正常 JSON 不应重建"
    assert not r.is_transient_http_failure(404, "") and \
        not r.is_transient_http_failure(500, ""), \
        "非会话类 4xx/5xx 不应无意义重建"


def test_rebuild_cap_unified_at_two():
    r = _import_resilience()
    assert r.MAX_CTX_REBUILD == 2, "三家重建上限必须统一（与 A73 南航一致）"


def test_exhausted_note_keeps_http_for_banner():
    r = _import_resilience()
    note = r.exhausted_note("龙江", "2026-12-03", 400, 2)
    assert "HTTP 400" in note and "龙江" in note, \
        "上限耗尽必须留 HTTP 字样让降级横幅亮起（用户拍板必须提示）"


def test_three_modules_import_resilience_in_both_contexts():
    """顶层 sys.path 导入（守卫用法）下三家都能加载 resilience。"""
    sys.path.insert(0, str(SOURCES))
    for name in AIRCRAFT:
        mod = __import__(name)
        assert hasattr(mod, "fetch"), "%s 顶层导入失败" % name
    # 包上下文（check.py 用法）
    flight = str(SOURCES.parent)
    sys.path.insert(0, flight)
    import sources
    mods = sources.load_all()
    names = {getattr(m, "NAME", "") for m in mods}
    assert {"csair", "longjiang", "spring", "hainan", "loongair"} <= names, \
        "包上下文加载五家失败：%s" % names


def test_longjiang_rebuilds_context_not_reuse_headers():
    """龙江必须重建整套 context（清 cookie+重捕获动态头），不是复用旧 headers。"""
    src = _src("longjiang")
    assert "_open_ctx" in src, "龙江缺 _open_ctx（重建上下文）"
    assert "b.close()" in src and "b, ctx = _open_ctx(p)" in src, \
        "龙江重建时未关闭旧 browser 并新建 context"


def test_spring_retries_with_fresh_session_no_false_http_on_recovery():
    """春秋无浏览器会话，重建退化为换 session+UA 重试；恢复 note 不带 HTTP。"""
    src = _src("spring")
    assert "MAX_CTX_REBUILD" in src and "for attempt in range" in src, \
        "春秋缺有限重试循环"
    assert "User-Agent" in src and "hdrs" in src, \
        "春秋重试应换新 UA/session"
    assert "重试 %d 次后恢复" in src, \
        "恢复路径必须留成功 note（不带 HTTP 字样，避免误报降级）"


def test_longjiang_400_then_200_recovers_without_http_note():
    """行为断言：龙江首次 HTTP 400 → 重建 → 第二次 200，应恢复报价且 note 无 HTTP。"""
    import json as _json
    import types as _types
    sys.path.insert(0, str(SOURCES))
    import longjiang
    # 记录并隔离 playwright mock——本测试后必须恢复，否则污染 test_modal_guard
    # 等真实渲染守卫（它们依赖真正的 playwright.Browser.new_page）。
    saved = {k: sys.modules.get(k) for k in ("playwright", "playwright.sync_api")}
    saved_warm = longjiang._warm_headers
    calls = {"n": 0}

    class Resp:
        def __init__(self, status, obj):
            self.status = status
            self._obj = obj
        def text(self):
            return _json.dumps(self._obj)
        def json(self):
            return self._obj

    class Req:
        def get(self, *a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                return Resp(400, {"error": "no dynamic headers"})
            return Resp(200, {"flightCachePrices": [
                {"date": "2026-12-20", "price": "800"}]})

    class Page:
        def __getattr__(self, name):
            return lambda *a, **k: None
    class Ctx:
        request = Req()
        def new_page(self):
            return Page()
    class Browser:
        def new_context(self, **k):
            return Ctx()
        def close(self):
            pass
    class PW:
        chromium = _types.SimpleNamespace(launch=lambda *a, **k: Browser())
    class CM:
        def __enter__(self):
            return PW()
        def __exit__(self, *a):
            pass

    fake = _types.ModuleType("playwright.sync_api")
    fake.sync_playwright = lambda: CM()
    sys.modules["playwright"] = _types.ModuleType("playwright")
    sys.modules["playwright.sync_api"] = fake
    longjiang._warm_headers = lambda ctx, f, t, d: {"x": "fake"}
    cfg = {"sources": {"longjiang": {"enabled": True}},
           "route": {"from": "SZX", "to": "HRB"}}
    try:
        offers, note = longjiang.fetch(cfg, ["2026-12-20"])
    finally:
        # 恢复真实模块与原始函数，杜绝跨测试污染
        longjiang._warm_headers = saved_warm
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    assert calls["n"] == 2, "首次 400 应触发重建重试"
    assert len(offers) == 1, "重建后应恢复报价"
    assert "HTTP 400" not in note, "恢复成功不应留 HTTP 字样（否则横幅误亮）"


def test_hainan_and_loongair_wire_shared_resilience_and_rebuild():
    """A251（2026-12-16 五家扩展）守卫：新增两家必须同层接入，不得只接不做。

    - 海航（requests 直连）：400/403/429/非 JSON 判为临时拒绝，换会话重试上限统一。
    - 长龙（Playwright 过 WAF）：必须重建整套 context（清 cookie），不得复用旧会话。
    """
    for name in ("hainan", "loongair"):
        src = _src(name)
        assert "resilience" in src, "%s 未接入共享韧性模块" % name
        assert "MAX_CTX_REBUILD" in src, "%s 未使用统一重试上限" % name
        assert "exhausted_note" in src, "%s 耗尽路径未留 HTTP 字样（横幅不会亮）" % name
    lj = _src("loongair")
    assert "_open_ctx" in lj and "b.close()" in lj and "b, ctx = _open_ctx(p)" in lj, \
        "长龙重建时未关闭旧 browser 并新建 context"
    hn = _src("hainan")
    assert "is_transient_http_failure" in hn and "for attempt in range" in hn, \
        "海航缺有限重试循环"
    # 价格口径：两家都不得自己加 190（统一由 pricing 层加）
    for name, code in (("hainan", "HU"), ("loongair", "GJ")):
        src = _src(name)
        assert "'airline': '%s'" % code in src, "%s 未标航司码 %s" % (name, code)
        code_lines = [ln for ln in src.splitlines() if not ln.strip().startswith('#')]
        assert not any("'price': price +" in ln or "'price': price*" in ln
                       for ln in code_lines), "%s 不得自己加 190" % name


def test_hainan_403_then_200_recovers_without_http_note():
    """行为断言：海航首次 HTTP 403 → 换会话重试 → 第二次 200，恢复且 note 无 HTTP。"""
    import types as _types
    sys.path.insert(0, str(SOURCES))
    import hainan
    calls = {"n": 0}

    class Resp:
        def __init__(self, status, text):
            self.status_code = status
            self.text = text

        def json(self):
            import json as _json
            return _json.loads(self.text)

    def fake_post(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            return Resp(403, "<html>forbidden</html>")
        return Resp(200, '{"LowPriceFlights": [{"DateValue": "2026-12-20", '
                         '"Price": "800.0", "Discount": "2.3"}]}')

    orig = hainan.requests.post
    hainan.requests.post = fake_post
    cfg = {"sources": {"hainan": {"enabled": True}},
           "route": {"from": "SZX", "to": "HRB"}}
    try:
        offers, note = hainan.fetch(cfg, ["2026-12-20"])
    finally:
        hainan.requests.post = orig
    assert calls["n"] == 2, "首次 403 应触发换会话重试"
    assert len(offers) == 1 and offers[0]["airline"] == "HU" and offers[0]["price"] == 800.0
    assert "HTTP 403" not in note, "恢复成功不应留 HTTP 字样（否则横幅误亮）"
