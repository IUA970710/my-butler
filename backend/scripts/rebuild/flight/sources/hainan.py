# -*- coding: utf-8 -*-
"""海南航空（新海航）官网低价日历渠道（2026-12-16 用户新增需求接入）。

数据源：官网低价日历页真实调用的公开接口（requests 可直连，无需浏览器）
  POST https://new.hnair.com/hainanair/ibe/air/lowPriceSearchForJson.do?ConversationID=
  表单参数（已实测核对，2026-12-16）：
    originCity=CITY_SZX_CN（出发城市）
    destCity=AIR_HRB_CN（到达机场）
    originMultiAirportCityInd=false
    destMultiAirportCityInd=false
    travelType=OW
    selectedDate=<周数>   0=近 4 周，8=近 8 周（返回从今天起的累计每日低价）
  实测 selectedDate=8 一次返回 12-16~02-10 共 57 天，完整覆盖出行窗口。

价格口径：接口 Price 为票面价（如 12-22 ¥800，Discount 为折扣），
  系统统一再加 190 基建燃油，不在此处加。
覆盖范围：仅返回从「今天」起的未来若干周报价，日期窗口早于今天由 check.py
  的 dates_in_window 先行截断，不会产生过去日期请求。
依赖：requests；失败优雅降级，不影响其他渠道。
"""
import datetime
import requests

NAME = 'hainan'
API = ('https://new.hnair.com/hainanair/ibe/air/'
       'lowPriceSearchForJson.do?ConversationID=')
HOME = 'https://new.hnair.com/'
TIMEOUT = 25
CST = datetime.timezone(datetime.timedelta(hours=8))
HEADERS = {
    'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/126.0 Safari/537.36'),
    'Referer': HOME,
    'X-Requested-With': 'XMLHttpRequest',
    'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
    'Accept': 'application/json, text/javascript, */*; q=0.01',
}


def ready(cfg):
    s = (cfg.get('sources', {}).get(NAME) or {})
    if s.get('enabled') is False:
        return False, '配置 disabled'
    return True, ''


def _weeks_needed(last_date):
    """从今天到窗口末日的周数（向上取整 +1，保证接口返回列表覆盖窗口末）。"""
    try:
        end = datetime.date.fromisoformat(str(last_date)[:10])
        today = datetime.datetime.now(CST).date()
        days = max(0, (end - today).days)
        return max(4, (days + 6) // 7 + 1)
    except Exception:
        return 8


def _payload(cfg, weeks):
    return {
        'originCity': 'CITY_%s_CN' % cfg['route']['from'],
        'destCity': 'AIR_%s_CN' % cfg['route']['to'],
        'originMultiAirportCityInd': 'false',
        'destMultiAirportCityInd': 'false',
        'travelType': 'OW',
        'selectedDate': str(weeks),
    }


def fetch(cfg, dates):
    """返回 (offers, note)。offer.price = 票面价（系统统一再加 190）。"""
    ok, why = ready(cfg)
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
    want = set(dates)
    offers, notes = [], []
    try:
        js = None
        for attempt in range(MAX_CTX_REBUILD + 1):
            hdrs = dict(HEADERS)
            if attempt:
                hdrs['User-Agent'] = HEADERS['User-Agent'].replace(
                    'Chrome/126', 'Chrome/12%d' % (5 + attempt))
                notes.append('临时拒绝，换新会话重试 %d/%d'
                             % (attempt, MAX_CTX_REBUILD))
            r = requests.post(API, data=_payload(cfg, _weeks_needed(dates[-1])),
                              headers=hdrs, timeout=TIMEOUT)
            text = r.text
            if is_transient_http_failure(r.status_code, text):
                if attempt < MAX_CTX_REBUILD:
                    continue
                notes.append(resilience.exhausted_note(
                    '海南航空', dates[0], r.status_code, attempt))
                break
            if r.status_code != 200:
                notes.append('海南航空官网接口 HTTP %d' % r.status_code)
                break
            try:
                js = r.json()
            except Exception:
                notes.append('海南航空官网返回非 JSON（HTTP %d）' % r.status_code)
                break
            if attempt:
                notes.append('重试 %d 次后恢复' % attempt)
            break
        if js is None:
            return offers, '；'.join(notes) or '无数据'
        rows = js.get('LowPriceFlights') or []
        seen = set()
        for it in rows:
            d = (it.get('DateValue') or '')[:10]
            try:
                price = float(it.get('Price') or 0)
            except (TypeError, ValueError):
                continue
            if d not in want or price <= 0 or d in seen:
                continue
            seen.add(d)
            offers.append({
                'date': d,
                'price': price,
                'airline': 'HU',
                'flight_no': '',
                'transfers': 0,
                'dep_time': '',
                'duration_min': 0,
                'gate': '海南航空官网低价日历',
                'whitelisted': True,
                'source': NAME,
                'url': HOME,
            })
        notes.append('官网低价日历 %d 天（窗口 %s~%s）'
                     % (len(offers), dates[0], dates[-1]))
    except Exception as e:
        notes.append('异常 %s：%s' % (type(e).__name__, str(e)[:100]))
    return offers, '；'.join(notes) or '无数据'
