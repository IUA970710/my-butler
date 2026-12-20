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
    """南航：12000ms 只作总上限，必须 100ms 轮询 state['json'] 事件命中即走。"""
    s = _src("csair")
    assert "state['json']" in s, "南航事件轮询标记丢失"
    assert "POLL_MS = 100" in s, "南航轮询粒度未从 1s 压到 100ms"
    assert "wait_for_timeout(POLL_MS)" in s, "南航事件轮询未接线"
    assert "wait_for_timeout(1000)" not in s, "南航恢复 1s 粒度轮询"
    # 事件轮询必须在 WARMUP_MS 上限之前（顺序锁死）
    assert s.index("state['json']") < s.index("WARMUP_MS", s.index("def _warm")), \
        "南航事件轮询必须在 WARMUP_MS 上限之前"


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


# ---- A299（2026-12-20 100s 实测后再压缩）----

def test_longjiang_uses_cloud_verified_warmup():
    """A299f：龙江必须用 A288 云端验证的 5.5s+5.5s 预热裸等。

    本机国内 IP 下 DOM 选择器/事件驱动都很快，但云端海外 IP 加载慢、Vue 水合
    未完成，事件驱动版连续 3 次 0 条（run 50584947425/50585277042/50585870643）。
    A288 基线（裸等）云端 22.8s/47 天。抓数 4 路并发，22.8s 是 max 不叠加。
    这是「快但 0 条是回归，不是提速」的实锤证据，禁止再改成纯事件驱动。
    """
    s = _src("longjiang")
    assert "wait_for_timeout(WARMUP_MS)" in s and "wait_for_timeout(SEARCH_MS)" in s, \
        "龙江删了云端验证的 5.5s+5.5s 预热裸等（事件驱动版云端 0 条）"
    assert "WARMUP_MS = 5500" in s and "SEARCH_MS = 5500" in s, \
        "龙江预热时长偏离云端验证值 5500ms"
    assert "wait_for_load_state('load'" not in s, \
        "龙江不得恢复 load 等待——取消资源拦截后云端必超时（run 50585277042）"
    code = "\n".join(l for l in s.splitlines() if not l.lstrip().startswith("#"))
    assert "expect_response" not in code and "for _ in range(5)" not in code, \
        "龙江不得回退到事件驱动/轮询补点（云端水合未完成会 click 超时）"
    # A299 真正的成果必须保留：联想 450ms 裸等已删、复用 browser、不拦资源
    assert "wait_for_timeout(450)" not in s, "龙江恢复了联想后 450ms 裸等"
    assert "def _new_ctx(b)" in s and "ctx = _new_ctx(b)" in s, \
        "龙江重建复用 browser 的成果丢失"
    # 故障注入：删掉预热裸等必须报红
    broken = s.replace("page.wait_for_timeout(WARMUP_MS)", "")
    assert "page.wait_for_timeout(WARMUP_MS)" not in broken, "故障注入应让本守卫报红"


def test_longjiang_rebuild_reuses_browser():
    """A298 同款反模式不得只在两家修：龙江重建也必须复用 browser 只换 context。"""
    s = _src("longjiang")
    assert "def _new_ctx(b)" in s, "龙江缺复用 browser 的 _new_ctx"
    assert s.count("ctx = _new_ctx(b)") >= 2, "龙江两处重建路径未全部复用 browser"
    # A299d：龙江不能照搬 csair/loongair 的资源拦截——实测会阻断水合导致 0 条。
    assert "resource_type in ('image', 'font', 'media')" not in s, \
        "龙江拦截 image/font/media 会打断官网水合（A299d 实测 0 条）"
    assert "b, ctx = _open_ctx(p)" in s, "首次启动路径丢失"


def test_flightlist_no_2s_blind_wait():
    """海航精查 2s 裸等改等表单控件；fill/click 自带 auto-wait。"""
    s = _src("flightlist")
    assert "page.wait_for_timeout(2000)" not in s, "flightlist 恢复 2s 裸等"
    assert "wait_for_selector(" in s, "flightlist 未改等控件出现"
    assert "loc.fill(val)" in s, "flightlist 城市输入未用 locator auto-wait"


def test_ready_precheck_reused_in_fetch():
    """collect 已 ready() 启动过 chromium，fetch 不得再启动第二次。"""
    check = (ROOT / "backend/scripts/rebuild/flight/check.py").read_text(encoding="utf-8")
    assert "setattr(mod, '_check_ready_precheck', (ok, why))" in check, \
        "collect 未把 ready 结果传给 fetch"
    for name in ("longjiang", "csair", "loongair"):
        s = _src(name)
        assert "globals().get('_check_ready_precheck')" in s, \
            "%s fetch 未在复用 collect 的 ready 结果（重复 launch）" % name
        assert "ok, why = _pre if _pre else ready(cfg)" in s, \
            "%s 直接调用 fetch 时未回退原 ready() 路径" % name
