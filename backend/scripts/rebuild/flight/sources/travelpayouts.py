# -*- coding: utf-8 -*-
"""Travelpayouts（Aviasales）聚合报价渠道。

为什么选它：唯一一个**免费、有官方文档、无需签约**就能按航线+月份批量取价的
接口，一次请求覆盖整个月的每日最低价，正好匹配"30 天出行窗口"的盯盘需求。

用哪个端点（踩过坑，别再改回去）：
  - `/v1/prices/cheap` 返回的是 `data[目的地][序号]`，**不按日期索引**，
    而且每条只给一个代表报价，无法做"逐日盯价"，不要用；
  - `/aviasales/v3/prices_for_dates` 返回**数组**，每条带 `departure_at` 精确到时刻，
    一次能拿整个月的逐日最低价 —— 用这个。

限制（必须知道）：
  - 价格来自其搜索引擎缓存，滞后几分钟到几小时，**不是实时下单价**；
  - 只覆盖"近 2–7 天被人搜过的日期"，所以整月里通常只有一部分日期有价，缺价属正常；
  - 龙江航空(LT)等小航司覆盖不全，靠多渠道互补；
  - 返回价通常已含税费，不含托运行李（用户无行李，口径吻合）；
  - 出价方(gate)多为境外 OTA（Aviakassa/OneTwoTrip/Kiwi），仅作比价参考，
    邮件里给的是国内 OTA 直达链接，下单以国内渠道复核为准。

航司白名单（重要）：
  这家渠道对每个出行日只返回"那条被缓存的最便宜报价"。如果直接整条过滤掉非目标航司，
  会把"国航 ¥800 / 南航 ¥950 同日"里唯一符合白名单的南航也一起丢掉。
  所以这里**分组各取最低**：
    - 白名单内每日最低 → whitelisted=True，正常参与判定；
    - 白名单外每日最低 → whitelisted=False，只作诊断（用来判断"是没票还是只有别家"）。
  同价时先比中转次数，再比白名单优先级（龙江 > 春秋 > 南航）。

配置：config.json -> sources.travelpayouts.token
"""
import datetime

import requests

import airlines as AL
from . import is_connection

NAME = 'travelpayouts'
API = 'https://api.travelpayouts.com/aviasales/v3/prices_for_dates'
DEEPLINK = 'https://www.aviasales.ru'
TIMEOUT = 25
PAGE_SIZE = 1000


def _allow(cfg):
    """白名单（大写）；空列表表示不限制航司。"""
    return [str(c).strip().upper()
            for c in ((cfg.get('airlines') or {}).get('only') or []) if str(c).strip()]


def ready(cfg):
    token = ((cfg.get('sources', {}).get(NAME) or {}).get('token') or '').strip()
    if not token:
        return False, '未配置 token（在 travelpayouts.com 免费注册后填入 config.json）'
    if len(token) < 16:
        return False, 'token 长度异常（%d 位），可能复制不全' % len(token)
    return True, ''


def _months(dates):
    out = []
    for d in dates:
        m = d[:7]
        if m not in out:
            out.append(m)
    return out


def fetch(cfg, dates):
    """返回 (offers, note)。offers 里每个出行日最多一条（该日最便宜）。"""
    ok, why = ready(cfg)
    if not ok:
        return [], why
    s = cfg['sources'][NAME]
    headers = {'X-Access-Token': s['token'].strip(), 'Accept': 'application/json'}
    want = set(dates)
    offers, notes = [], []
    dropped_conn = 0
    for mon in _months(dates):
        params = {'origin': cfg['route']['from'], 'destination': cfg['route']['to'],
                  'departure_at': mon, 'one_way': 'true',
                  'currency': s.get('currency', 'CNY'),
                  'limit': PAGE_SIZE, 'sorting': 'price', 'page': 1}
        if s.get('market'):
            params['market'] = s['market']
        try:
            r = requests.get(API, params=params, headers=headers, timeout=TIMEOUT)
        except Exception as e:
            notes.append('%s 请求失败 %s' % (mon, type(e).__name__))
            continue
        if r.status_code == 401:
            return offers, 'token 无效（401），请在个人资料页重新复制'
        if r.status_code == 429:
            notes.append('%s 触发频率限制' % mon)
            continue
        if r.status_code != 200:
            notes.append('%s HTTP %d' % (mon, r.status_code))
            continue
        try:
            js = r.json()
        except Exception:
            notes.append('%s 返回非 JSON' % mon)
            continue
        if not js.get('success'):
            notes.append('%s 返回失败 %s' % (mon, str(js.get('error'))[:60]))
            continue

        best, seen, raw = {}, 0, 0
        allow = _allow(cfg)
        best_in, best_off = {}, {}
        n_in, n_off = 0, 0
        for it in (js.get('data') or []):
            dep = (it.get('departure_at') or '')[:10]
            try:
                price = float(it.get('price') or 0)
            except (TypeError, ValueError):
                continue
            if not dep or price <= 0:
                continue
            raw += 1
            if dep not in want:
                continue
            seen += 1
            code = (it.get('airline') or '').upper()
            ok = (not allow) or (code in allow)
            tgt = best_in if ok else best_off
            if ok:
                n_in += 1
            else:
                n_off += 1
            transfers = it.get('transfers') or 0
            # 2026-12-16 用户要求：只看直飞/经停，不要中转。抓取源头就剔除，
            # 不让中转票进 best（也避免它把直飞/经停的同日期低价挤掉）。
            if is_connection({'transfers': transfers}):
                dropped_conn += 1
                continue
            # 同价先比中转次数（此处恒为 0），再比白名单优先级（龙江 > 春秋 > 南航）
            cov = (price, transfers, AL.rank(allow, code) if ok else 99)
            cur = tgt.get(dep)
            if cur is None or cov < cur[0]:
                tgt[dep] = (cov, it, transfers)
        for dep, (cov, it, transfers) in best_in.items():
            best[dep] = (cov[0], transfers, it, True)
        for dep, (cov, it, transfers) in best_off.items():
            if dep not in best:            # 白名单内有价就不必再看别家
                best[dep] = (cov[0], transfers, it, False)
        for dep, (price, transfers, it, wl) in best.items():
            link = it.get('link') or ''
            offers.append({
                'date': dep,
                'price': price,
                'airline': it.get('airline') or '',
                'flight_no': str(it.get('flight_number') or ''),
                'transfers': transfers,
                'dep_time': (it.get('departure_at') or '')[11:16],
                'duration_min': it.get('duration') or it.get('duration_to') or 0,
                'gate': it.get('gate') or '',
                'whitelisted': wl,
                'source': NAME,
                'url': (DEEPLINK + link) if link.startswith('/') else '',
            })
        if raw and not seen:
            notes.append('%s 有 %d 条但都在窗口外' % (mon, raw))
        elif allow:
            notes.append('%s 目标航司 %d 天 / 其他航司 %d 天（原始 %d 条）'
                         % (mon, len(best_in), len(best_off), raw))
        else:
            notes.append('%s 窗口内 %d 天（原始 %d 条）' % (mon, len(best), raw))
    if dropped_conn:
        notes.append('已剔除中转票 %d 条（只看直飞/经停）' % dropped_conn)
    return offers, '；'.join(notes) or '无数据'


def fetch_airline(cfg, dates, code):
    """A73 兜底专用（2026-12-01 南航 405 事故）：只取指定航司的每日最低价。

    与 fetch() 用同一 API / 同一价格口径，但**不改 fetch() 的正常行为**——
    正常 fetch 每个出行日只返回"白名单内最低一条"，南航官网挂掉后，若那天
    龙江/春秋更低，南航那条就被屏蔽了，兜底就取不到。本函数绕过这层屏蔽，
    单独把 code 航司的报价抓回来补位。

    调用方必须遵守两条（用户拍板）：
      1. 兜底数据只加进报价池，绝不修改官网渠道的 status —— 降级横幅照常显示；
      2. 只作补位，不替代官网源（A14：聚合不得成为唯一源）。
    """
    code = (code or '').strip().upper()
    ok, why = ready(cfg)
    if not ok:
        return [], why
    s = cfg['sources'][NAME]
    headers = {'X-Access-Token': s['token'].strip(), 'Accept': 'application/json'}
    want = set(dates)
    offers, notes = [], []
    dropped_conn = 0
    for mon in _months(dates):
        params = {'origin': cfg['route']['from'], 'destination': cfg['route']['to'],
                  'departure_at': mon, 'one_way': 'true',
                  'currency': s.get('currency', 'CNY'),
                  'limit': PAGE_SIZE, 'sorting': 'price', 'page': 1}
        if s.get('market'):
            params['market'] = s['market']
        try:
            r = requests.get(API, params=params, headers=headers, timeout=TIMEOUT)
        except Exception as e:
            notes.append('%s 请求失败 %s' % (mon, type(e).__name__))
            continue
        if r.status_code != 200:
            notes.append('%s HTTP %d' % (mon, r.status_code))
            continue
        try:
            js = r.json()
        except Exception:
            notes.append('%s 返回非 JSON' % mon)
            continue
        if not js.get('success'):
            notes.append('%s 返回失败' % str(js.get('error'))[:60])
            continue
        best = {}
        for it in (js.get('data') or []):
            dep = (it.get('departure_at') or '')[:10]
            if dep not in want or (it.get('airline') or '').upper() != code:
                continue
            try:
                price = float(it.get('price') or 0)
            except (TypeError, ValueError):
                continue
            if price <= 0:
                continue
            transfers = it.get('transfers') or 0
            # 2026-12-16：兜底同样不抓中转（与 fetch 同口径）
            if is_connection({'transfers': transfers}):
                dropped_conn += 1
                continue
            cov = (price, transfers)
            cur = best.get(dep)
            if cur is None or cov < cur[0]:
                best[dep] = (cov, it, transfers)
        for dep, (cov, it, transfers) in best.items():
            link = it.get('link') or ''
            offers.append({
                'date': dep,
                'price': cov[0],
                'airline': code,
                'flight_no': str(it.get('flight_number') or ''),
                'transfers': transfers,
                'dep_time': (it.get('departure_at') or '')[11:16],
                'duration_min': it.get('duration') or it.get('duration_to') or 0,
                'gate': '聚合兜底·官网不可用',
                'whitelisted': True,
                'source': NAME,
                'url': (DEEPLINK + link) if link.startswith('/') else '',
            })
        notes.append('%s %s %d 天' % (mon, code, len(best)))
    if dropped_conn:
        notes.append('已剔除中转票 %d 条（只看直飞/经停）' % dropped_conn)
    return offers, '；'.join(notes) or '无数据'
