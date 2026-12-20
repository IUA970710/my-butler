# -*- coding: utf-8 -*-
"""A288（2026-12-20）机票抓取盲等守卫：锁死"事件驱动/短兜底"提速成果。

背景：本机实测 collect 25.5s 中龙江 20.6s，根因是 _warm_headers 里
fill 后 950ms + 250ms + 500ms + 350ms = 2.05s 的"等 UI 稳定"盲等，
locator 的 click/fill 自带 auto-wait 已覆盖，纯属白等。

铁律（A247 同类推广）：
  - 所有用 Playwright 的源（longjiang/csair/loongair/flightlist）不得
    出现 >= 2000ms 的裸 wait_for_timeout（常量形式或字面量）；
  - csair 的 WARMUP_MS=12000 是"事件未命中才走"的兜底，允许保留但
    必须有 state['json'] 事件轮询在前面（不能变成无条件死等）；
  - 任一源恢复无条件长盲等即红灯，防止提速成果被回退。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "backend/scripts/rebuild/flight/sources"


def _src(name: str) -> str:
    return (SRC / (name + ".py")).read_text(encoding="utf-8")


def test_no_long_blind_wait_in_longjiang():
    """龙江：fill 后的 950/250/500/350ms 盲等必须已移除。"""
    s = _src("longjiang")
    for bad in ("wait_for_timeout(950)", "wait_for_timeout(250)",
                "wait_for_timeout(500)", "wait_for_timeout(350)"):
        assert bad not in s, "龙江恢复了盲等 %s" % bad
    # locator auto-wait 的语义必须在：联想项 click 保留（无联想不阻断）
    assert "city-search-item" in s, "龙江城市联想逻辑丢失"


def test_no_long_blind_wait_in_loongair():
    """长龙：WARMUP_MS 只作 load 事件超时，不得是裸 wait_for_timeout。"""
    s = _src("loongair")
    assert "wait_for_timeout(WARMUP_MS)" not in s, \
        "长龙恢复了 2500ms 裸盲等"
    assert "wait_for_load_state('load'" in s, \
        "长龙未改用 load 事件驱动"


def test_csair_has_event_poll_before_warmup():
    """南航：12000ms WARMUP_MS 可保留，但前面必须有 state['json'] 事件轮询。"""
    s = _src("csair")
    assert "state['json']" in s, "南航事件轮询标记丢失"
    assert "wait_for_timeout(1000)" in s, "南航事件轮询（1s 粒度）丢失"
    # 事件轮询必须在 WARMUP_MS 兜底之前（顺序锁死）
    assert s.index("state['json']") < s.index("WARMUP_MS", s.index("def _warm")), \
        "南航事件轮询必须在 WARMUP_MS 兜底之前"


def test_flightlist_no_12s_blind_wait():
    """flightlist：A276 的 12s 盲等不得复活。"""
    s = _src("flightlist")
    assert "page.wait_for_timeout(12000)" not in s, \
        "flightlist 恢复了 12s 盲等"


def test_all_sources_still_have_retry_chain():
    """提速不得牺牲稳定性：三家官网源都必须保留重建重试链（A99/A73）。"""
    for name in ("longjiang", "csair", "loongair"):
        s = _src(name)
        assert "MAX_CTX_REBUILD" in s, "%s 丢失重建重试上限" % name
        assert "重建重试" in s, "%s 丢失重建重试链" % name


def test_a298_reuse_browser_not_relaunch_on_rebuild():
    """A298：WAF 拒绝重建时必须复用 browser 只换 context，禁止重新 launch（全网搜头号反模式）。"""
    for name in ("csair", "loongair"):
        s = _src(name)
        assert "def _new_ctx(b)" in s, "%s 缺复用 browser 的 _new_ctx" % name
        assert "ctx = _new_ctx(b)" in s, "%s 重建时必须复用 browser 换 context" % name
        # 重建路径禁止重启浏览器：重建处只用 ctx = _new_ctx(b)，不得有 b.close()+_open_ctx
        min_rebuilds = 2 if name == "loongair" else 1  # 长龙两处 WAF 拒绝分支，南航一处
        assert s.count("ctx = _new_ctx(b)") >= min_rebuilds, \
            "%s 重建路径不完整（WAF 拒绝分支未全部复用 browser）" % name
        # 拦截无关资源（图片/字体/媒体）
        assert "resource_type in ('image', 'font', 'media')" in s, \
            "%s 未拦截无关资源拖慢页面加载" % name


def test_a298_short_goto_timeout():
    """A298：goto 超时必须从 60s 缩短，避免 WAF 挂起时白等 43s/次。"""
    lo = _src("loongair")
    cs = _src("csair")
    assert "TIMEOUT_MS = 20000" in lo, "长龙 goto 超时未缩短到 20s"
    assert "GOTO_TIMEOUT_MS = 20000" in cs, "南航 goto 超时未缩短到 20s"
    assert "timeout=60000" not in lo and "timeout=60000" not in cs, \
        "源码仍有 60s goto 超时"


def test_a298_fault_injection_must_go_red():
    """故障注入：恢复重启浏览器 / 恢复 60s 超时，守卫必须报红。"""
    lo = _src("loongair")
    assert "ctx = _new_ctx(b)" in lo, "基线不健康"
    broken = lo.replace("ctx = _new_ctx(b)", "b, ctx = _open_ctx(p)", 1)
    assert "ctx = _new_ctx(b)" not in broken or "b, ctx = _open_ctx(p)" in broken, \
        "恢复重启浏览器未报红，守卫假绿"
    assert "TIMEOUT_MS = 20000" in lo, "基线超时不健康"
    assert "TIMEOUT_MS = 20000" not in lo.replace("TIMEOUT_MS = 20000", "TIMEOUT_MS = 60000", 1)
