# -*- coding: utf-8 -*-
"""机票监控 —— 报告 HTML 渲染 / 渠道健康 / 预算兜底提醒。

从 check.py 按职责抽出（不改变任何业务逻辑）。主文件 check.py re-export 本模块
全部公开符号，外部/守卫按 check.xxx 调用照常可用。

注意：IS_RETURN 由 check.apply_return_route 在启用返程时同步写入本模块，
使机会榜标题在返程报告里显示「回深日」而非「除夕」。
"""
import os
import sys
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'guard'))
sys.path.insert(0, os.path.dirname(ROOT))

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

import sources                                  # noqa: E402
import notify                                   # noqa: E402  (guard/notify.py)
import pricing                                  # noqa: E402
import scoring                                  # noqa: E402
import airlines                                 # noqa: E402

WEEK = '一二三四五六日'
# 返程标记：check.apply_return_route 会同步置 True（本模块只读）。
IS_RETURN = False


def log(msg):
    print('[%s] %s' % (datetime.datetime.now().strftime('%m-%d %H:%M:%S'), msg), flush=True)


def esc_air(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;')
def scope_line(cfg):
    """「龙江航空（高）· 春秋航空（中）· 南方航空（一般）」——白名单 + 放出概率。"""
    import airlines as AL
    only = [str(c).strip().upper()
            for c in ((cfg.get('airlines') or {}).get('only') or []) if str(c).strip()]
    if not only:
        return '不限航司'
    return ' · '.join('%s（%s）' % (AL.info(c)[0], AL.lucky(c)[0]) for c in only)
# A73：渠道掉线判定的**唯一口径**——横幅与兜底触发共用，避免两处关键词漂移。
# 注意：csair.py 重建会话失败时 note 里保留 "HTTP 405" 字样，必然命中 'HTTP '，
# 横幅照常亮起（用户拍板：失败时必须提示，兜底补数也不能把横幅洗白）。
OFFLINE_MARKERS = ('未安装', 'disabled', '异常', 'HTTP ', '未捕获', '不可用')


def channel_offline(note):
    """A73：渠道状态文本是否表示掉线。横幅与聚合兜底共用此判定。"""
    return any(k in str(note or '') for k in OFFLINE_MARKERS)
def channel_health(cfg, status):
    """A50：返回 (在线官网渠道名列表, 掉线渠道及原因)。

    设计意图：渠道降级允许发生，但**不允许静默**。调用方必须在报告顶部把掉线
    渠道显示出来——2026-11-30 事故就是云端没装 playwright，龙江/南航静默跳过，
    报告从头到尾只有春秋，用户却以为三家都在盯。

    A73（2026-12-01）：判定只看 status[渠道名]（官网源自身成败），**不看最终
    报价行数**。南航官网 405 后即使用聚合源兜底补上了 CZ 报价，status['csair']
    仍带 "HTTP 405" → 依旧判掉线 → 横幅照样显示。
    """
    _SRC_TO_AIRLINE = {'longjiang': 'LT', 'spring': '9C', 'csair': 'CZ',
                          'hainan': 'HU', 'loongair': 'GJ'}
    enabled = []
    for name, s in (cfg.get('sources') or {}).items():
        if name in ('travelpayouts', 'amadeus'):
            continue          # 聚合源/未启用备用源，不算"官网航司渠道"
        if (s or {}).get('enabled') is False:
            continue
        enabled.append(name)
    import airlines as AL
    online, offline = [], []
    for name in enabled:
        note = str(status.get(name, ''))
        if channel_offline(note):
            offline.append((AL.info(_SRC_TO_AIRLINE.get(name, ''))[0] or name, note))
        else:
            online.append(name)
    return online, offline
def channel_health_html(cfg, status):
    """A50：报告顶部的渠道健康横幅；全部在线时返回空串。"""
    _online, offline = channel_health(cfg, status)
    if not offline:
        return ''
    import airlines as AL
    enabled = [n for n, s in (cfg.get('sources') or {}).items()
               if n not in ('travelpayouts', 'amadeus') and (s or {}).get('enabled') is not False]
    names = '、'.join(n for n, _ in offline)
    # A242：诚实披露兜底结果——旧文案只说"可能漏掉更低票价"，用户下拉刷新
    # 看到横幅仍在却不知原因。逐家列出官网失败原因 + 兜底是否补到票，让"为什么
    # 还是降级"可自解释；刷新只重读报告不改变渠道可达性，不在文案里制造误解。
    src_to_code = {'longjiang': 'LT', 'spring': '9C', 'csair': 'CZ',
                   'hainan': 'HU', 'loongair': 'GJ'}
    details = []
    for disp, note in offline:
        code = ''
        for src, c in src_to_code.items():
            if c and (disp == AL.info(c)[0] or src in disp):
                code = c
                break
        fb_key = 'travelpayouts_fallback_%s' % (code or '').lower()
        fb = str(status.get(fb_key, ''))
        fb_note = ''
        if fb:
            import re as _re
            m = _re.search(r'(\d+)\s*条', fb)
            cnt = int(m.group(1)) if m else 0
            fb_note = '；兜底已补 %d 条' % cnt if cnt else '；兜底也无该航司报价'
        details.append('%s（官网失败%s）' % (disp, fb_note))
    detail_html = '<br>'.join(details)
    return (
        '<div style="background:#fff4e5;border:1px solid #f0a500;border-left:4px solid #f0a500;'
        'border-radius:8px;padding:10px 12px;margin:0 0 14px;font-size:13px;line-height:1.7;'
        'color:#7a4b00">'
        '<b>渠道降级提醒：%d/%d 家航司官网渠道不可用（%s）</b><br>'
        '%s<br>'
        '本报告可能漏掉更低票价，请以航司官网复核后再决策。'
        '刷新只重读已生成报告、不会重新抓价，渠道恢复以报告更新时间为准。'
        '</div>' % (len(offline), len(enabled), names, detail_html)
    )
def _opportunity_html(cfg, rows):
    """机会评分榜（A4 排版铁律：inline style + table，禁 <style>/grid）。

    只展示带 opportunity 字段的达标票；无评分数据时返回空串（向后兼容）。
    """
    top = [r for r in rows if r.get('opportunity')]
    if not top:
        return ''
    top = sorted(top, key=lambda r: -r['opportunity']['score'])[:5]
    eve = scoring.eve_of(cfg).isoformat()
    head = ('<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" '
            'style="border-collapse:collapse;margin:0 0 14px;background:#f8f9fa;'
            'border-radius:10px;padding:12px"><tr><td style="font-size:13px;font-weight:600;'
            'color:#202124;padding:4px 4px 8px">机会榜 <span style="font-weight:400;'
            'color:#5f6368">（距%s %s · 越近越便宜分越高）</span>'
            # A45：静态「回到顶部」按钮已移除——改由 APP 层 ReportTheme 统一注入
            # 悬浮按钮（仅长报告页下拉约一屏后出现，回到页首隐藏），三份报告通用。
            # 报告生成器同时供邮件使用，禁止在此塞 web 专用交互。
            '</td></tr>' % ('回深日' if IS_RETURN else '除夕', eve))
    import airlines as AL
    parts = [head]
    for r in top:
        o = r['opportunity']
        color = '#c0392b' if o['level'] == 'strong' else '#5f6368'
        # 2026-11-29 用户拍板：机会榜每行显示航司 + 机会分即可；
        # 时间/价格/突破等算法明细后台留存，APP 页面不再展示。
        airline_name = AL.info(r.get('airline'))[0] or '—'
        # 整行做成页内锚点，点击滚动定位到该日期的航班卡片（APP WebView 原生支持 #anchor）。
        parts.append(
            '<tr><td style="padding:6px 4px;border-top:1px solid #e8eaed;font-size:13px">'
            '<a href="#card-%s" style="text-decoration:none;color:inherit;display:block">'
            '<span style="color:#202124">%s · 含税 ¥%d · %s</span>'
            '<span style="float:right;color:%s;font-weight:600">机会分 %.1f</span>'
            '</a></td></tr>' % (r['date'], r['date'][5:], r['total'],
                                airline_name, color, o['score']))
    return ''.join(parts) + '</table>'
def quote_audit_line(quote_counts, shown):
    """A123：生成「抓到多少 / 展示多少 / 其余折叠」的报告自解释行。

    只陈述事实，不替用户判断"有没有漏抓"；无计数时返回空串，报告与改动前逐字一致。
    """
    if not quote_counts:
        return ''
    try:
        shown = int(shown)
        total = max(int(quote_counts.get('total', 0)), shown)  # 防御：抓到数不该少于展示数
        folded = total - shown
        return (
            '<div style="margin-top:10px;font-size:12px;color:#5f6368;line-height:1.7">'
            '本轮抓到 <b>%d</b> 条报价，页面按日期只展示最低 1 家（<b>%d</b> 条），'
            '其余 <b>%d</b> 条已抓取、因非当日最低未展示 —— 非漏抓。'
            '</div>' % (total, shown, folded))
    except (TypeError, ValueError):
        return ''


# A351（2026-12-26 用户拍板重点盯价）：2027-01-12 深圳→哈尔滨 龙江航空，
# 含税跌破 ¥1000 时在机票监控页顶部给醒目专项提醒。
WATCH_DATE = '2027-01-12'
WATCH_AIRLINE = 'LT'
WATCH_PRICE_BELOW = 1000


def watch_alert_from_offers(cfg, offers=None, rows=None):
    """从本轮原始报价精确盯 LT 2027-01-12 含税是否跌破 ¥1000。

    必须基于原始 offers（按日期择优后的 rows 可能只留当日最低航司，会漏掉
    龙江不是当日最低但自身已跌破 ¥1000 的情况）。含税口径与 pricing.budget
    一致（票面价 + 单段机建燃油），绝不另造税费算法。
    """
    if IS_RETURN or str((cfg.get('route') or {}).get('to') or '') != 'HRB':
        return None
    fee = int(pricing.budget(cfg)['fee'])
    best = None
    for o in (offers or []):
        if str(o.get('date') or '') != WATCH_DATE or str(o.get('airline') or '') != WATCH_AIRLINE:
            continue
        try:
            fare = int(round(float(o.get('price'))))
        except (TypeError, ValueError):
            continue
        total = fare + fee
        if total >= WATCH_PRICE_BELOW:
            continue
        if best is None or total < best['total']:
            best = {'date': WATCH_DATE, 'airline': WATCH_AIRLINE, 'fare': fare,
                    'total': total, 'fee': fee,
                    'flight_no': str(o.get('flight_no') or '').strip(),
                    'dep_time': str(o.get('dep_time') or '').strip(),
                    'source': str(o.get('source') or '')}
    if best is not None:
        return best
    # 仅传 rows 的兼容路径（老调用/单测）：rows 的 total 已是权威含税价。
    for r in (rows or []):
        if (str(r.get('date') or '') == WATCH_DATE
                and str(r.get('airline') or '') == WATCH_AIRLINE
                and int(r.get('total') or 0) < WATCH_PRICE_BELOW):
            return {'date': WATCH_DATE, 'airline': WATCH_AIRLINE,
                    'fare': int(r.get('fare') or 0), 'total': int(r['total']),
                    'fee': int(r.get('fee') or 0),
                    'flight_no': str(r.get('flight_no') or '').strip(),
                    'dep_time': str(r.get('dep_time') or '').strip(),
                    'source': str(r.get('source') or '')}
    return None


def watch_alert_html(cfg, watch_hit):
    """跌破目标价时的前端醒目专项提醒横幅（A4：inline style + table，禁 <style>/grid）。"""
    if not watch_hit:
        return ''
    import airlines as AL
    name, site, _ = AL.info(watch_hit.get('airline'))
    flight = (' · ' + watch_hit['flight_no']) if watch_hit.get('flight_no') else ''
    dep = (' · ' + watch_hit['dep_time']) if watch_hit.get('dep_time') else ''
    link = ('<a href="%s" style="color:#fff;text-decoration:underline;font-weight:700">' % site +
            '去%s官网复核下单 ›</a>' % name) if site else ''
    return (
        '<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" '
        'style="border-collapse:separate;border-spacing:0 0;margin:0 0 14px;'
        'background:#c0392b;border:2px solid #f1c40f;border-radius:10px;overflow:hidden">'
        '<tr><td style="padding:14px 16px;color:#fff;font-family:-apple-system,'
        'BlinkMacSystemFont,Microsoft YaHei,sans-serif;line-height:1.7">'
        '<div style="font-size:16px;font-weight:800;letter-spacing:.5px">'
        '★ 专项盯价命中 · 龙江航空跌破 ¥%d ★</div>'
        '<div style="font-size:14px;margin-top:6px">%s <b>%s</b> 出发含税 '
        '<b style="font-size:20px">¥%d</b>（票面 ¥%d + 机建燃油 ¥%d）%s%s</div>'
        '<div style="font-size:12px;opacity:.95;margin-top:6px">'
        '已达到你设定的重点盯价目标（&lt;¥%d），建议尽快核对余票下单。%s</div>'
        '</td></tr></table>'
    ) % (WATCH_PRICE_BELOW, WATCH_DATE, name, watch_hit['total'], watch_hit['fare'],
         watch_hit['fee'], flight, dep, WATCH_PRICE_BELOW, link)


def body_html(cfg, rows, status, gap_note, dyn_note='', quote_counts=None, watch_hit=None):
    """手机优先的邮件正文：单列卡片，每张卡片自带航司与购票入口。"""

    import airlines as AL
    import mail_layout as ML

    b = pricing.budget(cfg)
    lo = min(r['total'] for r in rows)
    lo_row = next(r for r in rows if r['total'] == lo)
    lo_name, lo_site, lo_low = AL.info(lo_row.get('airline'))
    buy_lo = lo_site or sources.build_urls(cfg, lo_row['date']).get('携程')

    ota = sources.build_urls(cfg, rows[0]['date'])
    ota_line = ' · '.join('<a href="%s" style="color:#1a73e8;text-decoration:none">%s</a>'
                          % (v, k) for k, v in ota.items())
    src = '<br>'.join('%s：%s' % (k, v) for k, v in status.items())
    # A123：报告自解释「抓到/展示/折叠」，不影响判定与通知；无计数则与改动前逐字一致
    audit_line = quote_audit_line(quote_counts, len(rows))

    cards = ''.join(ML.card(AL, sources, cfg, r,
                            WEEK[datetime.date.fromisoformat(r['date']).weekday()])
                    for r in rows)

    return (
        # 最外层必须自带背景：卡片间 12~14px 的间隙若透明，手机邮件客户端会露出白底，
        # 深灰卡片之间就会夹出一道道白边。用 #f4f6fa（retheme→bg_page）跟主题走。
        '<div style="font-family:-apple-system,BlinkMacSystemFont,Segoe UI,'
        'Microsoft YaHei,sans-serif;color:#202124;max-width:640px;'
        'background:#f4f6fa;padding:14px;-webkit-text-size-adjust:100%">'

        # A351：用户专项盯价命中置顶，优先于渠道降级横幅。
        + watch_alert_html(cfg, watch_hit)

        # A50：渠道降级必须显式可见，禁止只剩单源还让用户以为三家都在盯。
        + channel_health_html(cfg, status)

        # 概览
        + '<div style="background:#f8f9fa;border-radius:10px;padding:14px;margin-bottom:14px">'
          '<div style="font-size:15px;font-weight:700">%s → %s</div>'
          '<div style="font-size:12px;color:#5f6368;margin-top:4px">%s ~ %s · 1 人无托运行李</div>'
          '<div style="font-size:13px;color:#202124;margin-top:8px;line-height:1.7">'
          '预算 <b>含税 ≤¥%d</b>（票价 ≤¥%d，含 ¥%d 机建燃油，硬底线）<br>'
          '只看 <b>%s</b></div>'
          '<div style="font-size:14px;margin-top:10px;line-height:1.6">'
          '共 <b>%d</b> 天有目标航司报价，最低含税 <b style="color:#c0392b">¥%d</b>'
          '<span style="color:#5f6368">（%s · %s）</span></div>'
          '</div>' % (cfg['route']['from_city'], cfg['route']['to_city'],
                      cfg['window']['start'], cfg['window']['end'],
                      b['total_max'], b['fare_cap'], b['fee'], esc_air(scope_line(cfg)),
                      len(rows), lo, lo_row['date'][5:], esc_air(lo_name))

        # 演练横幅 / 补跑提示
        + ('<div style="background:#fff4e5;border-left:4px solid #e67e22;padding:10px 12px;'
           'border-radius:6px;margin-bottom:14px;font-size:13px;line-height:1.6">%s</div>'
           % gap_note if gap_note else '')

        # 2026-11-28 机会评分榜：越近除夕+越便宜+比基准更晚更便宜 → 分越高
        + _opportunity_html(cfg, rows)

        + cards

        # 规则说明
        + ('<div style="margin-top:6px;font-size:12px;color:#5f6368;line-height:1.75">'
           '<div style="font-size:13px;font-weight:600;color:#202124;margin-bottom:6px">怎么判定</div>'
           '第一道是预算闸：票价 + ¥%d 机建燃油（机建¥50+燃油¥150，按航段）&gt; ¥%d 一律不看，'
           '「最后机会」也不突破——宁可等，也不推超预算的票。<br>'
           '第二道是触发线：随剩余天数和行情浮动，且永远夹在预算内；'
           '越早要求越严，越临近越接近预算顶。低于触发线为「可以关注」，'
           '低于其九折为「立即购入」。'
           '</div>' % (b['fee'], b['total_max']))
        + ('<div style="font-size:12px;color:#80868b;line-height:1.7;margin-top:2px">'
           '当前：%s</div>' % dyn_note if dyn_note else '')

        + '<div style="margin-top:12px;font-size:12px;color:#5f6368;line-height:1.75">'
          '<div style="font-size:13px;font-weight:600;color:#202124;margin-bottom:6px">比价入口</div>'
        + ota_line + '</div>'

        + audit_line
        + '<div style="margin-top:12px;font-size:12px;color:#9aa0a6;line-height:1.7">'
          '数据源：%s<br>'
          '价格为渠道缓存（滞后几分钟到数小时），<b>下单前请点按钮进航司/平台复核</b>；'
          '本程序只提醒，不代下单。' % src
        + '</div>'
        + '</div>')
def budget_alert_html(cfg, rows, off_rows, status, days_left):
    """预算内无票的兜底提醒。

    只陈述事实（最低价多少、差多少），不给"建议购买"的口径——
    用户把 1000 定为硬底线，这封信的作用是让他知道"按现在的价，等到出发也不会有"，
    好提前决策（加预算 / 换交通方式 / 换日期），而不是被悄悄拖到没票可买。
    """
    import airlines as AL
    b = pricing.budget(cfg)
    WEEK_ = WEEK

    def brief(r):
        nm, site, _ = AL.info(r.get('airline'))
        no = (r.get('flight_no') or '').strip()
        code = (r.get('airline') or '').strip().upper()
        no = no if no.startswith(code) else (code + no)
        return ('%s 周%s · 含税 ¥%d（票价 ¥%d）· %s %s · %s'
                % (r['date'][5:], WEEK_[datetime.date.fromisoformat(r['date']).weekday()],
                   r['total'], r['fare'], nm, no, r.get('leg') or ''))

    wl_best = min(rows, key=lambda x: x['total']) if rows else None
    off_best = min(off_rows, key=lambda x: x['total']) if off_rows else None

    facts = []
    if wl_best:
        facts.append('目标航司当前最低：%s，比预算高 <b>¥%d</b>'
                     % (esc_air(brief(wl_best)), wl_best['total'] - b['total_max']))
    else:
        facts.append('目标航司（%s）在窗口内<b>一条报价都没有</b>。' % esc_air(scope_line(cfg)))
    if off_best and (not wl_best or off_best['total'] < wl_best['total']):
        nm, _, _ = AL.info(off_best.get('airline'))
        facts.append('其他航司更低：%s 含税 ¥%d（%s，不在你的白名单里）'
                     % (off_best['date'][5:], off_best['total'], esc_air(nm)))

    return (
        '<div style="font-family:-apple-system,BlinkMacSystemFont,Segoe UI,'
        'Microsoft YaHei,sans-serif;color:#202124;max-width:640px;'
        'background:#f4f6fa;padding:14px;-webkit-text-size-adjust:100%%">'
        '<div style="background:#fdecea;border-left:4px solid #c0392b;border-radius:8px;'
        'padding:14px;margin-bottom:14px">'
        '<div style="font-size:16px;font-weight:700;color:#c0392b">预算内一直没有票</div>'
        '<div style="font-size:13px;line-height:1.7;margin-top:6px">'
        '%s → %s · 出发窗口还剩 <b>%d</b> 天<br>'
        '预算上限：含税 ≤¥%d（票价 ≤¥%d）</div></div>'
        % (cfg['route']['from_city'], cfg['route']['to_city'], days_left,
           b['total_max'], b['fare_cap'])

        + '<div style="background:#f8f9fa;border-radius:10px;padding:14px;font-size:13px;'
          'line-height:1.9">'
        + '<br>'.join(facts)
        + '</div>'

        + '<div style="margin-top:14px;font-size:13px;line-height:1.85">'
          '<div style="font-weight:600;margin-bottom:4px">这不是推荐，只是提醒</div>'
          '按当前行情，继续等到出发大概率也不会出现 ≤¥%d 的票。你可以选：<br>'
          '① 不动，程序继续每天盯（真出现就立刻发信）；<br>'
          '② 放宽预算（改 config.json 的 budget.total_max，下次运行生效）；<br>'
          '③ 换日期 / 换交通方式（高铁、其他城市中转）。'
          '</div>' % b['total_max']

        + '<div style="margin-top:14px;font-size:12px;color:#9aa0a6;line-height:1.7">'
          '数据源：%s<br>价格为渠道缓存，仅供判断行情，不构成购买建议。'
          % '<br>'.join('%s：%s' % (k, v) for k, v in status.items())
        + '</div></div>')
def leg_of(transfers):
    """换乘次数 → 人话。2026-12-16 用户「只看直飞和经停，不要中转」：
    transfers=0 = 直飞或经停（同一航班号中途落地不换机）；>0 才是中转。
    中转票已在抓取/汇总层剔除，正常报告里只会显示"直飞/经停"。
    """
    n = transfers or 0
    if n <= 0:
        return '直飞/经停'
    return '中转 %s 次' % n


def light_rows(cfg, best):
    """报价 → 邮件行（不判级），给诊断/兜底提醒用。"""
    fee = pricing.budget(cfg)['fee']
    out = []
    for d, o in best.items():
        fare = int(round(o['price']))
        out.append({'date': d, 'fare': fare, 'price': fare, 'total': fare + fee,
                    'days': (datetime.date.fromisoformat(d) - datetime.date.today()).days,
                    'airline': o.get('airline') or '',
                    'flight_no': o.get('flight_no') or '',
                    'leg': leg_of(o.get('transfers')),
                    'level': 'none', 'level_label': '—',
                    'dep_time': o.get('dep_time') or '',
                    'dur_min': o.get('duration_min') or 0,
                    'last_chance': False})
    return out
def maybe_budget_alert(cfg, st, rows, off_rows, status, dry=False):
    """预算内无票的兜底提醒。返回 True 已发 / False 未触发 / 'FAIL' 发送失败。

    触发条件（全部满足才发）：
      1) notify.budget_alert.enabled
      2) 距出行窗口结束 ≤ days_before 天（默认 14）
      3) 目标航司当天报价里没有任何一条 ≤ 预算
      4) 距上次同类提醒超过 repeat_hours（默认 72 小时）
    目的不是"推票"，而是尽早把"按当前行情买不到"这件事摆到台面上。
    """
    na = cfg['notify'].get('budget_alert') or {}
    if not na.get('enabled', False):
        return False
    b = pricing.budget(cfg)
    if b['total_max'] <= 0:
        return False
    try:
        end = datetime.date.fromisoformat(cfg['window']['end'])
    except (KeyError, ValueError):
        return False
    days_left = (end - datetime.date.today()).days
    if days_left < 0 or days_left > int(na.get('days_before', 14)):
        return False
    if any(r['total'] <= b['total_max'] for r in rows):
        return False
    now = datetime.datetime.now()
    last = st.get('budget_alert_at')
    if last:
        try:
            if (now - datetime.datetime.fromisoformat(last)).total_seconds() \
                    < float(na.get('repeat_hours', 72)) * 3600:
                return False
        except Exception:
            pass
    if dry:
        log('演练模式，本应发送「预算内无票」提醒（距窗口结束 %d 天）' % days_left)
        return False
    prefix = cfg['notify'].get('subject_prefix', '')
    subject = '%s 预算内仍无票（距窗口结束 %d 天）' % (prefix, days_left)
    html = budget_alert_html(cfg, rows, off_rows, status, days_left)
    text = ('预算内仍无票：距窗口结束 %d 天，目标航司最低含税 %s（预算 ¥%d）。'
            '这不是推荐，只是提醒你提前决策。'
            % (days_left,
               ('¥%d' % rows[0]['total']) if rows else '无报价',
               b['total_max']))
    ok, msg = notify.send(subject, html=html, text=text)
    log('预算兜底提醒%s：%s' % ('已发送' if ok else '发送失败', msg))
    if ok:
        st['budget_alert_at'] = now.isoformat(timespec='seconds')
        return True
    return 'FAIL'          # 发送失败要上报，不能静默当成功
