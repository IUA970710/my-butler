# -*- coding: utf-8 -*-
"""A332 冷启动首次点「查看详情」白屏卡顿根治守卫（对象×层级×路径×边界 + 故障注入）。

事故背景（2026-12-24 用户反馈「点首页的查看详情直接卡住了，进机票页这里，消失了，卡了很久」、
「只有第一次卡，后面就是好的了」「后面上部还有一行红色小字」）：
  1. MainActivity 的 incomingNotice effect 在 showResults=false（Pager 未 attach）时调用
     resultsPagerState.requestScrollToPage(3)，attach 时从天气页跨页滚动，与
     userScrollEnabled 动态切换竞态，首次进入结果页内容组合不出来；
  2. ReportPage 首帧后 delay(0L) 一次性并发 loadUrl 4 份大 HTML（ETF 466KB + 两份机票 247KB），
     触发 Chromium tile memory limits exceeded，首屏长时间白屏；
  3. CloudData.cachedReportUri(degraded=true) 给 URI 加 -d${metaEpoch()} 后缀，
     云端超时降级时对同一份本地缓存 HTML 反复 loadUrl，与首屏渲染竞争。

本守卫从真实源码解析三处契约，用纯函数状态机跑全矩阵，并做故障注入锁旧实现必红。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
MAIN = _app_src_mod.activity_all()
RESULTS = (ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensResults.kt").read_text(encoding="utf-8")
POOL = (ROOT / "app/app/src/main/java/com/example/butler/ui/WebViewPool.kt").read_text(encoding="utf-8")
CLOUD = (ROOT / "app/app/src/main/java/com/example/butler/data/CloudData.kt").read_text(encoding="utf-8")


def notice_effect_segment(main: str = MAIN) -> str:
    # A379：直达跳转守卫解析 AppRootController.handleIncomingNotice。
    start = main.index("fun handleIncomingNotice()")
    return main[start:main.index("fun maybeShowPushGuide()", start)]


def parse_first_entry_guard(main: str = MAIN) -> str:
    """解析 incomingNotice effect 中 requestScrollToPage 的守卫条件。"""
    seg = notice_effect_segment(main)
    m = re.search(r"if\s*\(([^)]*)\)\s*requestResultsPage\(", seg)
    return m.group(1).strip() if m else ""


def parse_preload_call(results: str = RESULTS) -> tuple:
    """解析 ReportPage 预热延迟与串行间隔。"""
    m = re.search(r"delay\((\d+)L\)\s*\n\s*pool\.preloadSerial\((.*?)\)\s*\n", results, re.S)
    assert m, "ReportPage 必须走 WebViewPool.preloadSerial 串行预热"
    interval = re.search(r"intervalMs\s*=\s*(\d+)L", m.group(2))
    return int(m.group(1)), int(interval.group(1)) if interval else 300


def degraded_branch(cloud: str) -> str:
    """取 cachedReportUri 中 if (degraded) 分支体（括号配对，不受注释影响）。"""
    start = cloud.index("if (degraded) {", cloud.index("fun cachedReportUri("))
    open_at = start + cloud[start:].index("{")
    depth, i = 0, open_at
    while i < len(cloud):
        if cloud[i] == "{":
            depth += 1
        elif cloud[i] == "}":
            depth -= 1
            if depth == 0:
                return cloud[open_at + 1:i]
        i += 1
    raise AssertionError("degraded 分支未闭合")


def degrade_uri_stable(cloud: str = CLOUD) -> bool:
    """降级 URI 必须与缓存 URI 一致（不得带 epoch 后缀触发重复 loadUrl）。"""
    deg = degraded_branch(cloud)
    returns = re.findall(r"return\s+reportFileUri\(([^)]*)\)", deg)
    return ("setMeta(" in deg and bool(returns)
            and all(args.strip() == "ctx, name" for args in returns))


def simulate_first_entry(show_results: bool, guard: str) -> dict:
    """纯函数状态机：模拟首页「查看详情」直达机票页的 Pager 行为。"""
    pager_attached = show_results
    current_page = 3 if show_results else 1
    requested = False
    # 旧实现无条件 requestScrollToPage；修复后仅 showResults=true 才请求
    if guard == "" or guard == "true" or (guard == "showResults" and show_results):
        requested = True
    if requested and not pager_attached:
        # Pager 未 attach 时预置滚动目标，attach 后触发跨页滚动竞态
        scroll_kind = "deferred_cross_page"
    elif requested:
        scroll_kind = "instant_switch"
    else:
        scroll_kind = "startpage_plus_jumptoken"
    content_ready = scroll_kind != "deferred_cross_page"
    return {"requested": requested, "scroll": scroll_kind, "content_ready": content_ready}


def simulate_preload(delay_ms: int, interval_ms: int, keys: int = 4) -> dict:
    """纯函数模拟首帧后并发数：delay>0 且串行 interval>0 时并发恒为 1。"""
    assert delay_ms > 0, "首帧后必须延迟预热，避免与当前页首屏渲染竞争"
    assert interval_ms > 0, "预热必须串行，避免多份大 HTML 同时 loadUrl"
    return {"max_concurrent": 1, "total_ms": delay_ms + interval_ms * (keys - 1)}


def test_a332_first_entry_no_deferred_cross_page():
    guard = parse_first_entry_guard()
    assert guard == "showResults", f"首次进入禁止预置跨页滚动，实际守卫: {guard!r}"
    for show_results, target in ((False, 3), (True, 3), (False, 2), (True, 1)):
        st = simulate_first_entry(show_results, guard)
        assert st["content_ready"], f"showResults={show_results} target={target} 落跨页竞态: {st}"
    assert simulate_first_entry(True, guard)["requested"], "结果页已打开时仍需显式切页（A180）"


def test_a332_preload_is_serial_and_delayed():
    delay_ms, interval_ms = parse_preload_call()
    assert "preloadMutex.withLock" in POOL, "预热必须池级互斥，多个可见页不得并发预热"
    st = simulate_preload(delay_ms, interval_ms)
    assert st["max_concurrent"] == 1
    assert st["total_ms"] <= 3000, f"预热总时延过长会破坏 A126 快速横滑: {st}"
    assert "reports[activeKey]?.let { pool.get(activeKey, it) }" in RESULTS, "当前页必须优先加载"


def test_a332_degraded_uri_does_not_reload():
    assert degrade_uri_stable(), "降级 URI 不得带 epoch 后缀，否则超时降级会重复 loadUrl"
    assert "CloudData.metaEpoch()" in _app_src_mod.pres_all(), "红横幅仍须由 metaEpoch 驱动（A47 口径）"
    assert "setMeta(" in CLOUD, "降级必须更新来源 meta 让红横幅可见"


def test_a332_fault_injection_old_implementations_red():
    """三组故障注入：旧实现必须被守卫判红。"""
    # 1) 旧 MainActivity：无条件 requestScrollToPage
    old_main = MAIN.replace("if (showResults) requestResultsPage", "requestResultsPage")
    assert old_main != MAIN, "故障注入必须真实改写源码样本"
    assert parse_first_entry_guard(old_main) != "showResults"
    assert not simulate_first_entry(False, "")["content_ready"]

    # 2) 旧 ReportPage：delay(0L) + REPORT_KEYS.forEach 并发 loadUrl
    old_results = RESULTS.replace("delay(800L)", "delay(0L)")
    assert parse_preload_call(old_results)[0] == 0
    try:
        simulate_preload(0, 300)
        raise AssertionError("旧并发预热应被判红")
    except AssertionError as e:
        assert "延迟预热" in str(e)

    # 3) 旧 CloudData：URI 带 -d${metaEpoch()}
    deg = degraded_branch(CLOUD)
    old_deg = deg.replace("return reportFileUri(ctx, name)",
                          'return reportFileUri(ctx, name, "-d${metaEpoch()}")', 1)
    assert old_deg != deg, "故障注入必须真实改写降级分支"
    old_cloud = CLOUD.replace(deg, old_deg, 1)
    assert not degrade_uri_stable(old_cloud), "旧 epoch 后缀 URI 应被判红"
