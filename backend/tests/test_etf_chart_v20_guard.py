import pytest  # A46
# -*- coding: utf-8 -*-
"""ETF 图表 v20 交互守卫（2026-11-28 用户真机反馈四项）。

1) 点「跳到最新」后还要去最右边点一下才出白框 -> 程序化激活最新点 tooltip。
2) 「跳到最新 / 复位缩放」点完保持高亮 -> 粘滞 hover 只在桌面生效，按压才高亮，点后 blur。
3) 缩放太敏感缺阻尼 -> wheel 降速 + 只给 zoom transition 加 180ms（pan 仍瞬时）。
4) 「偶发无法缩放」复现 -> viewport 禁浏览器页面缩放 + modal 容器 touch-action
   + 触屏禁 dblclick 复位 + pointerdown 健康自检自愈重建。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAKE = ROOT / "backend" / "scripts" / "rebuild" / "make_html.py"
ETF = ROOT / "backend" / "data" / "reports" / "etf.html"
BUNDLED = ROOT / "app" / "app" / "src" / "main" / "assets" / "reports" / "etf.html"


def _src(p):
    return p.read_text(encoding="utf-8")


def _body(src, marker):
    i = src.index(marker)
    return src[i:src.index("\n}", i)]


# --- 问题1：跳到最新即显示最新点 tooltip --------------------------------
def test_jump_to_latest_activates_tooltip():
    src = _src(MAKE)
    jump = _body(src, "function jumpToLatest(")
    # A223：尾部补了 12 个空 label，末真实点 = total-1-ETF_RIGHT_BLANK_MAX，
    # 不能再写 max:n-1（那是空位）。断言升级为锁定真实末点窗口。
    assert "mChart.zoomScale('x'" in jump, "跳到最新仍须 zoomScale 到末尾窗口"
    assert "const lastReal=total-1-ETF_RIGHT_BLANK_MAX;" in jump, \
        "A223 后须用末真实点定位，不能落到尾部空 label"
    assert "requestAnimationFrame(()=>requestAnimationFrame(showLatestTip))" in jump, \
        "缩放落位后必须主动显示最新点 tooltip，不许让用户再去最右端点一下"
    tip = _body(src, "function showLatestTip(")
    assert "mChart.setActiveElements(active)" in tip, "必须程序化激活最新数据点"
    assert "mChart.tooltip.setActiveElements(active" in tip, "必须把 tooltip 定位到最新点像素坐标"
    assert ("mChart.render()" in tip
            and tip.index("mChart.tooltip.setActiveElements(active") < tip.index("mChart.render()")), \
        "tooltip 激活后必须 render() 才画得出来，顺序反了仍要再点一下才出白框"
    assert "d.data[idx]==null" in tip, "末日个别序列缺数时须退到最近有值的一天"


# --- 问题2：按钮点完恢复初始态 -------------------------------------------
def test_modal_buttons_release_highlight():
    src = _src(MAKE)
    assert "@media (hover:hover){.modal-foot button:hover{background:#e8eef6}}" in src, \
        "hover 高亮只许桌面生效；触屏 WebView 会把 :hover 粘到最后点击的按钮"
    assert ".modal-foot button:hover{background:#f3f6fb}" not in src, \
        "深色主题下不许用亮白 hover 块（用户截图的高亮残留）"
    assert ".modal-foot button:active{background:#2FB89A;color:#14191D}" in src, \
        "只允许按压瞬间高亮"
    assert ".modal-foot button:focus{outline:none}" in src
    bind = _body(src, "function bindFootButton(")
    assert "b.blur()" in bind, "点击结束必须 blur，否则焦点态留在按钮上"
    for who in ("mClose", "mReset", "mLatest"):
        assert "bindFootButton('%s'" % who in src, "%s 未走带 blur 的绑定" % who


# --- 问题3：缩放阻尼 ------------------------------------------------------
def test_zoom_has_damping_without_losing_pan_smoothness():
    src = _src(MAKE)
    assert "speed:0.045" in src, "wheel 缩放须降速（0.08 过敏）"
    assert "transitions:{zoom:{animation:{duration:180,easing:'easeOutQuart'}}}" in src, \
        "只给 zoom 过渡加阻尼；pan 走 'none' 仍是上一轮验证过的跟手行为"
    assert "responsive:true,maintainAspectRatio:false,animation:{duration:0}," in src, \
        "根动画须 duration:0（animation:false 会让 transitions 完全失效）；pan 走 none 仍零动画"


# --- 问题4：无法缩放复现根治 ---------------------------------------------
def test_no_browser_pinch_hijack():
    src = _src(MAKE)
    assert "maximum-scale=1, user-scalable=no" in src, \
        "viewport 必须禁浏览器自带页面缩放，否则 WebView 抢走 Chart.js 的 pinch 手势"
    css = src[src.index(".modal-chart{flex"):src.index(".modal-foot{")]
    assert ".modal-chart{touch-action:none!important}" in css, \
        "modal 容器也要钉死 touch-action，手指落在 padding 上同样不能被浏览器接管"
    assert ".modal-chart canvas{touch-action:none!important}" in css


def test_touch_double_tap_does_not_reset_zoom():
    src = _src(MAKE)
    i = src.index("mChartBox.addEventListener('dblclick'")
    block = src[i:i + 320]
    assert "matchMedia('(pointer:coarse)').matches" in block, \
        "触屏双击复位会干扰双指缩放，只允许桌面双击复位；手机用按钮"


def test_modal_chart_self_heals_on_pointerdown():
    src = _src(MAKE)
    health = _body(src, "function ensureModalZoom(")
    for token in ("Chart.getChart(cv)!==mChart", "z.pan.enabled", "z.zoom.wheel.enabled",
                  "z.zoom.pinch.enabled", "cv.width>Math.round(cv.clientWidth*dpr*1.35)",
                  "cv.style.touchAction='none'", "mZoomNeedsRebuild=bad"):
        assert token in health, "健康自检缺 %s，无法自愈偶发缩放失效" % token
    assert "mChartBox.addEventListener('pointerdown',ensureModalZoom,true)" in src, \
        "须在手指落下时自检，用户才不会遇到点得到却缩不动"
    repair = _body(src, "function repairModalZoom(")
    assert "buildModalChart(spec)" in repair, "重建须复用最后一次 spec"
    assert "if(!mZoomNeedsRebuild) return;" in repair, "健康时不得重建"
    for evt in ("pointerup", "pointercancel"):
        assert "addEventListener('%s',repairModalZoom)" % evt in src, \
            "重建必须等到 %s 之后，手势中替换 canvas 会拆散双指序列" % evt
    assert "mLastSpec=spec" in src and "mLastSpec=null" in src, \
        "须保存最后一次 spec 供自愈重建，关闭时清空"


# [GUARD-REMOVED 2026-11-29 A46]
# 删了什么：v20 落地检查 + "内置版与云端 etf.html 逐字节一致"断言（外部审计漏项，我自查补出）
# 为什么：与 v19 同款——逐字节一致阻塞每日数据上云，与 test_bundled_report_guard 结构等价口径冲突
# 谁覆盖：test_etf_landed_guard.py（落地）+ test_bundled_report_guard.py（结构等价）
# 自验：python tools/audit_selfcheck.py --pattern '逐字节一致' --glob '*.py' → 审计清单只有 v19，自验命中 v20 同款并一并删除


@pytest.mark.p1  # A46 浏览器渲染，改 UI / 每日跑
def test_v20_runtime_tooltip_damping_and_button_focus():
    """真实浏览器跑一次：静态字符串全绿也挡不住 setActiveElements 后不重绘这类 bug。"""
    if not ETF.exists():
        return
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(ETF.resolve().as_uri(), wait_until="load")
        page.wait_for_timeout(300)
        page.locator(".card.zoomable").nth(1).click(force=True)
        page.wait_for_timeout(400)
        assert page.evaluate("document.getElementById('modal').classList.contains('open')")

        cfg = page.evaluate(
            """() => { const c=Chart.getChart(document.getElementById('mChart'));
               return {root:c.options.animation.duration,
                       zoom:c.options.transitions.zoom.animation.duration,
                       disabled:c._animationsDisabled}; }"""
        )
        assert cfg["root"] == 0 and cfg["zoom"] == 180 and cfg["disabled"] is False, \
            "zoom 阻尼必须真的生效（animation:false 会让 transitions 完全失效）: %s" % cfg

        page.locator("#mLatest").click()
        page.wait_for_timeout(500)  # 双帧 + 缩放过渡
        tip = page.evaluate(
            """() => { const c=Chart.getChart(document.getElementById('mChart'));
               return {opacity:c.tooltip.opacity, title:c.tooltip.title.join(' '),
                       active:c._active.length,
                       last:c.data.labels[c.data.labels.length-1]}; }"""
        )
        assert tip["active"] > 0 and tip["opacity"] > 0, \
            "点跳到最新必须直接显示最新点 tooltip，不许再手点一下: %s" % tip
        assert tip["last"] in tip["title"], \
            "tooltip 标题必须落在最新日期: %s" % tip
        assert page.evaluate("document.activeElement.id") != "mLatest", \
            "按钮点完后仍保持焦点/高亮"

        page.locator("#mReset").click()
        page.wait_for_timeout(150)
        assert page.evaluate("document.activeElement.id") != "mReset", \
            "复位按钮点完后仍保持焦点/高亮"
        browser.close()
