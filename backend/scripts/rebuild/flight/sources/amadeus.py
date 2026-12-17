# -*- coding: utf-8 -*-
"""Amadeus 官方自助 API 渠道（备用）。

用的是 Flight Cheapest Date Search：一次请求就能拿到一段日期区间内每天的最低价，
比自己按天查 Flight Offers 省几十倍调用量。

现状：本机网络到 test.api.amadeus.com 不可达（代理拦截），所以默认关闭；
若换网络或拿到 production key，填 client_id/client_secret 并置 enabled=true 即可。

配置：config.json -> sources.amadeus.{client_id, client_secret, host}
"""
import requests

NAME = 'amadeus'
DEFAULT_HOST = 'https://test.api.amadeus.com'
TIMEOUT = 25


def _s(cfg):
    return cfg.get('sources', {}).get(NAME) or {}


def ready(cfg):
    s = _s(cfg)
    if not s.get('enabled'):
        return False, '未启用'
    if not s.get('client_id') or not s.get('client_secret'):
        return False, '缺少 client_id / client_secret'
    return True, ''


def _token(cfg):
    s = _s(cfg)
    host = s.get('host') or DEFAULT_HOST
    r = requests.post('%s/v1/security/oauth2/token' % host, timeout=TIMEOUT, data={
        'grant_type': 'client_credentials',
        'client_id': s['client_id'], 'client_secret': s['client_secret']})
    r.raise_for_status()
    return host, r.json()['access_token']


def fetch(cfg, dates):
    ok, why = ready(cfg)
    if not ok:
        return [], why
    try:
        host, token = _token(cfg)
    except Exception as e:
        return [], '取 token 失败 %s' % type(e).__name__
    params = {'origin': cfg['route']['from'], 'destination': cfg['route']['to'],
              'departureDate': '%s--%s' % (dates[0], dates[-1]),
              'oneWay': 'true', 'currency': 'CNY', 'viewBy': 'DATE'}
    try:
        r = requests.get('%s/v1/shopping/flight-dates' % host, params=params, timeout=TIMEOUT,
                         headers={'Authorization': 'Bearer %s' % token})
        js = r.json()
    except Exception as e:
        return [], '查询失败 %s' % type(e).__name__
    offers = []
    for it in js.get('data') or []:
        try:
            day = it['departureDate']
            price = (it.get('price') or {}).get('total')
            if day in dates and price:
                offers.append({'date': day, 'price': float(price),
                               'airline': '', 'flight_no': '', 'transfers': None,
                               'source': NAME, 'url': ''})
        except Exception:
            continue
    return offers, '命中 %d 天' % len(offers)
