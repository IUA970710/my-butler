# -*- coding: utf-8 -*-
"""保障程序的告警邮件通道。

只做一件事：把一段文字/HTML 用项目现有的 mail_config.json 发出去。
业务日报（ETF、天气）仍走各自脚本，本模块专用于「任务失败/体检异常」的告警，
避免用户以为"没收到邮件 = 没数据"。

用法：
    python notify.py --subject "测试" --text "hello"     # 手工发一封
    python notify.py --test                              # 连通性测试
"""
import os
import sys
import json
import smtplib
import argparse
import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header
from email.utils import formataddr

SHARED = os.environ.get('WB_SHARED') or r'C:/Users/MyUser/WorkBuddy/_shared'
if SHARED not in sys.path:
    sys.path.insert(0, SHARED)
import wb_common as common  # noqa: E402

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # rebuild/
ROOT = os.path.dirname(PROJECT)
CFG = os.path.join(PROJECT, 'mail_config.json')

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass


def load_cfg():
    cfg = common.load_mail_config_chain(CFG)
    if not cfg:
        raise FileNotFoundError('mail_config.json 不可用')
    return cfg


def configured():
    """配置是否真的可用（授权码已填、收发件人齐全）。"""
    cfg = common.load_mail_config_chain(CFG)
    if not cfg:
        return False, '未找到可用的 mail_config.json'
    if not cfg.get('sender') or not cfg.get('to'):
        return False, 'sender/to 缺失'
    return True, ''


def send(subject, html=None, text=None, cfg=None):
    """发送一封邮件，返回 (成功?, 说明)。绝不抛异常，调用方不必包 try。"""
    ok, why = configured()
    if not ok:
        return False, '邮件未配置：%s' % why
    c = cfg or load_cfg()
    text = text or '（无正文）'
    lint = ''                     # 手机端排版门禁：只记录、不阻断发送
    if html:
        try:
            import mailkit
            html = mailkit.retheme(html)   # 护眼主题：默认 ink 方案2深墨青绿，避免纯白底刺眼
            E, W = mailkit.gate(html, 'notify')
            if E:
                lint = '（排版校验未过：%s）' % '；'.join(E)
        except Exception:
            pass
    stamp = datetime.datetime.now().strftime('%m-%d %H:%M')
    try:
        recipients = common.send_mail(
            '%s · %s' % (subject, stamp), html or text, c,
            subtype='html' if html else 'plain',
            sender_name='定时任务保障',
            text=(text if html else None),
        )
        return True, '已发送至 %s%s' % (', '.join(recipients), lint)
    except Exception as e:
        return False, '%s: %s' % (type(e).__name__, str(e)[:160])


def alert_html(title, rows, foot=''):
    """告警邮件正文：rows = [(项, 值), ...]。"""
    body = ''.join(
        '<tr><td style="padding:6px 12px;color:#666;white-space:nowrap;'
        'border-bottom:1px solid #eee">%s</td>'
        '<td style="padding:6px 12px;border-bottom:1px solid #eee">%s</td></tr>' % (k, v)
        for k, v in rows)
    return (
        '<div style="font-family:-apple-system,Segoe UI,Microsoft YaHei,sans-serif;'
        'font-size:14px;color:#222">'
        '<div style="font-size:17px;font-weight:600;color:#c0392b;padding:4px 0 10px">%s</div>'
        '<table style="border-collapse:collapse;background:#fafafa;border-radius:6px">%s</table>'
        '<div style="margin-top:14px;color:#888;font-size:12px;line-height:1.7">%s</div>'
        '</div>' % (title, body, foot)
    )


def main(argv):
    ap = argparse.ArgumentParser(description='保障程序告警邮件')
    ap.add_argument('--subject', default='保障程序测试')
    ap.add_argument('--text', default='这是一封保障程序连通性测试邮件。')
    ap.add_argument('--test', action='store_true')
    a = ap.parse_args(argv)
    ok, msg = send(a.subject, text=a.text)
    print(('[OK] ' if ok else '[FAIL] ') + msg)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
