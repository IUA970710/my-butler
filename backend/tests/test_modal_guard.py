import pytest  # A46
"""ETF 放大弹窗守卫（2026-11-26 事故闭环）。

用户真机反馈：
  1) 点开放大弹窗后图表区域全空；
  2) 弹窗内滑动时底层报告页跟着动；
  3) 关闭后再点同一张图打不开。

根因：
  - 原 openModal 先 new Chart 再 add('open')，Chart 在 display:none 容器里
    初始化为 0×0；缺 ResizeObserver 时 new Chart 直接抛错，弹窗永远不开。
  - 遮层无 body 滚动锁 / touch 隔离，手机 WebView 触摸链穿透到底层。
  - 点击判定过严（5px/400ms）且异常发生在显示之前。
"""
import re
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "backend" / "scripts" / "rebuild" / "make_html.py"
ETF = ROOT / "backend" / "data" / "reports" / "etf.html"


def _read(p):
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def _open_modal_body(src):
    i = src.index("function openModal(")
    return src[i:src.index("\n}\n", i) + 3]


def test_show_modal_before_chart_creation():
    """必须先显示 -> 强制布局 -> 再建图，顺序不可颠倒。"""
    body = _open_modal_body(_read(SRC))
    assert re.search(
        r"modal\.classList\.add\('open'\)[\s\S]{0,200}void mChartBox\.offsetWidth[\s\S]{0,120}buildModalChart\(spec\)",
        body,
    ), "Chart 必须在弹窗显示并完成布局后创建，否则 canvas 为 0×0（弹窗空白根因）"


def test_chart_creation_failure_never_breaks_modal():
    """图表创建异常只能降级为提示文字，不得让弹窗卡在打不开的状态。"""
    src = _read(SRC)
    i = src.index("function buildModalChart(")
    body = src[i:src.index("\n}\n", i) + 3]
    assert "try{" in body, "new Chart 必须包 try"
    assert "图表加载失败" in body, "失败时需要可见提示，不能留空白"
    close = src[src.index("function closeModal("):]
    close = close[:close.index("\n}\n") + 3]
    assert "try{if(mChart){mChart.destroy();}}" in close, "destroy 异常不得卡住关闭状态"


def test_background_scroll_locked_and_touch_isolated():
    """打开弹窗必须锁 body 滚动；遮罩必须隔离触摸链。"""
    src = _read(SRC)
    assert "document.body.style.overflow='hidden'" in src, "缺少 body 滚动锁"
    assert "savedOverflow" in src, "关闭后必须恢复原 overflow"
    modal_css = src[src.index(".modal{display:none"):src.index(".modal.open")]
    assert "touch-action:none" in modal_css, "遮罩必须隔离触摸链，防止背景跟着滑动"
    assert "overscroll-behavior:contain" in modal_css, "需要 overscroll 兜底"


def test_tap_detection_tolerates_finger_jitter_and_dedups():
    """点击阈值适配手指，且拖拽后的补发 click 不得误开弹窗。"""
    src = _read(SRC)
    assert "moved<12" in src and "held<800" in src, "点击判定过严会导致'再点打不开'"
    assert "suppressClickUntil" in src, "拖拽后补发 click 必须被抑制"
    assert "pointercancel" in src, "触摸取消必须清理按下状态"
    assert "Date.now()-openedAt<600" in src, "pointerup 与 click 需去重"


def test_landed_artifact_matches_source():
    """落地产物必须包含全部修复标记（防改了源码没重算产物）。"""
    html = _read(ETF)
    for token in (
        "modal.classList.add('open')",
        "void mChartBox.offsetWidth",
        "document.body.style.overflow='hidden'",
        "suppressClickUntil",
        "touch-action:none",
    ):
        assert token in html, f"etf.html 缺少 {token}，产物未同步重算"


@pytest.mark.p1  # A46 浏览器渲染，改 UI / 每日跑
def test_modal_chart_paints_when_resizeobserver_never_callbacks():
    """真实渲染：模拟 WebView 的 RO 不回调，弹窗图表仍必须画出来且可反复开关。"""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        # WebView 常见问题：ResizeObserver 存在但回调不触发
        page.add_init_script(
            "window.ResizeObserver=class{observe(){}unobserve(){}disconnect(){}};"
        )
        page.goto(ETF.resolve().as_uri(), wait_until="load")
        page.wait_for_timeout(300)

        def painted():
            return page.evaluate(
                """() => { const c=document.getElementById('mChart');
                   if(!c || !c.width || !c.height) return 0;
                   const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                   let n=0; for(let i=3;i<d.length;i+=160) if(d[i]>0) n++; return n; }"""
            )

        card = page.locator(".card.zoomable").nth(1)
        card.click(force=True)
        page.wait_for_timeout(400)
        assert page.evaluate("document.getElementById('modal').classList.contains('open')"), \
            "弹窗未打开"
        assert page.evaluate("document.body.style.overflow") == "hidden", "背景未锁滚动"
        assert painted() > 10, "弹窗图表空白（canvas 零尺寸未修复）"

        page.locator("#mClose").click()
        page.wait_for_timeout(200)
        assert not page.evaluate("document.getElementById('modal').classList.contains('open')")
        assert page.evaluate("document.body.style.overflow") == "", "关闭后未恢复滚动"

        card.click(force=True)
        page.wait_for_timeout(400)
        assert page.evaluate("document.getElementById('modal').classList.contains('open')"), \
            "关闭后再次点击打不开"
        assert painted() > 10, "二次打开图表仍空白"
        browser.close()
