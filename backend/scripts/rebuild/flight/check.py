# -*- coding: utf-8 -*-
"""机票低价监控 —— 多渠道取价 + 分级判定 + 命中发信。

设计边界（重要）：
  * 这里只做"取价、判级、提醒"，**不代下单、不代支付**；价格是渠道缓存价，
    邮件里同时给官网/OTA 直达链接，下单前请点开复核。
  * 渠道可插拔（sources/），任一渠道可用即可工作；全部不可用时**不误报**，
    只记 degraded 状态（体检会把这条亮出来）。
  * 同一日期同一档位 12 小时内不重复发信；但价格再跌 3% 以上算新消息，照发。
  * 触发线不是固定值：见 pricing.py（随市场底部和剩余天数浮动）。

用法：
    python check.py               # 正常跑（命中阈值才发邮件）
    python check.py --dry         # 不发信，只打印判定
    python check.py --force       # 忽略去重，强制发一封（人工复核用）
    python check.py --explain     # 打印当前触发线/阶梯基准/渠道状态
    python check.py --preview     # 用真实报价生成 HTML 预览，不发信不写状态
    python check.py --all         # 演练：无视价格，把本轮全部报价发一封（不发提醒指纹）
    python check.py --source travelpayouts

退出码：0 正常（含"无数据源"和"未命中"）；1 配置不可读；
        2 应发的提醒邮件发送失败（guard 据此判失败、重试并发告警）；
        3 有渠道但全部取不到价格。
"""
import os
import sys
import json
import time
import datetime
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                 # rebuild/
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

# 北京时间：CI runner 为 UTC，写 APP 通知的 created_at 必须带 +08:00，
# 否则 APP NoticeRepository 用 XXX 格式解析失败→返回 0→通知被丢弃。
CST = datetime.timezone(datetime.timedelta(hours=8))
import pricing                                  # noqa: E402
import airlines                                 # noqa: E402

CFG_PATH = os.environ.get('FLIGHT_CFG') or os.path.join(HERE, 'config.json')
STATE_PATH = os.environ.get('FLIGHT_STATE') or os.path.join(HERE, 'state.json')
# APP 报告落地目录：云端由 workflow 设为 backend/data/reports，本地默认仓库内同名目录。
REPORTS_DIR = os.environ.get('REPORTS_DIR') or os.path.normpath(
    os.path.join(HERE, '..', '..', '..', 'data', 'reports'))
WEEK = '一二三四五六日'


def log(msg):
    print('[%s] %s' % (datetime.datetime.now().strftime('%m-%d %H:%M:%S'), msg), flush=True)


def export_app_report(cfg, rows, status, gap_note, dyn_note, note=''):
    """把本轮全部报价渲染成自包含 HTML，供 APP WebView 直接查看。

    与邮件解耦：无论是否命中阈值、发信成功与否，都落盘，APP 始终看得到最新数据。
    """
    try:
        os.makedirs(REPORTS_DIR, exist_ok=True)
        stamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
        if rows:
            content = body_html(cfg, rows, status, gap_note or note, dyn_note)
        else:
            content = ('<div style="font:14px/1.7 -apple-system,sans-serif;color:#555;padding:16px">'
                       '本轮窗口内没有目标航司报价。%s</div>' % (note or gap_note))
        html = ('<!doctype html><html><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>机票监控</title></head><body style="margin:0;background:#fafafa">'
                '<div style="max-width:760px;margin:0 auto;padding:12px 4px 40px">'
                '<div style="font-size:13px;color:#888;margin:4px 8px 12px">更新时间：%s · 深圳 → 哈尔滨</div>'
                '%s</div></body></html>' % (stamp, content))
        out = os.path.join(REPORTS_DIR, 'flight.html')
        # 方案2终版：APP 落地首帧即深墨青绿（治本白闪/白边/右侧留白/按钮配色）。
        try:
            sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', '..', 'shared')))
            import report_theme
            final_html = report_theme.finalize(html)
        except Exception:
            final_html = html
        with open(out, 'w', encoding='utf-8') as f:
            f.write(final_html)
        log('APP 机票报告已写入 %s（%d KB）' % (out, len(final_html.encode('utf-8')) // 1024))
    except Exception as e:
        log('APP 机票报告写入失败（不影响主流程）：%s' % str(e)[-160:])


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def save(path, data):
    try:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except Exception as e:
        log('状态写入失败：%s' % e)


def mark_run(st, dry=False):
    """写入运行时间；演练只打标记，绝不推进 last_run。

    上层巡检据此区分真实运行与 --dry 演练，避免把演练误判为"任务已跑"。
    """
    if dry:
        st.pop('last_run', None)
        st['last_run_dry'] = True
    else:
        st.pop('last_run_dry', None)
        st['last_run'] = datetime.datetime.now().isoformat(timespec='seconds')


def dates_in_window(cfg):
    start = datetime.date.fromisoformat(cfg['window']['start'])
    end = datetime.date.fromisoformat(cfg['window']['end'])
    today = datetime.date.today()
    out, d = [], max(start, today)
    while d <= end:
        out.append(d.isoformat())
        d += datetime.timedelta(days=1)
    return out


def grade(cfg, date, price, st=None, anchor=None):
    """按"距出行天数"判级。给了 st/anchor 就走动态线，否则按固定阶梯。

    返回 (等级, info)。info 里 line 是**本轮实际使用的触发线**，
    watch/ideal 是阶梯基准值，两回事，看日志时别混。
    """
    st = st or {}
    if anchor is None:
        anchor = pricing.anchor_of(st)
    return pricing.judge(cfg, st, date, price, anchor)


def collect(cfg, dates, only=None):
    """遍历所有可用渠道取价，返回 (offers, status, 实际生效的渠道名)。"""
    offers, status, active = [], {}, []
    for mod in sources.load_all():
        name = getattr(mod, 'NAME', mod.__name__)
        if only and name != only:
            continue
        ok, why = mod.ready(cfg)
        if not ok:
            status[name] = why
            continue
        active.append(name)
        t0 = time.time()
        try:
            got, note = mod.fetch(cfg, dates)
        except Exception:
            got, note = [], '异常 %s' % traceback.format_exc()[-120:]
        status[name] = '%s（%d 条，%.1fs）' % (note, len(got), time.time() - t0)
        for o in got:
            o['source'] = name
            offers.append(o)
    return offers, status, active


def best_by_date(offers, only=None):
    """每个出行日取一条报价：先比价格，同价再比白名单优先级（龙江 > 春秋 > 南航）。"""
    best = {}
    for o in offers:
        if not o.get('date') or not o.get('price'):
            continue
        cur = best.get(o['date'])
        if cur is None or o['price'] < cur['price']:
            best[o['date']] = o
        elif only and o['price'] == cur['price'] and \
                airlines.rank(only, o.get('airline')) < airlines.rank(only, cur.get('airline')):
            best[o['date']] = o
    return best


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


def body_html(cfg, rows, status, gap_note, dyn_note=''):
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

    cards = ''.join(ML.card(AL, sources, cfg, r,
                            WEEK[datetime.date.fromisoformat(r['date']).weekday()])
                    for r in rows)

    return (
        # 最外层必须自带背景：卡片间 12~14px 的间隙若透明，手机邮件客户端会露出白底，
        # 深灰卡片之间就会夹出一道道白边。用 #f4f6fa（retheme→bg_page）跟主题走。
        '<div style="font-family:-apple-system,BlinkMacSystemFont,Segoe UI,'
        'Microsoft YaHei,sans-serif;color:#202124;max-width:640px;'
        'background:#f4f6fa;padding:14px;-webkit-text-size-adjust:100%">'

        # 概览
        + '<div style="background:#f8f9fa;border-radius:10px;padding:14px;margin-bottom:14px">'
          '<div style="font-size:15px;font-weight:700">%s → %s</div>'
          '<div style="font-size:12px;color:#5f6368;margin-top:4px">%s ~ %s · 1 人无托运行李</div>'
          '<div style="font-size:13px;color:#202124;margin-top:8px;line-height:1.7">'
          '预算 <b>含税 ≤¥%d</b>（票价 ≤¥%d，含 190 燃油基建，硬底线）<br>'
          '只看 <b>%s</b></div>'
          '<div style="font-size:14px;margin-top:10px;line-height:1.6">'
          '共 <b>%d</b> 天有目标航司报价，最低含税 <b style="color:#c0392b">¥%d</b>'
          '<span style="color:#5f6368">（%s · %s）</span></div>'
          '</div>' % (cfg['route']['from_city'], cfg['route']['to_city'],
                      cfg['window']['start'], cfg['window']['end'],
                      b['total_max'], b['fare_cap'], esc_air(scope_line(cfg)),
                      len(rows), lo, lo_row['date'][5:], esc_air(lo_name))

        # 演练横幅 / 补跑提示
        + ('<div style="background:#fff4e5;border-left:4px solid #e67e22;padding:10px 12px;'
           'border-radius:6px;margin-bottom:14px;font-size:13px;line-height:1.6">%s</div>'
           % gap_note if gap_note else '')

        + cards

        # 规则说明
        + ('<div style="margin-top:6px;font-size:12px;color:#5f6368;line-height:1.75">'
           '<div style="font-size:13px;font-weight:600;color:#202124;margin-bottom:6px">怎么判定</div>'
           '第一道是预算闸：票价 + 190 燃油基建 &gt; ¥%d 一律不看，'
           '「最后机会」也不突破——宁可等，也不推超预算的票。<br>'
           '第二道是触发线：随剩余天数和行情浮动，且永远夹在预算内；'
           '越早要求越严，越临近越接近预算顶。低于触发线为「可以关注」，'
           '低于其九折为「立即购入」。'
           '</div>' % b['total_max'])
        + ('<div style="font-size:12px;color:#80868b;line-height:1.7;margin-top:2px">'
           '当前：%s</div>' % dyn_note if dyn_note else '')

        + '<div style="margin-top:12px;font-size:12px;color:#5f6368;line-height:1.75">'
          '<div style="font-size:13px;font-weight:600;color:#202124;margin-bottom:6px">比价入口</div>'
        + ota_line + '</div>'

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
    """中转次数 → 人话。"""
    n = transfers or 0
    if n <= 0:
        return '直飞'
    return '经停/中转 1 次' if n == 1 else '中转 %s 次' % n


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


def main(argv):
    dry = '--dry' in argv
    force = '--force' in argv
    send_all = '--all' in argv        # 演练：无视价格阈值，把今天抓到的报价全量发一封
    explain = '--explain' in argv
    only = None
    for i, a in enumerate(argv):
        if a == '--source' and i + 1 < len(argv):
            only = argv[i + 1]

    cfg = load(CFG_PATH, None)
    if not cfg:
        log('配置不可读：%s' % CFG_PATH)
        return 1
    dates = dates_in_window(cfg)

    if explain:
        if not dates:
            log('出行窗口已结束（%s ~ %s）'
                % (cfg['window']['start'], cfg['window']['end']))
            return 0
        _st = load(STATE_PATH, {})
        _anchor = pricing.anchor_of(_st)
        log('窗口 %s ~ %s，共 %d 天' % (dates[0], dates[-1], len(dates)))
        log('航司范围：%s' % scope_line(cfg))
        log('动态定价：%s' % pricing.describe(cfg, _st, _anchor))
        picks = list(dict.fromkeys(dates[:: max(1, len(dates) // 6)] + dates[-1:]))
        for d in picks:
            days = (datetime.date.fromisoformat(d) - datetime.date.today()).days
            ln = pricing.lines(cfg, _st, days, _anchor)
            log('  %s 周%s 距今 %2d 天 → 触发线 ¥%d（买入 ≤¥%d）；阶梯基准 ¥%d/%d'
                % (d, WEEK[datetime.date.fromisoformat(d).weekday()], days,
                   ln.get('line', ln['watch']), ln['buy'], ln['ideal'], ln['watch']))
        for mod in sources.load_all():
            ok, why = mod.ready(cfg)
            log('  渠道 %-14s %s' % (getattr(mod, 'NAME', '?'), '可用' if ok else why))
        return 0

    if not dates:
        log('出行窗口已过期（%s ~ %s），无日期可查' % (cfg['window']['start'], cfg['window']['end']))
        print('FLIGHT_OK 窗口已结束')
        return 0

    log('=== 机票监控开始 %s→%s，窗口 %s~%s（%d 天）==='
        % (cfg['route']['from'], cfg['route']['to'], dates[0], dates[-1], len(dates)))
    budget = pricing.budget(cfg)
    log('航司范围：%s；预算含税 ≤¥%d（票价 ≤¥%d）'
        % (scope_line(cfg), budget['total_max'], budget['fare_cap']))
    offers_raw, status, active = collect(cfg, dates, only)
    for k, v in status.items():
        log('渠道 %s：%s' % (k, v))

    # 白名单外的报价只留作诊断（判断"是没票，还是只有别家"），不参与判定
    offers = [o for o in offers_raw if o.get('whitelisted', True)]
    off_offers = [o for o in offers_raw if not o.get('whitelisted', True)]
    if offers_raw:
        log('本轮共 %d 条报价：目标航司 %d 条，其他航司 %d 条'
            % (len(offers_raw), len(offers), len(off_offers)))

    st = load(STATE_PATH, {})
    st.setdefault('alerts', {})
    prev_run = st.get('last_run')
    gap_note = ''
    if prev_run:
        try:
            gap_h = (datetime.datetime.now()
                     - datetime.datetime.fromisoformat(prev_run)).total_seconds() / 3600
            if gap_h > 26:
                gap_note = ('⚠ 距上次运行已 %d 小时，中间漏跑（设备关机/休眠），'
                            '本次为补跑，已覆盖整个窗口。' % gap_h)
        except Exception:
            pass

    off_best = best_by_date(off_offers)
    only = [str(c).strip().upper()
            for c in ((cfg.get('airlines') or {}).get('only') or []) if str(c).strip()]
    best = best_by_date(offers, only)
    if not best:
        if not active:
            log('没有任何可用渠道（未配置 token/key），本次不判定、不发信。'
                '配置好 config.json 的 sources 后自动生效。')
            export_app_report(cfg, [], status, gap_note, '', '本轮没有可用的报价渠道。')
            mark_run(st, dry)
            st.update({'degraded': True, 'source_status': status,
                       'no_source_at': datetime.datetime.now().isoformat(timespec='seconds')})
            save(STATE_PATH, st)
            print('FLIGHT_NO_SOURCE')
            return 0
        if off_best:
            # 有价，但没一条属于白名单航司 —— 这是"目标航司没放票"，不是渠道故障，
            # 上层不该当失败处理（否则每晚都误报）。仍保留兜底预警能力。
            log('窗口内只有其他航司有价（%d 天），目标航司暂无报价；本次不判定、不发信。'
                % len(off_best))
            off_rows = light_rows(cfg, off_best)
            export_app_report(cfg, off_rows, status, gap_note, '',
                              '目标航司暂无报价，以下为其他航司参考价（不作为提醒依据）。')
            if maybe_budget_alert(cfg, st, [], off_rows, status, dry) == 'FAIL':
                print('FLIGHT_MAIL_FAILED')
                return 2
            mark_run(st, dry)
            st.update({'degraded': False, 'source_status': status,
                       'wl_empty_at': datetime.datetime.now().isoformat(timespec='seconds'),
                       'off_best_min': min(r['total'] for r in off_rows)})
            save(STATE_PATH, st)
            print('FLIGHT_OK WL_EMPTY')
            return 0
        log('已配置的渠道都没有取到价格（%s），本次不判定；按失败上报。'
            % '、'.join(active))
        mark_run(st, dry)
        st.update({'degraded': True, 'source_status': status,
                   'no_data_at': datetime.datetime.now().isoformat(timespec='seconds')})
        save(STATE_PATH, st)
        print('FLIGHT_NO_DATA')
        return 3

    cur_min = min(o['price'] for o in best.values())
    st.setdefault('learn', {}).setdefault('started', datetime.date.today().isoformat())
    anchor = pricing.anchor_of(st, cur_min)
    dyn_note = pricing.describe(cfg, st, anchor)
    log('动态定价：%s' % dyn_note)

    rows = []
    for d, o in best.items():
        fare = int(round(o['price']))
        level, info = pricing.judge(cfg, st, d, fare, anchor)
        rows.append({
            'date': d, 'fare': fare, 'price': fare,
            'total': info['total'], 'fee': info['total'] - fare,
            'days': info['days'],
            'source': o.get('source', ''), 'level': level,
            'over_budget': bool(info.get('over_budget')),
            'line': info.get('line', info['watch']), 'buy_line': info['buy'],
            'fare_cap': info.get('fare_cap', 0),
            'step': info['step'], 'ratio': info.get('ratio', 0),
            'last_chance': bool(info.get('last_chance')),
            'refund_window': (info['days'] <= int(
                (cfg.get('seasonality') or {}).get('refund_window_days', 14))),
            'leg': leg_of(o.get('transfers')),
            'airline': o.get('airline') or '',
            'flight_no': o.get('flight_no') or '',
            'dep_time': o.get('dep_time') or '',
            'dur_min': o.get('duration_min') or 0,
        })
    # 先按含税总价，再按白名单优先级（同价时龙江优先于春秋，春秋优先于南航）
    rows.sort(key=lambda r: (r['total'], airlines.rank(only, r['airline']), r['date']))
    label = {'buy': '【立即购入】', 'watch': '【关注】', 'none': '—'}
    for r in rows:
        if r['last_chance']:
            r['level_label'] = '【最后机会】'
        elif r.get('over_budget'):
            r['level_label'] = '超预算 ¥%d' % (r['total'] - budget['total_max'])
        else:
            r['level_label'] = label[r['level']]
        log('  %s 周%s 距今%2d天 含税¥%-5d（票¥%-4d）%-8s 触发线¥%-4d %-10s %s'
            % (r['date'], WEEK[datetime.date.fromisoformat(r['date']).weekday()],
               r['days'], r['total'], r['fare'], r['leg'], r['line'], r['level_label'],
               (r['flight_no'] if r['flight_no'].startswith(r['airline'])
                else r['airline'] + r['flight_no']).strip()))
    if rows and all(r['level'] == 'none' for r in rows):
        log('本轮 %d 天报价全部未达标（预算 ¥%d）；最低含税 ¥%d，差 ¥%d'
            % (len(rows), budget['total_max'], rows[0]['total'],
               rows[0]['total'] - budget['total_max']))

    # 先落盘 APP 报告，再走发信流程；发信失败也不影响 APP 查看。
    export_app_report(cfg, rows, status, gap_note, dyn_note)

    st['learn'].update({'anchor': anchor, 'week': pricing.week_index(st),
                        'ratio': round(pricing.ratio_of(cfg, pricing.week_index(st), 999), 3),
                        'at': datetime.datetime.now().isoformat(timespec='seconds')})

    if '--preview' in argv:
        # 只出 HTML 预览（真实报价 + 真实判定），不发信、不写状态，用于核对排版与口径
        i = argv.index('--preview')
        out = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith('--') else \
            os.path.join(HERE, '..', '..', 'output', '机票低价提醒_预览.html')
        out = os.path.abspath(out)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        note = ('真实报价预览（%s 抓取）：%d 个出行日有目标航司报价，'
                '预算内含税 ≤¥%d 的达标 %d 条。此页不会发信，仅用于核对排版与判定口径。'
                % (datetime.datetime.now().strftime('%m-%d %H:%M'), len(rows),
                   budget['total_max'], sum(1 for r in rows if r['level'] != 'none')))
        # 预览正文必须先过 mailkit.retheme，与 notify.send 的实际发信路径同源，
        # 否则审核看到的是换肤前的浅色版，误以为方案 2 没生效。
        try:
            import mailkit
            mail_body = mailkit.retheme(body_html(cfg, rows, status, gap_note, dyn_note))
        except Exception:
            mail_body = body_html(cfg, rows, status, gap_note, dyn_note)
        html = ('<!doctype html><meta charset="utf-8"><title>机票低价提醒 预览</title>'
                '<div style="max-width:760px;margin:24px auto;padding:0 16px">'
                '<div style="font-size:12px;color:#b9770e;background:#fff8e1;'
                'border-radius:6px;padding:8px 12px;margin-bottom:14px">%s</div>%s</div>'
                % (note, mail_body))
        with open(out, 'w', encoding='utf-8') as f:
            f.write(html)
        log('预览已写入 %s（%d KB）' % (out, len(html.encode('utf-8')) // 1024))
        print('FLIGHT_PREVIEW')
        return 0

    min_level = cfg['notify'].get('min_level', 'watch')
    want = {'buy': 1, 'watch': 2, 'none': 3}[min_level]
    hits = list(rows) if send_all else \
        [r for r in rows if {'buy': 1, 'watch': 2, 'none': 3}[r['level']] <= want]
    if send_all:
        log('演练模式（--all）：无视价格阈值，本轮 %d 条报价全部纳入邮件' % len(hits))
        # 演练时"判定"列全"—"看着像坏了，改成"离触发线还差多少 / 超预算多少"，更有信息量
        for r in rows:
            ln = r.get('line') or 0
            r['gap'] = int(r['fare'] - ln) if ln else None
            if r.get('over_budget'):
                r['level_label'] = '超预算 ¥%d' % (r['total'] - budget['total_max'])
            elif ln and r['fare'] <= ln:
                r['level_label'] = '已低于线 ¥%d' % (ln - r['fare'])
            elif ln:
                r['level_label'] = '距线 +¥%d' % (r['fare'] - ln)
            else:
                r['level_label'] = '—'

    # 同一日期同一档位在 repeat_hours 内不重复发；但价格再跌 3% 以上算新消息，照发
    now = datetime.datetime.now()
    fresh, suppressed = [], 0
    ttl = float(cfg['notify'].get('repeat_hours', 12)) * 3600
    px_prev = st.get('alert_px') or {}
    for r in hits:
        key = '%s|%s' % (r['date'], r['level'])
        if send_all:
            fresh.append((key, r))
            continue
        last = st['alerts'].get(key)
        drop = False
        try:
            p0 = float(px_prev.get(r['date']) or 0)
            drop = p0 > 0 and r['total'] <= p0 * 0.97     # 比上次报价再跌 3% 才算新消息
        except (TypeError, ValueError):
            pass
        if last and not force and not drop:
            try:
                if (now - datetime.datetime.fromisoformat(last)).total_seconds() < ttl:
                    suppressed += 1
                    continue
            except Exception:
                pass
        fresh.append((key, r))

    log('达标 %d 条，其中需提醒 %d 条（去重抑制 %d 条）'
        % (len(hits), len(fresh), suppressed))

    sent = False
    if fresh and not dry:
        top = fresh[0][1]
        prefix = cfg['notify'].get('subject_prefix', '')
        if send_all:
            prefix += '【演练·全量】'
        elif any(r['last_chance'] for _, r in fresh):
            prefix += '【最后机会】'
        lo_r = min((r for _, r in fresh), key=lambda x: x['total'])
        lo_name, lo_site, _ = airlines.info(lo_r.get('airline'))
        if send_all:
            subject = '%s %d 天有价 最低含税 ¥%d（%s %s）' % (
                prefix, len(fresh), lo_r['total'], lo_r['date'][5:], lo_name)
        else:
            subject = '%s 最低含税 ¥%d · %s %s%s（共 %d 天达标）' % (
                prefix, lo_r['total'], lo_r['date'][5:], lo_name,
                (' ' + lo_r['flight_no']) if lo_r.get('flight_no') else '', len(fresh))
        banner = ('<b>这是一封演练邮件</b>：无视价格阈值，把本轮抓到的全部报价列出来，'
                  '供你确认排版与口径。真实运行时只有命中【触发线】才会发信。'
                  if send_all else gap_note)
        html = body_html(cfg, [r for _, r in fresh[:cfg['notify']['max_rows']]],
                         status, banner, dyn_note)
        lines = []
        for _, r in fresh:
            nm, site, _l = airlines.info(r.get('airline'))
            lines.append('%s 周%s 距 %d 天  含税 ¥%d（票价 ¥%d）  %s %s · %s%s' % (
                r['date'], WEEK[datetime.date.fromisoformat(r['date']).weekday()],
                r['days'], r['total'], r['fare'], nm,
                (r.get('flight_no') or '').strip() or '-', r['leg'],
                ('  [' + r['level_label'] + ']') if r.get('level_label') not in (None, '—', '') else ''))
        text = ('【演练邮件】无视价格阈值，列出本轮全部报价\n'
                if send_all else '') + '\n'.join(lines)
        # A9 只要求"命中发弹窗"，机票从未要求发邮件；A5 禁止未经确认发信。
        # FLIGHT_NO_MAIL=1 时跳过邮件、只写 APP 通知（本地点火器默认开启）。
        if os.environ.get('FLIGHT_NO_MAIL') == '1':
            log('FLIGHT_NO_MAIL=1：跳过提醒邮件，只写 APP 弹窗（遵守 A5）')
            sent = True
        else:
            ok, msg = notify.send(subject, html=html, text=text or '（见 html）')
            log('提醒邮件%s：%s' % ('已发送' if ok else '发送失败', msg))
            if not ok:
                print('FLIGHT_MAIL_FAILED')
                return 2
            sent = True
        # 命中时写一条 APP 通知（电脑端/云端统一在此写，避免重复）。
        try:
            import json as _json
            notices = os.environ.get('NOTICES_FILE') or os.path.normpath(
                os.path.join(HERE, '..', '..', '..', 'data', 'notifications', 'notices.json'))
            os.makedirs(os.path.dirname(notices), exist_ok=True)
            try:
                with open(notices, encoding='utf-8') as f:
                    arr = _json.load(f)
            except Exception:
                arr = []
            n = datetime.datetime.now(CST)   # 带 +08:00，APP 才能解析（否则通知丢失）
            # C2 硬约束：时间戳必须严格大于已有通知，否则 APP 水位去重会漏弹。
            try:
                if arr:
                    last_ts = arr[-1].get('created_at', '')
                    if last_ts:
                        last_dt = datetime.datetime.fromisoformat(last_ts)
                        if last_dt.tzinfo is None:
                            last_dt = last_dt.replace(tzinfo=CST)
                        if n <= last_dt:
                            n = last_dt + datetime.timedelta(seconds=1)
            except Exception:
                pass
            txt = '最低含税 ¥%d（%s %s）%s，已达出手基准，建议查看。' % (
                lo_r['total'], airlines.info(lo_r.get('airline'))[0], lo_r['date'][5:],
                lo_r.get('flight_no') or '')
            arr.append({
                'id': 'flight-hit-%s' % n.strftime('%Y%m%d%H%M%S'),
                'decision_id': n.strftime('%Y%m%d%H%M%S') + '-flighthit',
                'task_id': 'flight_hit', 'title': subject[:60], 'body': txt[:400],
                'level': 'warn' if any(r['level'] == 'buy' for _, r in fresh) else 'info',
                'created_at': n.isoformat(timespec='seconds'), 'consumed': False,
            })
            with open(notices, 'w', encoding='utf-8') as f:
                _json.dump(arr[-500:], f, ensure_ascii=False, indent=2)
            log('APP 命中通知已写入')
        except Exception as e:
            log('APP 命中通知写入失败（不影响主流程）：%s' % str(e)[-160:])
        if not send_all:
            st.setdefault('alert_px', {})
            for key, r in fresh:
                st['alerts'][key] = now.isoformat(timespec='seconds')
                st['alert_px'][r['date']] = r['total']
    elif dry and fresh:
        log('演练模式，本应发送提醒：%s' % '，'.join('%s含税¥%d' % (r['date'], r['total'])
                                                for _, r in fresh[:5]))

    # 预算内无票的兜底预警（只在没有达标票时才有意义，避免和正常提醒重复）
    if not sent and not send_all:
        off_rows = light_rows(cfg, off_best) if off_best else []
        ba = maybe_budget_alert(cfg, st, rows, off_rows, status, dry)
        if ba == 'FAIL':
            print('FLIGHT_MAIL_FAILED')
            return 2
        if ba:
            sent = True

    snaps = st.get('snapshots') or []
    snaps.append({'ts': now.isoformat(timespec='seconds'),
                  'best': {r['date']: r['price'] for r in rows[:40]}})
    for k in ('no_data_at', 'no_source_at'):     # 本次取到价了，清掉历史故障标记
        st.pop(k, None)
    mark_run(st, dry)
    st.update({'degraded': False,
               'source_status': status,
               'snapshots': snaps[-int(cfg.get('state_keep_snapshots', 240)):],
               'last_best': rows[0] if rows else None})
    # 只保留近 30 天的提醒指纹
    cut = (now - datetime.timedelta(days=30)).isoformat(timespec='seconds')
    st['alerts'] = {k: v for k, v in st['alerts'].items() if v >= cut}
    save(STATE_PATH, st)

    log('=== 机票监控结束，最低含税 ¥%d（票价 ¥%d · %s）%s ==='
        % (rows[0]['total'], rows[0]['fare'], rows[0]['date'],
           '，已发提醒' if sent else ''))
    print('FLIGHT_OK ALERT_SENT' if sent else 'FLIGHT_OK')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        log('未捕获异常：\n%s' % traceback.format_exc()[-800:])
        sys.exit(1)
