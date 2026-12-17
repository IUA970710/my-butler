"""WebView 池化守卫：防止"切 tab 迟滞 + 每切一次泄漏 WebView"回归。

事故背景（2026-11-26 用户反馈）：
  数据报告 tab 切换有明显迟滞。根因是单 WebView 每次切 tab 都重新 loadUrl
  482KB 的 ETF HTML；更严重的是 AndroidView 未传 onRelease，WebView 从不
  destroy，每切一次泄漏一个。历史 commit 6f883ff 修手势时把 72ccf89 修好的
  加载迟滞又带了回来——典型"修 A 带崩 B"。

闭环约束（静态扫描强制执行）：
  1) WebViewPool 存在，且用进程内 Map 记录已加载 uri（不依赖 web.url 比对）。
  2) 外层 AndroidView 的 update 里不出现 loadUrl（切 tab 只增删子 View）。
  3) WebView 统一在 onDispose 里 destroyAll（不泄漏）。
"""
from _screens_src import screens_src
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def _read(rel):
    p = APP_SRC / rel
    assert p.exists(), f"缺少文件: {p}"
    return p.read_text(encoding="utf-8")


def _strip_comments(src):
    """剥掉 /* */ 块注释和 // 行注释，避免守卫误伤说明文字。"""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    src = re.sub(r"//[^\n]*", "", src)
    return src


def test_webview_pool_exists_and_tracks_loaded_uri():
    pool = _read("ui/WebViewPool.kt")
    code = _strip_comments(pool)
    assert "class WebViewPool" in pool
    # 必须用进程内 Map 记录实际 loadUrl 的 uri，规避 file://?v= 被 WebView 规范化
    assert "loadedUri" in code, "必须用 Map 记录已加载 uri，不能依赖 web.url 比对"
    assert "web.url" not in code, "禁止用 web.url 比对（file query 会被规范化导致永真重载）"
    assert 'loadedUri[key] != uri' in code, "只在 uri 真正变化时 loadUrl"


def test_pool_destroy_all_on_dispose():
    screens = screens_src()
    pool = _read("ui/WebViewPool.kt")
    assert "DisposableEffect" in screens, "结果页必须用 DisposableEffect 管理池生命周期"
    assert "onDispose { webPool.destroyAll() }" in screens, "离开结果页必须统一销毁池"
    assert "fun destroyAll" in pool
    assert "web.destroy()" in pool, "destroyAll 必须真正调用 WebView.destroy()"


def test_report_host_update_has_no_loadurl():
    """外层 AndroidView 的 update 只增删子 View，绝不能 loadUrl（否则切 tab 仍重载）。"""
    screens = screens_src()
    # 截取 ReportHost 函数体
    assert "fun ReportHost" in screens
    body = screens[screens.index("fun ReportHost"):]
    body = body[:body.index("\n}\n") + 3]
    code = _strip_comments(body)
    assert "loadUrl" not in code, "ReportHost.update 里不得有 loadUrl，切 tab 必须零重载"
    assert "removeAllViews()" in code, "切 tab 先 detach 上一个 WebView"
    assert "addView(" in code, "再把当前 tab 的 WebView attach 进来"


def test_deep_dark_reinjects_all_loaded_views():
    pool = _read("ui/WebViewPool.kt")
    assert "fun configureDark" in pool
    assert "views.forEach" in pool, "深浅色切换要对池内全部已加载 WebView 重新注入"
