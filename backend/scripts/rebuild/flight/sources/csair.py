# -*- coding: utf-8 -*-
"""南方航空官网低价日历渠道（2026-11-27 用户授权复用官网方法接入）。

数据源：官网机票预订页真实调用的低价日历接口
  POST https://b2c.csair.com/portal/minPrice/queryMinPriceInSeven
  JSON 体（已抓包核对，2026-11-27）：
    {"depCity":"SZX","arrCity":"HRB","flightDate":"2026-12-10",
     "adultNum":"1","childNum":"0","infantNum":"0","cabinOrder":"0",
     "airLine":"1","flyType":"3","international":"0","action":"0",
     "segType":"1","cache":"0","channel":"B2CPC1","arr":"","dep":""}
  一次返回以 flightDate 为中心的 7 天最低价；按 6 天步长取样即可覆盖整段窗口。

WAF 处理（关键）：首次请求会返回阿里云 acw_sc__v2 挑战 HTML，浏览器执行 JS
  后写 cookie 再重载才拿到 JSON。所以用 Playwright 打开一次预订页完成挑战，
  再复用同一 browser context 的 cookie/请求头批量调接口（同 longjiang.py 套路）。

价格口径：接口 price 为票面价，taxs 单列机场税 50 + 燃油 140 = 190，
  系统统一再加 190 基建燃油，不在此处重复加。
依赖：playwright + chromium；不可用时优雅降级，不影响其他渠道。
"""
import json

NAME = 'csair'
API = 'https://b2c.csair.com/portal/minPrice/queryMinPriceInSeven'
BOOKING = ('https://b2c.csair.com/B2C40/newTrips/static/main/page/booking/index.html'
           '?t=S&c1=%s&c2=%s&d1=%s&at=1&ct=0&it=0&b1=%s&b2=%s&orderChannel=ZXYH')
TIMEOUT_MS = 30000
WARMUP_MS = 12000
STEP_DAYS = 6          # 每次覆盖 ±3 天，6 天步长无缝覆盖窗口
DROP_HEADERS = {'content-length', 'cookie', 'host', 'accept-encoding',
                'sec-fetch-dest', 'sec-fetch-mode', 'sec-fetch-site'}
DEFAULT_HEADERS = {
    'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/126.0 Safari/537.36'),
    'Content-Type': 'application/json',
    'Accept': 'application/json, text/javascript, */*; q=0.01',
    'X-Requested-With': 'XMLHttpRequest',
}


def ready(cfg):
    s = (cfg.get('sources', {}).get(NAME) or {})
    if s.get('enabled') is False:
        return False, '配置 disabled'
    try:
        import playwright.sync_api  # noqa: F401
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=['--no-sandbox'])
            b.close()
    except ImportError:
        return False, '未安装 playwright（可选渠道）'
    except Exception as e:
        return False, 'chromium 不可用：%s' % str(e)[:60]
    return True, ''


def _payload(cfg, date):
    return {
        'arr': '', 'dep': '',
        'depCity': cfg['route']['from'], 'arrCity': cfg['route']['to'],
        'flightDate': date,
        'adultNum': '1', 'childNum': '0', 'infantNum': '0',
        'cabinOrder': '0', 'airLine': '1', 'flyType': '3',
        'international': '0', 'action': '0', 'segType': '1',
        'cache': '0', 'channel': 'B2CPC1',
    }


def _warm(ctx, cfg, first_date):
    """打开预订页过 WAF，并捕获官网自己的请求头。"""
    captured = {}
    state = {'json': False}
    frm, to = cfg['route']['from'], cfg['route']['to']
    url = BOOKING % (frm, to, first_date, frm, to)
    page = ctx.new_page()

    def on_req(r):
        if 'queryMinPriceInSeven' in r.url and 'headers' not in captured:
            captured['headers'] = {k: v for k, v in r.headers.items()
                                   if k.lower() not in DROP_HEADERS}

    def on_resp(r):
        if 'queryMinPriceInSeven' in r.url:
            try:
                if r.json().get('success'):
                    state['json'] = True
            except Exception:
                pass

    page.on('request', on_req)
    page.on('response', on_resp)
    try:
        page.goto(url, wait_until='domcontentloaded', timeout=60000)
        for _ in range(20):
            if state['json']:
                break
            page.wait_for_timeout(1000)
        if not state['json']:
            page.wait_for_timeout(WARMUP_MS)
    finally:
        try:
            page.close()
        except Exception:
            pass
    return captured.get('headers') or DEFAULT_HEADERS


def fetch(cfg, dates):
    """返回 (offers, note)。offer.price = 票面价（系统统一再加 190）。"""
    ok, why = ready(cfg)
    if not ok:
        return [], why
    if not dates:
        return [], '窗口无日期'
    want = set(dates)
    offers, notes = [], []
    probes = dates[3::STEP_DAYS]
    if dates[-1] not in probes:
        probes = probes + [dates[-1]]
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=['--no-sandbox'])
            ctx = b.new_context(viewport={'width': 1440, 'height': 900})
            try:
                hdrs = _warm(ctx, cfg, dates[0])
                seen = set()
                waf_retry = False
                for probe in probes:
                    resp = ctx.request.post(
                        API, data=json.dumps(_payload(cfg, probe)),
                        headers=hdrs, timeout=TIMEOUT_MS)
                    text = resp.text()
                    if resp.status != 200 or not text.lstrip().startswith('{'):
                        # WAF 挑战 reload：重新预热一次，只对第一个请求重试，避免死循环。
                        if not waf_retry:
                            waf_retry = True
                            hdrs = _warm(ctx, cfg, probe)
                            resp = ctx.request.post(
                                API, data=json.dumps(_payload(cfg, probe)),
                                headers=hdrs, timeout=TIMEOUT_MS)
                            text = resp.text()
                    if resp.status != 200 or not text.lstrip().startswith('{'):
                        notes.append('%s 官网返回非 JSON（HTTP %d）'
                                     % (probe, resp.status))
                        continue
                    js = json.loads(text)
                    if not js.get('success'):
                        notes.append('%s 官网返回失败' % probe)
                        continue
                    for it in (js.get('data') or []):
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
                            'airline': 'CZ',
                            'flight_no': '',
                            'transfers': 0,
                            'dep_time': '',
                            'duration_min': 0,
                            'gate': '南航官网低价日历',
                            'whitelisted': True,
                            'source': NAME,
                            'url': 'https://www.csair.com/cn/',
                        })
                notes.append('官网低价日历 %d 天（%d 次取样）'
                             % (len(offers), len(probes)))
            finally:
                b.close()
    except Exception as e:
        notes.append('异常 %s：%s' % (type(e).__name__, str(e)[:100]))
    return offers, '；'.join(notes) or '无数据'
