# -*- coding: utf-8 -*-
"""发送 ETF 每日报告邮件（异动提示已合并进同一封，不再单独发提醒）。

用法：
    python send_report.py            # 发送日报；有异动（分位>85%）时在正文顶部提示，主题标注
    python send_report.py --dry-run  # 只生成预览，不发信

异动合封（用户 2026-11-26 要求，节省邮箱空间）：日报正文顶部已有 alertbox 提示区，
原实现又额外发一封独立异动邮件，导致同一天两封。现在只发一封，异动作为正文区块。
--alert-only 保留为兼容参数（等同普通发送），避免历史调用报错。

配置：rebuild/mail_config.json
    {
      "smtp_host": "smtp.qq.com",
      "smtp_port": 465,
      "use_ssl": true,
      "sender": "xxxx@qq.com",
      "auth_code": "邮箱授权码（非登录密码）",
      "to": ["1073135424@qq.com"]
    }
"""
import os, sys, json, re, smtplib, argparse
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.header import Header
from email.utils import formataddr

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(ROOT) + '/output'
CONFIG_PATH = os.path.join(ROOT, 'mail_config.json')
DATA_PATH = os.path.join(OUT, 'dashboard_data.json')

ALERT_PCT = 85.0          # 分位 > 85% 视为异动
KEYS = ['hs300', 'sse50', 'chinext']

sys.path.insert(0, ROOT)
import mail_charts

SHARED = os.environ.get('WB_SHARED') or r'C:/Users/Wzh97/WorkBuddy/_shared'
if SHARED not in sys.path:
    sys.path.insert(0, SHARED)
import wb_common as common  # noqa: E402


def load_config():
    return common.load_mail_config_chain(CONFIG_PATH)


def fmt(v, d=2):
    if v is None:
        return '-'
    return '{:,.{d}f}'.format(v, d=d)


def load_data():
    with open(DATA_PATH, encoding='utf-8') as f:
        return json.load(f)


def collect(data=None):
    """读取看板数据，返回 (最新日, 三组明细, 异动列表, 15日明细)。

    最新日取三组"共同覆盖日"（各末条日期的最小值）。上证50 只含 510050，
    沪深300/创业板要等深市份额，前者常早一天拿到数据；若取最大值，会出现
    "标题写 11-24、表格却只有一组到 11-24"的错位，也与推送记录不一致。
    """
    data = data or load_data()
    rows, alerts = [], []
    ends = [data[k]['flow'][-1]['date'] for k in KEYS if data[k].get('flow')]
    latest = min(ends) if ends else ''
    for k in KEYS:
        d = data[k]
        seq = data[k]['flow']
        if latest:
            seq = [x for x in seq if x['date'] <= latest]
        r = seq[-1] if seq else None
        if not r:
            continue
        rows.append({'name': d['name'], '_key': k, **r})
        if r['flow_pct'] is not None and r['flow_pct'] > ALERT_PCT:
            alerts.append({'name': d['name'], **r})
    # 15 日明细（三组并列，方便同列比较；同样裁剪到共同日）
    detail = {k: ([x for x in data[k]['flow'] if x['date'] <= latest]
                  if latest else data[k]['flow']) for k in KEYS}
    return latest, rows, alerts, detail


def _style():
    return """
    <style>
      body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
           color:#1b2738;background:#f4f6fa;margin:0;padding:16px 12px}
      .wrap{max-width:760px;margin:0 auto;background:#fff;border-radius:12px;padding:18px;
            border:1px solid #e4e9f0}
      h1{font-size:20px;margin:0 0 4px}
      .sub{color:#65748b;font-size:12px;margin-bottom:18px}
      h2{font-size:15px;margin:22px 0 8px;padding-left:9px;border-left:3px solid #2563eb}
      table{width:100%;border-collapse:collapse;font-size:13px}
      th,td{padding:7px 9px;border-bottom:1px solid #e4e9f0;text-align:right;white-space:nowrap}
      th{background:#f8fafc;color:#65748b;font-weight:600;font-size:12px}
      td:first-child,th:first-child{text-align:left}
      .pos{color:#e04444;font-weight:700}
      .neg{color:#0f9d70;font-weight:700}
      .hi{background:#fdeaea;color:#c22f2f;padding:1px 7px;border-radius:9px;font-weight:700}
      .mid{background:#eef2f8;color:#52627a;padding:1px 7px;border-radius:9px}
      .alertbox{background:#fdf3f3;border:1px solid #f3c9c9;border-radius:10px;padding:14px 16px;margin:10px 0}
      .alertbox b{color:#c22f2f}
      .foot{color:#8a97a8;font-size:11.5px;margin-top:20px;border-top:1px solid #e4e9f0;padding-top:12px}
      .big{font-size:16px;font-weight:700}
      img.chart{width:100%;height:auto;display:block;border:1px solid #e4e9f0;border-radius:8px;margin:6px 0 14px}
      .cap{color:#65748b;font-size:12px;margin:14px 0 2px}
    </style>"""


def _img(charts, cid, caption):
    """有图则输出 <img>，无图返回空串（降级为纯文字邮件）。"""
    if not charts or cid not in charts:
        return ''
    return '<img class="chart" src="cid:%s" alt="%s">' % (cid, caption)


def _mobile_card(title, rows, foot=''):
    """手机端单列卡片：内部两列键值，屏幕再窄也不会横向溢出。

    邮件客户端里 <style> 常被剥离，所以全部用内联样式；
    颜色用老模板语义色，retheme() 会统一换成当前护眼主题。
    """
    import sys as _sys
    _sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(
        __import__('os').path.abspath(__file__)), 'guard'))
    import mailkit as _MK
    # 移动端可读字号（WCAG/Material：正文≥16px）：标题 17px、标签 15px、数值 17px 加粗。
    # 标签列改自适应宽度，数值右对齐——原 44% 固定列 + 短数值导致中间大片空白。
    kv = ''.join(
        '<tr><td style="padding:9px 12px 9px 0;color:#5f6368;font-size:15px;'
        'vertical-align:middle;border-bottom:1px solid #f1f3f4;white-space:nowrap">%s</td>'
        '<td align="right" style="padding:9px 0;font-size:17px;font-weight:700;color:#202124;'
        'vertical-align:middle;border-bottom:1px solid #f1f3f4;word-break:break-word">%s</td></tr>'
        % (_MK.esc(k), v) for k, v in rows)
    return ('<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" '
            'style="border-collapse:separate;margin:0 0 10px;background:#ffffff;'
            'border:1px solid #e8eaed;border-radius:10px">'
            '<tr><td style="padding:14px 16px">'
            '<div style="font-size:17px;font-weight:700;color:#202124;line-height:1.4;'
            'margin-bottom:8px">%s</div>'
            '<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" '
            'style="border-collapse:collapse">%s</table>%s'
            '</td></tr></table>'
            % (_MK.esc(title), kv, foot))


def build_daily_html(latest, rows, alerts, detail, charts=None, chart_latest=''):
    # 手机上不摆 5 列宽表（nowrap 会撑破卡片，右侧溢出到客户端白底），
    # 改成每个标的一张卡片，键值两列。
    cards = []
    for r in rows:
        cls = 'pos' if r['flow'] >= 0 else 'neg'
        pct_cls = 'hi' if (r['flow_pct'] or 0) > ALERT_PCT else 'mid'
        cards.append(_mobile_card(r['name'], [
            ('净申赎(亿元)', '<span class="%s">%s%s</span>'
             % (cls, '+' if r['flow'] >= 0 else '', fmt(r['flow']))),
            ('历史分位', '<span class="%s">%s%%</span>' % (pct_cls, fmt(r['flow_pct'], 1))),
            ('ETF成交额(亿)', fmt(r['turnover'], 1)),
            ('指数成交额(亿)', fmt(r['idx_turnover'], 0)),
        ]))

    # 文字明细只留最近 3 个交易日：更长的趋势由下方柱状图（12 日）承载，避免重复刷屏。
    base = detail.get(KEYS[0]) or []
    dates = [x['date'] for x in base][-3:]
    dmap = {k: {x['date']: x for x in detail[k]} for k in KEYS if detail.get(k)}
    nm0 = {r.get('_key'): r.get('name') for r in rows}
    drows = []
    for dt in reversed(dates):
        kv = []
        for k in KEYS:
            x = dmap[k].get(dt)
            if not x:
                kv.append((nm0.get(k) or k, '-'))
                continue
            cls = 'pos' if x['flow'] >= 0 else 'neg'
            kv.append((nm0.get(k) or k,
                       '<span class="%s">%s%s</span>'
                       % (cls, '+' if x['flow'] >= 0 else '', fmt(x['flow']))))
        drows.append(_mobile_card(dt, kv))

    alert_html = ''
    if alerts:
        items = ''.join('<li><b>%s</b> 净申赎 %s%s 亿元，历史分位 <b>%s%%</b></li>'
                        % (a['name'], '+' if a['flow'] >= 0 else '', fmt(a['flow']), fmt(a['flow_pct'], 1))
                        for a in alerts)
        alert_html = ('<div class="alertbox"><b>⚠ 异动提示（分位 &gt; %d%%）</b><ul>%s</ul></div>'
                      % (int(ALERT_PCT), items))

    nm = {r.get('_key'): r.get('name') for r in rows}
    # cid 沿用历史 flow_15d（下游引用稳定），实际只绘制最近 12 个交易日。
    chart_flow = _img(charts, 'flow_15d', '最近 12 个交易日净申赎')
    fusion_imgs = ''.join(_img(charts, 'fusion_%s' % k, nm.get(k) or k) for k in KEYS)
    margin_imgs = ''.join(_img(charts, 'margin_%s' % k, nm.get(k) or k) for k in KEYS)
    # 趋势图含最新行情日，可能比净申赎（待份额公布）多一天，需在页头说明
    date_note = ''
    if chart_latest and chart_latest > latest:
        date_note = '　|　趋势图截至 %s' % chart_latest
    fusion_block = ''
    if fusion_imgs:
        fusion_block = ('<h2>指数走势 × ETF 合计份额（融合图）</h2>'
                        '<div class="cap">左轴指数点位（红），右轴组内 ETF 合计份额（蓝，亿份），2020-01 起。</div>'
                        + fusion_imgs)
    margin_block = ''
    if margin_imgs:
        margin_block = ('<h2>融资余额</h2>'
                        '<div class="cap">左轴指数成分股融资余额（蓝，亿元），右轴组内 ETF 合计融资余额（绿，亿元）。</div>'
                        + margin_imgs)

    return """<html><head><meta charset="utf-8">%s</head>
    <body style="background:#f4f6fa;margin:0;padding:16px 12px">
    <div style="max-width:760px;margin:0 auto;background:#ffffff;border-radius:12px;
                padding:18px;border:1px solid #e4e9f0">
      <div style="font-size:20px;font-weight:700;color:#202124;margin:0 0 4px">ETF 合计看板 · 每日报告</div>
      <div style="color:#65748b;font-size:12px;margin-bottom:18px">数据日期 %s%s　|　口径：ETF 合计（组内全部 ETF 加总）</div>
      %s
      <div style="font-size:15px;font-weight:700;color:#202124;margin:22px 0 10px;padding-left:9px;border-left:3px solid #2563eb">最新交易日</div>
      %s
      <div style="font-size:15px;font-weight:700;color:#202124;margin:22px 0 10px;padding-left:9px;border-left:3px solid #2563eb">最近 3 个交易日净申赎（亿元）</div>
      %s
      %s
      %s
      %s
      <div style="color:#8a97a8;font-size:12px;margin-top:20px;border-top:1px solid #e4e9f0;padding-top:12px;line-height:1.7">历史分位按 2024-01-01 以来日度序列计算；净申赎为份额变化 × ETF 均价估算，非官方披露数据。
      长序列图表已按保留峰谷的方式降采样绘制，交互版（点击放大、滚轮缩放）见本地看板 HTML，全量明细见 Excel。</div>
    </div></body></html>""" % (_style(), latest, date_note, alert_html, ''.join(cards), ''.join(drows),
                            chart_flow, fusion_block, margin_block)


def _rel_paths(html, charts):
    """把 cid:xxx 换成 charts/xxx.png，使本地预览可以直接显示图片。"""
    def sub(m):
        cid = m.group(1)
        return 'charts/%s.png' % cid if cid in charts else m.group(0)
    return re.sub(r'cid:([A-Za-z0-9_]+)', sub, html)


def send(cfg, subject, html, images=None):
    """发送 HTML 邮件；images 为 {cid: png路径}，以 multipart/related 内嵌（手机端可直接显示）。"""
    def _gate(body):                       # 手机端排版门禁（只记录，不拦发送）
        guard_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'guard')
        if guard_dir not in sys.path:
            sys.path.insert(0, guard_dir)
        import mailkit
        body = mailkit.retheme(body)       # 护眼主题：默认 C 夜读深灰，避免纯白底刺眼
        mailkit.gate(body, 'etf')
        return body

    return common.send_mail(subject, html, cfg, images=images,
                            sender_name='ETF 合计看板', gate=_gate)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true', help='只生成预览文件，不发送')
    ap.add_argument('--alert-only', action='store_true', help='只发异动提醒')
    ap.add_argument('--no-charts', action='store_true', help='不生成图表，仅发文字版')
    args = ap.parse_args()

    data = load_data()
    latest, rows, alerts, detail = collect(data)
    # 趋势图覆盖到最新行情日，通常比净申赎（等份额公布）多一天
    chart_latest = max((data[k]['fusion'][-1]['date'] for k in KEYS
                        if data.get(k, {}).get('fusion')), default='')

    charts = {} if args.no_charts else mail_charts.build_all(data, KEYS)
    daily_html = build_daily_html(latest, rows, alerts, detail, charts=charts,
                                  chart_latest=chart_latest)

    preview_dir = os.path.join(OUT, 'mail_preview')
    os.makedirs(preview_dir, exist_ok=True)
    # 预览必须与真正发信的正文同源：先换肤再写文件，避免审核看到浅色旧版。
    guard_dir = os.path.join(ROOT, 'guard')
    if guard_dir not in sys.path:
        sys.path.insert(0, guard_dir)
    import mailkit
    # 预览用相对路径，直接双击即可看到图片（发信时仍用 cid）
    with open(os.path.join(preview_dir, 'daily.html'), 'w', encoding='utf-8') as f:
        f.write(mailkit.retheme(_rel_paths(daily_html, charts)))
    print('预览已生成:', preview_dir)
    print('图表数:', len(charts), '| 异动数:', len(alerts), [a['name'] for a in alerts])

    if args.dry_run:
        return 0

    cfg = load_config()
    if not cfg:
        print('缺少 mail_config.json，未发送。')
        return 2
    code = (cfg.get('auth_code') or '').strip()
    if not code or '授权码' in code:
        print('mail_config.json 尚未填入 auth_code（QQ 邮箱授权码），未发送。')
        return 2

    # 合封：只发一封日报，异动已在正文顶部 alertbox，主题加标记便于一眼识别。
    subject = 'ETF 合计看板 · %s 每日报告' % latest
    if alerts:
        subject = '⚠ %s（含 %d 项异动）' % (subject, len(alerts))
    try:
        send(cfg, subject, daily_html, charts)
        print('日报已发送 ->', ', '.join(cfg['to']),
              '| 内嵌图 %d 张' % len(charts), '| 异动 %d 项（已并入正文）' % len(alerts))
    except Exception as e:
        print('发送失败:', e)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
