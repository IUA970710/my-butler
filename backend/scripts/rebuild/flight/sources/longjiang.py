# -*- coding: utf-8 -*-
"""龙江航空官网低价日历渠道（2026-11-27 用户授权逆向后接入）。

背景（为什么必须接这个源）：
  travelpayouts 只缓存"近 48 小时被搜过的日期"，58 天窗口里仅 12 天有报价，
  12-10 官网 ¥800 的票它根本看不到 → 系统漏报。用户 2026-11-27 明确授权
  "逆向取消、一路绿灯"，因此接入官网自己的公开低价日历接口。

数据源：官网自己的 calendarSearch 接口（浏览器搜索时前端真实调用的），
  返回整段日期的每日最低票面价，一次覆盖整个出行窗口（实测 47 天）。

价格口径（重要，已与用户手查核对）：
  官网低价日历返回的是**票面价**（如 12-10=800），与系统统一口径一致，
  check.py 里会再加 190 基建燃油 → 含税 990，用户手查"800+190=990"完全吻合。
  注意：低价日历是缓存的"历史最低"，点进航班详情可能显示"无可销售航班"，
  这属于正常缓存滞后（见 ready/fetch 注释），不是取价失败。

技术要点：
  直接 requests 调接口返回 400 —— 官网要求浏览器会话的动态头
  (crypto-chars / crypto-random / device-id / tenant / JSESSIONID cookie)。
  所以这里用 Playwright 打开一次首页 + 触发一次搜索拿到真实请求头，
  再用同一浏览器 context 的 request 批量调接口（不再渲染页面，快且稳）。

依赖：playwright + 本地已安装的 chromium；不可用时 ready() 返回 False 优雅降级，
  不影响其他渠道（符合"任一渠道可用即可工作"的设计）。
"""
import datetime
import json
import time

NAME = 'longjiang'
API = ('https://www.longjianghk.com/mhair/api/v1/tRetailAPISolution/'
       'flightCache/calendarSearch')
HOME = 'https://www.longjianghk.com/'
TIMEOUT_MS = 30000
# A299：原来是两次固定盲等（5.5s+5.5s），云端实测龙江 22.8s 里约 11s 纯白等。
# 现改为等选择器/等 calendarSearch 响应，常量只作事件未命中时的超时上限。
READY_TIMEOUT_MS = 5500   # 等首页城市输入框就绪的上限
SEARCH_TIMEOUT_MS = 5500  # 等搜索触发 calendarSearch 响应的上限


def ready(cfg):
    """配置开关 + Playwright/chromium 可用性。任一不满足则降级，不阻断主流程。"""
    s = (cfg.get('sources', {}).get(NAME) or {})
    if s.get('enabled') is False:
        return False, '配置 disabled'
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False, '未安装 playwright（可选渠道）'
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=['--no-sandbox'])
            b.close()
    except Exception as e:
        return False, 'chromium 不可用：%s' % str(e)[:60]
    return True, ''


def _warm_headers(ctx, frm, to, probe_date):
    """打开官网 + 自动填城市/日期 + 点搜索，捕获 calendarSearch 的真实请求头。"""
    captured = {}
    page = ctx.new_page()

    def on_req(r):
        if 'calendarSearch' in r.url and not captured:
            captured['headers'] = dict(r.headers)

    page.on('request', on_req)
    try:
        page.goto(HOME, wait_until='domcontentloaded', timeout=45000)
        # A299e（run 50585277042 实证）：A299c 加的 load 等待与 A299d 取消资源
        # 拦截互相矛盾 —— 取消拦截后 load 事件要等全部图片/字体/媒体，云端
        # 5.5s 内必超时，重建 2 次全失败 → 龙江 0 条 / 37.8s。
        # 改为「等控件 DOM 就绪 + 等 calendarSearch 响应」双事件驱动，不靠 load。
        page.wait_for_selector('input[placeholder="出发城市"]',
                               timeout=READY_TIMEOUT_MS)
        city_map = {'SZX': '深圳', 'HRB': '哈尔滨', 'CAN': '广州', 'SHA': '上海',
                    'PEK': '北京', 'CTU': '成都'}
        for ph, code in (('出发城市', frm), ('到达城市', to)):
            name = city_map.get(code, code)
            inp = page.locator('input[placeholder="%s"]' % ph)
            inp.click(timeout=8000)
            inp.fill(name)
            # A288：联想列表用 locator auto-wait（click 自带等待），无联想不阻断；
            # A299：去掉 click 后 450ms 裸等，auto-wait 已覆盖。
            try:
                page.locator('.city-item.city-search-item').filter(
                    has_text=name).first.click(timeout=3000)
            except Exception:
                pass
        dp = page.locator('input[placeholder="出发日期"]')
        dp.click(timeout=8000)
        dp.fill(probe_date, force=True)
        page.keyboard.press('Enter')
        # A299e：DOM 就绪 != Vue 水合完成 —— 水合前点搜索不发 calendarSearch，
        # 动态头捕获不到（A299c 曾靠 load 事件兜水合，但 A299d 取消资源拦截后
        # load 在云端 5.5s 必超时）。改为「点搜索 → 100ms 轮询动态头 → 未捕获
        # 再点」覆盖水合窗口，命中即走；总上限仍是 SEARCH_TIMEOUT_MS（5.5s），
        # 但不再有 load 依赖，也不重建 context（重建清 cookie 对水合无效）。
        check_ms = SEARCH_TIMEOUT_MS // 5
        for _ in range(5):
            page.locator('button.search-btn').click(timeout=8000)
            deadline = time.monotonic() + check_ms / 1000.0
            while not captured.get('headers') and time.monotonic() < deadline:
                page.wait_for_timeout(100)
            if captured.get('headers'):
                break
    finally:
        try:
            page.close()
        except Exception:
            pass
    return captured.get('headers') or {}


def _new_ctx(b):
    """A299：复用已启动 browser，仅换 context（全新 cookie jar + 动态头）。

    与 csair/loongair 的 WAF 重建同款：chromium.launch() 才是重头，new_context 廉价。
    A299d：不拦截 image/font/media——龙江官网把部分水合/风控脚本挂在这些资源类型下，
    拦截后 `calendarSearch` 不发、动态头捕获不到（run 50584947425 实测 0 条）。
    """
    return b.new_context(viewport={'width': 1440, 'height': 900})


def _open_ctx(p):
    """首次启动 browser + context；重建走 _new_ctx 复用 browser。"""
    b = p.chromium.launch(headless=True, args=['--no-sandbox', '--disable-gpu'])
    return b, _new_ctx(b)


def _warm_with_retry(p, b, ctx, frm, to, probe_date, notes):
    """预热阶段失败也重建会话重试（A99 只覆盖 HTTP 循环，漏了预热）。

    2026-12-10 01:02 云端事故：_warm_headers 里 input.click(timeout=8000)
    等待「出发城市」输入框超时，异常直接冒泡到 fetch 最外层 except → 整源
    0 条 → 降级横幅亮。本机同代码 21s 抓到 58 天，证明是瞬时预热抖动，
    与 A73/A103 的瞬时 WAF 同类。这里对预热异常也做重建重试（共用
    MAX_CTX_REBUILD 上限），耗尽才返回空 headers 让横幅照亮（A73 铁律不破）。

    返回 (b, ctx, headers)；调用方需负责最终关闭 b。
    """
    try:
        from .resilience import MAX_CTX_REBUILD
    except ImportError:
        from resilience import MAX_CTX_REBUILD
    rebuilds = 0
    while True:
        try:
            hdrs = _warm_headers(ctx, frm, to, probe_date)
            if hdrs:
                if rebuilds:
                    notes.append('页面预热重建 %d 次后恢复' % rebuilds)
                return b, ctx, hdrs, rebuilds
            # 没捕获到请求头：页面结构可能改版，重建也无益，直接返回空
            return b, ctx, {}, rebuilds
        except Exception as e:
            if rebuilds < MAX_CTX_REBUILD:
                rebuilds += 1
                notes.append('页面预热超时，重建重试 %d/%d'
                             % (rebuilds, MAX_CTX_REBUILD))
                # A299：与 csair/loongair 同款——复用 browser 只换 context，
                # 不再 b.close()+launch（WAF 抖动时省一次完整 chromium 启动）。
                try:
                    ctx.close()
                except Exception:
                    pass
                ctx = _new_ctx(b)
                continue
            # 耗尽：留 TimeoutError 字样让降级横幅亮（与 A73 同口径）
            notes.append('页面预热重建 %d/%d 次仍失败：%s'
                         % (rebuilds, MAX_CTX_REBUILD, str(e)[:80]))
            return b, ctx, {}, rebuilds


def fetch(cfg, dates):
    """返回 (offers, note)。offer.price = 票面价（系统统一再加 190）。

    A99（2026-12-02 龙江 HTTP 400 事故）：旧代码拿到非 200 直接整源降级，
    66 天窗口龙江一条报价都没有。与 A73 南航 405 同类——官网要浏览器会话动态头，
    会话失效时返回 400/403/405。改为重建整套 browser/context（清 cookie + 重捕获
    动态头）重试，上限与南航统一（MAX_CTX_REBUILD）；仍失败 note 留 HTTP 字样
    让降级横幅亮起，恢复则不误报。
    """
    # A299：collect 已做过 ready() 探测（含 chromium 启动），本轮直接复用，省一次 launch。
    _pre = globals().get('_check_ready_precheck')
    ok, why = _pre if _pre else ready(cfg)
    if not ok:
        return [], why
    if not dates:
        return [], '窗口无日期'
    try:
        from . import resilience
        from .resilience import is_transient_http_failure, MAX_CTX_REBUILD
    except ImportError:
        import resilience
        from resilience import is_transient_http_failure, MAX_CTX_REBUILD
    frm, to = cfg['route']['from'], cfg['route']['to']
    want = set(dates)
    offers, notes = [], []

    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b, ctx = _open_ctx(p)
            try:
                b, ctx, hdrs, warm_rebuilds = _warm_with_retry(
                    p, b, ctx, frm, to, dates[0], notes)
                if not hdrs:
                    return [], '；'.join(notes) or '未捕获到官网请求头（页面结构可能改版）'
                params = {'from': frm, 'to': to,
                          'departureDate': dates[0], 'returnDate': dates[-1],
                          'minDiscountLevel': 0}
                rebuilds = 0
                js = None
                while True:
                    resp = ctx.request.get(API, params=params, headers=hdrs,
                                           timeout=TIMEOUT_MS)
                    text = resp.text()
                    if is_transient_http_failure(resp.status, text):
                        if rebuilds < MAX_CTX_REBUILD:
                            rebuilds += 1
                            # 不带 HTTP code：恢复时横幅不误亮，仅耗尽才由
                            # exhausted_note 留 HTTP 字样（与 A73 南航同口径）。
                            notes.append('会话被拒，重建重试 %d/%d'
                                         % (rebuilds, MAX_CTX_REBUILD))
                            # A299：复用 browser，只换 context 清 cookie。
                            try:
                                ctx.close()
                            except Exception:
                                pass
                            ctx = _new_ctx(b)
                            hdrs = _warm_headers(ctx, frm, to, dates[0])
                            continue
                        notes.append(resilience.exhausted_note(
                            '龙江', dates[0], resp.status, rebuilds))
                        # 诊断留证：只在耗尽（横幅已亮）时附响应片段，不污染恢复路径
                        snippet = ' '.join((text or '').split())[:160]
                        if snippet:
                            notes.append('响应片段: %s' % snippet)
                        break
                    if resp.status != 200:
                        notes.append('官网接口 HTTP %d' % resp.status)
                        break
                    try:
                        js = json.loads(text)
                    except Exception:
                        notes.append('官网返回非 JSON（HTTP %d）' % resp.status)
                        break
                    if rebuilds:
                        notes.append('重建 %d 次后恢复' % rebuilds)
                    break
                rows = (js.get('flightCachePrices') or []) if js else []
                seen = set()
                for it in rows:
                    d = (it.get('date') or '')[:10]
                    try:
                        price = float(it.get('price') or 0)
                    except (TypeError, ValueError):
                        continue
                    if d not in want or price <= 0 or d in seen:
                        continue
                    seen.add(d)
                    offers.append({
                        'date': d,
                        'price': price,
                        'airline': 'LT',
                        'flight_no': '',
                        'transfers': 0,
                        'dep_time': '',
                        'duration_min': 0,
                        'gate': '龙江官网低价日历',
                        'whitelisted': True,
                        'source': NAME,
                        'url': 'https://www.longjianghk.com/',
                    })
                notes.append('官网低价日历 %d 天（窗口 %s~%s）'
                             % (len(offers), dates[0], dates[-1]))
            finally:
                try:
                    b.close()
                except Exception:
                    pass
    except Exception as e:
        notes.append('异常 %s：%s' % (type(e).__name__, str(e)[:100]))
    return offers, '；'.join(notes) or '无数据'
