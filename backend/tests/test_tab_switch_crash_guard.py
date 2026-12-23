"""快速切 tab 闪退 + ETF 页滑动卡 + 图表撞色守卫（2026-11-26 三连事故）。

事故背景（用户真机复现 2 次）：
  1) 快速点选项卡闪退：ReportHost.update 直接 addView，WebView 仍挂在旧 parent
     -> IllegalStateException: child already has a parent；且预热用 Handler.postDelayed，
     切页销毁后回调仍 loadUrl -> WebView was destroyed。
  2) ETF 页滑动不跟手（其他两页顺畅）：Chart.js zoom 插件 pan/pinch 吞掉触摸手势。
  3) 图表线全绿：retheme 把蓝 #2563eb 和绿 #0f9d70 都映射成青绿，两条序列撞色。
"""
from _screens_src import screens_src
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
SCRIPTS = ROOT / "backend" / "scripts"
REPORTS = ROOT / "backend" / "data" / "reports"


def _read(path):
    return path.read_text(encoding="utf-8")


def _strip_comments(src):
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    src = re.sub(r"//[^\n]*", "", src)
    return src


# ---- P0 闪退 ----
def test_report_host_detaches_old_parent_before_addview():
    """addView 前必须先从旧 parent 摘除，且整段兜底，杜绝 child-has-parent 闪退。"""
    screens = screens_src()
    body = screens[screens.index("fun ReportHost"):]
    body = body[:body.index("\n}\n") + 3]
    code = _strip_comments(body)
    assert "(web.parent as? ViewGroup)?.removeView(web)" in code, \
        "addView 前必须摘除旧 parent（快速切 tab 闪退根因）"
    assert "runCatching" in code, "attach 操作必须 try 兜底，异常不得上抛主线程"
    assert code.index("removeView(web)") < code.index("addView("), \
        "顺序必须是先 detach 再 addView"


def test_prewarm_uses_coroutine_delay_not_handler():
    """预热必须用协程 delay（随 dispose 取消），禁止 Handler.postDelayed 销毁后回调。"""
    screens = screens_src()
    code = _strip_comments(screens)
    assert "postDelayed" not in code, "禁止 Handler.postDelayed——销毁后回调会 loadUrl 已销毁 WebView 闪退"
    assert "import kotlinx.coroutines.delay" in screens, "需显式 import coroutines.delay"
    assert re.search(r"delay\(\d+L\)", code), \
        "A126/A332：预热须首帧后延迟启动，且仍走协程可随 composable 取消"
    assert "pool.preloadSerial(" in code, \
        "A332：预热须池级串行，避免多份大 HTML 并发 loadUrl 触发 Chromium tile 超限"


# ---- ETF 滑动卡 ----
def test_embedded_charts_disable_pan_pinch():
    """内嵌图必须禁 pan/pinch（只响应点击放大），否则吞掉页面纵向滑动。"""
    src = _read(SCRIPTS / "rebuild" / "make_html.py")
    # 语义断言：pan/pinch 的 enabled 必须绑到「仅放大图」这个开关变量，
    # 不写死字面量 interactive===true / big，避免变量重命名就误报（v19 教训）。
    i = src.index("const withZoom=")
    body = src[i:src.index("\n};", i)]
    assert "const big=interactive===true" in body, "须有明确的放大图标识"
    assert "pan:{enabled:big" in body, "内嵌图 pan 必须默认关闭（仅 big 开启）"
    assert "pinch:{enabled:big" in body, "内嵌图 pinch 必须默认关闭（仅 big 开启）"
    assert "lineSpec(kind,key,true)" in src, "放大 modal 需显式开启交互"
    theme = _read(SCRIPTS / "shared" / "report_theme.py")
    assert "touch-action:pan-y" in theme, "APP 层需兜底钉死内嵌图 touch-action"


# ---- 图表撞色 ----
def test_retheme_keeps_marked_semantic_colors():
    """带 hd:keep 哨兵的图表语义色不得被主题替换（蓝/绿撞色根因）。"""
    import sys
    guard = SCRIPTS / "rebuild" / "guard"
    sys.path.insert(0, str(guard))
    import mailkit
    out = mailkit.retheme("--blue:/*hd:keep*/#2563eb;--green:/*hd:keep*/#0f9d70;bg:#ffffff", "ink")
    assert "#2563eb" in out and "#0f9d70" in out, "哨兵色被误换，图表会撞色"
    assert "#1D2429" in out, "普通色应正常换肤"
    assert "hd:keep" not in out, "哨兵标记不应残留在产物"


def test_landed_etf_colors_are_distinct_and_card_unified():
    """落地产物：蓝≠绿，汇总卡为方案2色（不是蓝渐变孤岛）。"""
    html = _read(REPORTS / "etf.html")
    c = re.search(r"C=\{blue:'([^']+)',red:'[^']+',green:'([^']+)'", html)
    assert c, "找不到 ETF C 颜色常量"
    assert c.group(1).lower() != c.group(2).lower(), "蓝绿线撞色（用户反馈'线都是绿色'）"
    assert "#1f3b63" not in html.lower() and "#2d5290" not in html.lower(), \
        "汇总卡仍是旧蓝渐变，与其他页风格不统一"
    assert ".sumcard{background:linear-gradient(135deg,#242C32,#1D2429)" in html, \
        "汇总卡未统一为方案2色"
