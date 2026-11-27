# -*- coding: utf-8 -*-
"""春秋航空官网低价趋势渠道（2026-11-27 用户授权复用官网方法接入）。

数据源：官网机票搜索页真实调用的公开接口
  POST https://www.ch.com/Flights/MinPriceTrends
  表单参数（已抓包核对，2026-11-27）：
    Departure=SZX&DepartureDate=&Arrival=HRB&Currency=0&SType=01
    IsIJFlight=false&Days=-1&IfRet=false&ActId=0&IsReturn=false
    BeginDate=...&EndDate=...&IsShowTaxprice=false
    SpecTravTypeId=&IsEmployee=false&IsJC=false&IsBg=false&IsUM=false

实测：深圳→哈尔滨 12-10 票面 ¥780（2026-11-27 抓包），覆盖整段窗口 67 天。
价格口径：IsShowTaxprice=false → 返回票面价，系统统一再加 190 基建燃油。
依赖：requests 即可（无需浏览器会话），失败优雅降级，不影响其他渠道。
"""
import requests

NAME = 'spring'
API = 'https://www.ch.com/Flights/MinPriceTrends'
HOME = 'https://www.ch.com/'
TIMEOUT = 25
HEADERS = {
    'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/126.0 Safari/537.36'),
    'Referer': HOME,
    'X-Requested-With': 'XMLHttpRequest',
    'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
    'Accept': '*/*',
}


def ready(cfg):
    s = (cfg.get('sources', {}).get(NAME) or {})
    if s.get('enabled') is False:
        return False, '配置 disabled'
    return True, ''


def _payload(cfg, dates):
    return {
        'Departure': cfg['route']['from'],
        'DepartureDate': '',
        'Arrival': cfg['route']['to'],
        'Currency': '0',
        'SType': '01',
        'IsIJFlight': 'false',
        'Days': '-1',
        'IfRet': 'false',
        'ActId': '0',
        'IsReturn': 'false',
        'BeginDate': dates[0],
        'EndDate': dates[-1],
        'IsShowTaxprice': 'false',
        'SpecTravTypeId': '',
        'IsEmployee': 'false',
        'IsJC': 'false',
        'IsBg': 'false',
        'IsUM': 'false',
    }


def fetch(cfg, dates):
    """返回 (offers, note)。offer.price = 票面价（系统统一再加 190）。"""
    ok, why = ready(cfg)
    if not ok:
        return [], why
    if not dates:
        return [], '窗口无日期'
    want = set(dates)
    offers, notes = [], []
    try:
        r = requests.post(API, data=_payload(cfg, dates), headers=HEADERS,
                          timeout=TIMEOUT)
        if r.status_code != 200:
            return [], '春秋官网接口 HTTP %d' % r.status_code
        js = r.json()
        if str(js.get('Code')) not in ('0', 'None', ''):
            return [], '春秋官网返回错误：%s' % str(js.get('Code'))[:40]
        seen = set()
        for it in (js.get('PriceTrends') or []):
            d = (it.get('Date') or '')[:10]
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
                'airline': '9C',
                'flight_no': '',
                'transfers': 0,
                'dep_time': '',
                'duration_min': 0,
                'gate': '春秋官网低价日历',
                'whitelisted': True,
                'source': NAME,
                'url': HOME,
            })
        notes.append('官网低价日历 %d 天（窗口 %s~%s）'
                     % (len(offers), dates[0], dates[-1]))
    except Exception as e:
        notes.append('异常 %s：%s' % (type(e).__name__, str(e)[:100]))
    return offers, '；'.join(notes) or '无数据'
