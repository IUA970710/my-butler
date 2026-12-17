"""守卫：ETF 放大 modal 内 Chart.js 拖拽平移不得被切页手势抢走（2026-11-28）。

用户反馈：ETF 看板每张图点开放大后，想拖拽平移看曲线细节，结果变成了
天气/ETF/机票三个 Tab 左右切换。根因是 B12 的方向锁定把报告页所有横向
拖拽都判给 Pager 切页，没有给 WebView 内 modal 的 Chart.js pan 留出口。

修法：ETF 页 down 时查 DOM 是否 `.modal.open` 存在，打开时整段手势不
consume、不切页，完整放行给 WebView。天气/机票无 modal，手势路径不动。
"""
from _screens_src import screens_src
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCREENS = screens_src()  # A94
REPORTS = ROOT / "backend" / "data" / "reports"
WEBVIEW_POOL = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example"
                / "butler" / "ui" / "WebViewPool.kt")


def _strip_comments(src):
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def _report_page_body(src):
    i = src.index("internal fun ReportPage")
    j = src.index("/**\n * 唯一 WebView 宿主", i) if "/**\n * 唯一 WebView 宿主" in src[i:] else len(src)
    return src[i:j]


def test_modal_query_is_etf_only():
    """只在 ETF 页查 DOM：天气/机票无 modal，零开销，已验证手势路径不回归。"""
    body = _report_page_body(_strip_comments(SCREENS))
    assert 'if (activeKey == "etf")' in body, "modal 查询必须限定 ETF 页，不得影响天气/机票手势"
    assert "document.querySelector('.modal.open')" in body, \
        "未查询 modal 打开标记（须与报告 HTML 的 .modal.open 对应）"
    assert "evaluateJavascript" in body, "未通过 WebView JS 查询 modal 状态"


def test_modal_state_is_async_safe():
    """evaluateJavascript 是异步的：AtomicBoolean 承接回调，晚到也能修正松手判定。

    pointerInput 的协程是 RestrictedSuspensionScope，禁止顶层挂起函数
    （withTimeoutOrNull / suspendCancellableCoroutine）——CI 编译会直接红。
    2026-11-28 v17 首次 CI 抓到此坑，改纯异步后零手感滞后。
    """
    body = _report_page_body(_strip_comments(SCREENS))
    assert "AtomicBoolean(false)" in body, "未用 AtomicBoolean 承接异步 JS 回调"
    assert "runCatching" in body, "JS 查询须有异常兜底（WebView 销毁/重载时 evaluateJavascript 可能抛）"
    assert "modalOpen.set(v?.equals(\"true\", ignoreCase = true) == true)" in body, \
        "回调须把 JS 结果写入 AtomicBoolean（晚到也能修正松手判定）"


def test_no_restricted_suspending_calls_in_gesture_scope():
    """守卫 CI 编译坑：pointerInput 受限挂起作用域内不得用顶层挂起函数。"""
    body = _report_page_body(_strip_comments(SCREENS))
    for banned in ("withTimeoutOrNull", "suspendCancellableCoroutine", "cont.resume"):
        assert banned not in body, \
            "%s 不能用于 pointerInput 手势作用域（RestrictedSuspensionScope，CI 编译失败）" % banned


def test_modal_open_releases_whole_gesture():
    """modal 打开时：不 consume + 不切页，两个门禁缺一不可。"""
    body = _report_page_body(_strip_comments(SCREENS))
    # 门禁1：横向锁定分支里，consume 必须在 !modalOpen 之内
    consume_i = body.index("change.consume()")
    modal_i = body.index("if (!modalOpen.get())")
    assert modal_i < consume_i < body.index("totalX = dx", consume_i), \
        "consume 必须在 modal 未打开时才执行（否则 Chart.js 收不到横向拖拽）"
    # 门禁2：松手切页判定带 modal 门禁
    assert "if (horizontalLocked == true && abs(totalX) > pageSwipePx && !modalOpen.get())" in body, \
        "modal 打开时仍会切页，用户平移图表会被打断"
    # 纵向分支不因本次修复被消费
    assert "horizontalLocked == false && dy > 0f" in body, "纵向/下拉分支被破坏"


def test_webview_page_zoom_cannot_steal_chart_pinch():
    """v20：报告的 viewport user-scalable=no 可能被 Android WebView 忽略，Native 侧兜底。"""
    src = _strip_comments(WEBVIEW_POOL.read_text(encoding="utf-8"))
    assert "setSupportZoom(false)" in src, \
        "WebView 页面级缩放未禁用，会抢走 ETF 放大图的 Chart.js 双指缩放"
    assert "builtInZoomControls = false" in src, "内置缩放控件须一并关闭"


def test_report_html_has_modal_marker():
    """Native 查询依赖报告 HTML 的 .modal.open 标记；缺失则整条修复失效。"""
    etf = (REPORTS / "etf.html").read_text(encoding="utf-8")
    assert ".modal.open" in etf and "classList.add('open')" in etf, \
        "ETF 报告不再用 .modal.open 标记，Native 查询会永远返回 false"
    assert "touch-action:none" in etf, "modal 必须保持 touch-action:none 才能让 Chart.js pan 接管"
    # 天气/机票无放大 modal：确认修复范围不会误判
    for key in ("weather", "flight"):
        txt = (REPORTS / (key + ".html")).read_text(encoding="utf-8")
        assert "classList.add('open')" not in txt, \
            "%s 报告 unexpectedly 有 modal，需重新评估手势范围" % key
