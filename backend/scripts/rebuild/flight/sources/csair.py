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
import time

NAME = 'csair'
API = 'https://b2c.csair.com/portal/minPrice/queryMinPriceInSeven'
BOOKING = ('https://b2c.csair.com/B2C40/newTrips/static/main/page/booking/index.html'
           '?t=S&c1=%s&c2=%s&d1=%s&at=1&ct=0&it=0&b1=%s&b2=%s&orderChannel=ZXYH')
TIMEOUT_MS = 30000
WARMUP_MS = 12000   # A299：WAF 响应未命中时的总上限（不再是命中后再盲等 12s）
POLL_MS = 100       # A299：事件轮询粒度 1s→100ms（WAF 响应通常 1-3s，省 0.9s/次）
GOTO_TIMEOUT_MS = 20000   # A298：原 60000——预订页 WAF 挂起时白等；本机 1.5s 级别，20s 快速失败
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
        page.goto(url, wait_until='domcontentloaded', timeout=GOTO_TIMEOUT_MS)
        # A299：on_resp 收到 queryMinPriceInSeven 成功响应即置 state['json']；
        # 100ms 粒度轮询最多 WARMUP_MS，命中就走，不再"等 1s 粒度 + 再盲等 12s"。
        deadline = time.monotonic() + WARMUP_MS / 1000.0
        while not state['json'] and time.monotonic() < deadline:
            page.wait_for_timeout(POLL_MS)
    finally:
        try:
            page.close()
        except Exception:
            pass
    return captured.get('headers') or DEFAULT_HEADERS


# A99：判定与上限统一到三家共享的 resilience，杜绝"南航有防护、右家没同步"。
# 保留模块级别名，A73 守卫 import csair.is_transient_http_failure 仍可用。
# 兼容两种加载：check.py 走包上下文、守卫走顶层 sys.path 导入。
try:
    from . import resilience
    from .resilience import is_transient_http_failure, MAX_CTX_REBUILD
except ImportError:
    import resilience
    from resilience import is_transient_http_failure, MAX_CTX_REBUILD


def _new_ctx(b):
    """A298：复用 browser 只换 context（全新 cookie jar 过 WAF），省去 launch 重头开销。"""
    ctx = b.new_context(viewport={'width': 1440, 'height': 900})
    try:
        ctx.route('**/*', lambda route: (
            route.abort() if route.request.resource_type in ('image', 'font', 'media')
            else route.continue_()))
    except Exception:
        pass
    return ctx


def _open_ctx(p):
    """A73：新建 browser + context（首次）；重建走 _new_ctx 复用 browser。"""
    b = p.chromium.launch(headless=True, args=['--no-sandbox', '--disable-gpu'])
    return b, _new_ctx(b)


def fetch(cfg, dates):
    """返回 (offers, note)。offer.price = 票面价（系统统一再加 190）。

    A73（2026-12-01 405 事故）：00:56 那次南航 12 个取样点全返回 HTTP 405，
    旧代码只对第一个请求复用**同一 ctx** 重新预热，cookie 没换 → 对 WAF 拒绝
    基本无效，整源降级。改为重建整套 browser/context（清 cookie）重新过 WAF，
    最多 MAX_CTX_REBUILD 次；仍失败则 note 保留 "HTTP 405" 字样，
    channel_health 据此继续亮降级横幅（用户拍板：失败时必须提示）。
    """
    # A299：collect 已做过 ready() 探测（含 chromium 启动），本轮直接复用，省一次 launch。
    _pre = globals().get('_check_ready_precheck')
    ok, why = _pre if _pre else ready(cfg)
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
            b, ctx = _open_ctx(p)
            try:
                hdrs = _warm(ctx, cfg, dates[0])
                seen = set()
                rebuilds = 0
                i = 0
                while i < len(probes):
                    probe = probes[i]
                    resp = ctx.request.post(
                        API, data=json.dumps(_payload(cfg, probe)),
                        headers=hdrs, timeout=TIMEOUT_MS)
                    text = resp.text()
                    # A73：WAF/限流临时拒绝 → 清 cookie 重建会话，重试同一取样点。
                    # 注意重建成功的 note 不带 "HTTP " 字样，避免渠道已恢复还误报降级；
                    # 只有重建上限用尽才保留 "HTTP %d" 让横幅亮起。
                    if is_transient_http_failure(resp.status, text):
                        if rebuilds < MAX_CTX_REBUILD:
                            rebuilds += 1
                            notes.append('%s 会话被拒，重建重试 %d/%d'
                                         % (probe, rebuilds, MAX_CTX_REBUILD))
                            # A298：复用 browser 只换 context（新 cookie jar），不重新 launch。
                            try:
                                ctx.close()
                            except Exception:
                                pass
                            ctx = _new_ctx(b)
                            hdrs = _warm(ctx, cfg, probe)
                            continue       # 不推进 i：用新会话重试同一 probe
                        notes.append('%s 官网返回非 JSON（HTTP %d，重建 %d 次仍失败）'
                                     % (probe, resp.status, rebuilds))
                        i += 1
                        continue
                    try:
                        js = json.loads(text)
                    except Exception:
                        notes.append('%s 官网返回非 JSON（HTTP %d）'
                                     % (probe, resp.status))
                        i += 1
                        continue
                    if not js.get('success'):
                        notes.append('%s 官网返回失败' % probe)
                        i += 1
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
                    i += 1
                notes.append('官网低价日历 %d 天（%d 次取样%s）'
                             % (len(offers), len(probes),
                                '，重建会话 %d 次' % rebuilds if rebuilds else ''))
            finally:
                try:
                    b.close()
                except Exception:
                    pass
    except Exception as e:
        notes.append('异常 %s：%s' % (type(e).__name__, str(e)[:100]))
    return offers, '；'.join(notes) or '无数据'
