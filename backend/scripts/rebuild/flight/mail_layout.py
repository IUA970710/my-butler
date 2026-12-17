# -*- coding: utf-8 -*-
"""邮件正文渲染（手机优先）。

设计约束：
1. QQ 邮箱 / 手机客户端会压缩宽表——8 列一定被挤成竖排单字，所以**不用宽表**，
   改成"一天一张卡片"的单列布局，屏幕再窄也只是卡片变高，不会错位。
2. 邮件客户端普遍不支持 flex / grid / <style> 里的类选择器，因此全部用
   table + 内联样式，按钮也用 table 单元格排布（Outlook 不支持 margin-left）。
3. 每张卡片必须回答"去哪买"：航司中文名 + 航班号 + 官网购票按钮 + 携程比价按钮。
"""


import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                'guard'))
import mailkit as MK      # noqa: E402  项目统一的邮件零件与校验

esc = MK.esc


_btn = MK.btn      # 按钮样式统一由 mailkit 提供，改一处三封邮件同时生效


def leg_line(r):
    """一行拼出「经停/中转 1 次 · 08:15 起飞 · 4 小时 20 分」。"""
    parts = [r.get('leg') or '']
    t = (r.get('dep_time') or '').strip()
    if t:
        parts.append('%s 起飞' % t)
    m = int(r.get('dur_min') or 0)
    if m >= 60:
        parts.append('%d 小时 %d 分' % (m // 60, m % 60))
    elif m > 0:
        parts.append('%d 分钟' % m)
    return ' · '.join(p for p in parts if p)


def card(airlines, sources, cfg, r, week):
    """单张出行日卡片。

    价格口径：大字显示**含税总价**（票价 + 基建燃油），下面一行拆给他看，
    避免"看到 1346 以为是全部，结账发现多 190"这种落差。
    """
    import datetime as _dt

    code = (r.get('airline') or '').upper()
    name, site, low = airlines.info(code)
    raw_no = (r.get('flight_no') or '').strip().upper()
    no = raw_no if raw_no.startswith(code) else (code + raw_no)   # 渠道只给数字时补上航司代码
    lv = r.get('level') or 'none'
    bar = {'buy': '#c0392b', 'watch': '#e0a020', 'none': '#dadce0'}.get(lv, '#dadce0')
    pc = {'buy': '#c0392b', 'watch': '#8a5a00', 'none': '#202124'}.get(lv, '#202124')

    total = int(r.get('total') or r.get('price') or 0)
    fare = int(r.get('fare') or r.get('price') or 0)
    fee = int(r.get('fee') or max(0, total - fare))

    d = _dt.date.fromisoformat(r['date'])
    links = sources.build_urls(cfg, r['date'])
    buy_href = site or links.get('携程')
    buy_text = ('去%s官网' % name) if site else '去携程搜这天'
    cmp_href = links.get('携程')

    # 判定 / 距离线 / 预算
    extra = []
    if r.get('line'):
        extra.append('触发线 ¥%d' % r['line'])
    if lv == 'none' and r.get('level_label') not in (None, '—', ''):
        extra.append(r['level_label'])      # 已达标时上方 badge 已说明，不重复
    if r.get('last_chance'):
        extra.append('<b style="color:#c0392b">最后机会</b>')
    elif r.get('refund_window'):
        extra.append('回流窗口')

    badge = ''
    if lv == 'buy':
        badge = ('<span style="display:inline-block;padding:2px 8px;background:#fdecea;'
                 'color:#c0392b;font-size:12px;border-radius:10px">立即购入</span>')
    elif lv == 'watch':
        badge = ('<span style="display:inline-block;padding:2px 8px;background:#fff4e0;'
                 'color:#8a5a00;font-size:12px;border-radius:10px">可以关注</span>')

    # 放出概率：同一条线上龙江最容易放特价，南航最稳但最少放
    lk, lkc, lkn = airlines.lucky(code)

    # 2026-11-29 机会榜点击跳转：每张卡片带稳定锚点 id="card-YYYY-MM-DD"，
    # 机会榜整行 <a href="#card-日期"> 点击后 WebView 原生滚动定位到此卡片。
    return (
        '<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" '
        'id="card-%s" '
        'style="border-collapse:separate;margin:0 0 12px;background:#ffffff;'
        'border:1px solid #e8eaed;border-left:4px solid %s;border-radius:10px">'
        '<tr><td style="padding:14px 14px 12px">'

        '<table role="presentation" width="100%%" cellpadding="0" cellspacing="0"><tr>'
        '<td valign="top" style="font-family:-apple-system,Segoe UI,Microsoft YaHei,sans-serif">'
        '<div style="font-size:16px;font-weight:700;color:#202124;line-height:1.25">'
        '%s <span style="font-weight:400;color:#5f6368">周%s</span> %s</div>'
        '<div style="font-size:12px;color:#80868b;margin-top:3px">%d 天后出发</div>'
        '</td>'
        '<td valign="top" align="right" style="white-space:nowrap;font-family:'
        '-apple-system,Segoe UI,Microsoft YaHei,sans-serif">'
        '<div style="font-size:24px;font-weight:700;color:%s;line-height:1.15">¥%d</div>'
        '<div style="font-size:11px;color:#5f6368;margin-top:1px">含税总价</div>'
        '<div style="font-size:12px;color:#9aa0a6;margin-top:1px">票价 %d + 燃油 %d</div>'
        '</td></tr></table>'

        '<div style="height:1px;background:#f1f3f4;margin:12px 0"></div>'

        '<div style="font-size:14px;color:#202124;line-height:1.55;font-family:'
        '-apple-system,Segoe UI,Microsoft YaHei,sans-serif">'
        '<b>%s</b>%s</div>'
        '<div style="font-size:12px;color:%s;line-height:1.6;margin-top:2px">'
        '放出概率 %s%s</div>'
        '<div style="font-size:13px;color:#5f6368;line-height:1.55;margin-top:3px">%s</div>'
        '%s'

        '<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" '
        'style="margin-top:12px"><tr>'
        '<td width="52%%" style="padding-right:6px">%s</td>'
        '<td width="48%%" style="padding-left:6px">%s</td>'
        '</tr></table>'

        '</td></tr></table>'
        % (r['date'], bar,
           esc(r['date'][5:]), week, badge,
           r['days'], pc, total, fare, fee,
           esc(name + ('（廉航）' if low else '')),
           (' ' + esc(no)) if no else '',
           lkc, lk, (' · ' + esc(lkn)) if lkn else '',
           esc(leg_line(r)),
           ('<div style="font-size:12px;color:#80868b;margin-top:6px;line-height:1.6">%s</div>'
            % ' · '.join(extra)) if extra else '',
           _btn(buy_href, buy_text, True),
           _btn(cmp_href, '携程比价', False)))
