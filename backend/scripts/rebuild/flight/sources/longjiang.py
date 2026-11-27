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

NAME = 'longjiang'
API = ('https://www.longjianghk.com/mhair/api/v1/tRetailAPISolution/'
       'flightCache/calendarSearch')
HOME = 'https://www.longjianghk.com/'
TIMEOUT_MS = 30000
WARMUP_MS = 5500      # 首页加载等待
SEARCH_MS = 5500      # 触发搜索后的等待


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
        page.wait_for_timeout(WARMUP_MS)
        city_map = {'SZX': '深圳', 'HRB': '哈尔滨', 'CAN': '广州', 'SHA': '上海',
                    'PEK': '北京', 'CTU': '成都'}
        for ph, code in (('出发城市', frm), ('到达城市', to)):
            name = city_map.get(code, code)
            inp = page.locator('input[placeholder="%s"]' % ph)
            inp.click(timeout=8000)
            page.wait_for_timeout(450)
            inp.fill(name)
            page.wait_for_timeout(950)
            try:
                page.locator('.city-item.city-search-item').filter(
                    has_text=name).first.click(timeout=3000)
            except Exception:
                pass
            page.wait_for_timeout(250)
        dp = page.locator('input[placeholder="出发日期"]')
        dp.click(timeout=8000)
        page.wait_for_timeout(500)
        dp.fill(probe_date, force=True)
        page.keyboard.press('Enter')
        page.wait_for_timeout(350)
        page.locator('button.search-btn').click(timeout=8000)
        page.wait_for_timeout(SEARCH_MS)
    finally:
        try:
            page.close()
        except Exception:
            pass
    return captured.get('headers') or {}


def fetch(cfg, dates):
    """返回 (offers, note)。offer.price = 票面价（系统统一再加 190）。"""
    ok, why = ready(cfg)
    if not ok:
        return [], why
    if not dates:
        return [], '窗口无日期'
    s = cfg['sources'][NAME]
    frm, to = cfg['route']['from'], cfg['route']['to']
    want = set(dates)
    offers, notes = [], []

    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=['--no-sandbox'])
            ctx = b.new_context(viewport={'width': 1440, 'height': 900})
            try:
                hdrs = _warm_headers(ctx, frm, to, dates[0])
                if not hdrs:
                    return [], '未捕获到官网请求头（页面结构可能改版）'
                # 整段窗口一次查询（官网支持任意起止，实测覆盖整个出行窗口）
                params = {'from': frm, 'to': to,
                          'departureDate': dates[0], 'returnDate': dates[-1],
                          'minDiscountLevel': 0}
                resp = ctx.request.get(API, params=params, headers=hdrs,
                                       timeout=TIMEOUT_MS)
                if resp.status != 200:
                    return [], '官网接口 HTTP %d' % resp.status
                js = resp.json()
                rows = js.get('flightCachePrices') or []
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
                    # 官网低价日历固定是龙江自有航线 → LT，白名单内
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
                b.close()
    except Exception as e:
        notes.append('异常 %s：%s' % (type(e).__name__, str(e)[:100]))
    return offers, '；'.join(notes) or '无数据'
