# -*- coding: utf-8 -*-
"""把三个定时任务的真实版式做成三套护眼主题样张，发到手机对比。

用法：
    python guard/send_samples.py --dry     # 只生成 HTML 到 output/，不发送
    python guard/send_samples.py           # 生成并发三封邮件（A/B/C 各一封）

每封样张都包含 ETF 日报 / 天气日报 / 机票提醒三块真实内容，
只是配色不同。这样手机上对比三封就能定下默认主题。
"""
import os
import re
import sys
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORKSPACE = os.path.dirname(ROOT)
sys.path.insert(0, HERE)

import mailkit as MK                      # noqa: E402
import notify                             # noqa: E402

SOURCES = [
    ('① ETF 日报', os.path.join(WORKSPACE, 'output', 'mail_preview', 'daily.html')),
    ('② 天气日报', 'C:/tmp/sample_weather.html'),
    ('③ 机票提醒', os.path.join(WORKSPACE, 'output', '机票低价提醒_预览.html')),
]
OUTDIR = os.path.join(WORKSPACE, 'output')


def _parts(path):
    """拆出 HTML 的 body 内容和 style 段，便于合并成一封样张。"""
    with open(path, encoding='utf-8', errors='replace') as f:
        h = f.read()
    m = re.search(r'<body[^>]*>(.*)</body>', h, re.S | re.I)
    body = m.group(1) if m else h
    # 预览文件里的图是相对路径，邮件客户端加载不到；样张只比配色，去掉图即可
    body = re.sub(r'<img\b[^>]*\bsrc="(?!cid:)[^"]+"[^>]*>', '', body, flags=re.I)
    s = re.search(r'<style[^>]*>(.*?)</style>', h, re.S | re.I)
    return body, (s.group(1) if s else '')


def build(name):
    t = MK.THEMES[name]
    blocks, styles = [], []
    for title, path in SOURCES:
        if not os.path.exists(path):
            continue
        body, style = _parts(path)
        if style:
            styles.append(style)
        blocks.append(
            '<div style="background:%s;color:%s;padding:10px 14px;border-radius:8px;'
            'margin:22px 0 12px;font-size:15px;font-weight:700">%s</div>'
            % (t['bg_soft'], t['text'], title)
            + body)
    head = ('<!doctype html><meta charset="utf-8">'
            '<style>%s</style>' % '\n'.join(styles))
    return (head
            + '<div style="max-width:640px;margin:0 auto;padding:16px;background:%s;'
              'font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Microsoft YaHei,sans-serif;'
              '-webkit-text-size-adjust:100%%">'
              % t['bg_page']
            + '<div style="background:%s;border-left:4px solid %s;padding:12px 14px;'
              'border-radius:8px;margin-bottom:6px;font-size:15px;font-weight:700;color:%s">'
              '护眼样张 %s · %s</div>'
              % (t['bg_card'], t['link'], t['text'], t['_name'].split(' ', 1)[0],
                 MK.esc(t['_name'].split(' ', 1)[-1]))
            + '<div style="font-size:12px;line-height:1.7;color:%s;margin-bottom:16px">'
              '三个定时任务的实际版式，同一套内容换配色。看完回我一个字母 '
              'A / B / C 定为默认：A 暖米纸（白天）、B 豆绿柔光（通勤）、C 夜读深灰（睡前）。'
              '</div>' % t['text_sub']
            + ''.join(blocks)
            + '</div>')


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry', action='store_true', help='只生成预览，不发送')
    ap.add_argument('--only', default='', help='只做某一套：warm / sage / night')
    a = ap.parse_args(argv)

    names = [a.only] if a.only else ['warm', 'sage', 'night']
    made, fail = [], 0
    for name in names:
        if name not in MK.THEMES:
            print('[FAIL] 未知主题 %s（可选 warm / sage / night）' % name)
            return 2
        html = MK.retheme(build(name), name)
        E, W = MK.validate(html)
        tag = MK.THEMES[name]['_name'].replace(' ', '_')
        path = os.path.join(OUTDIR, '护眼样张_%s.html' % tag)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(html)
        print('[%s] %s  %dKB  %s' % ('PASS' if not E else 'FAIL', path,
                                    len(html.encode('utf-8')) // 1024,
                                    '；'.join(E) if E else ('(%d 条提醒)' % len(W) if W else '')))
        fail += bool(E)
        made.append((name, html, E))

        if not a.dry and not E:
            letter = MK.THEMES[name]['_name'][0]
            subject = '【护眼样张 %s】ETF + 天气 + 机票 三任务对比' % letter
            text = ('这是 %s 配色样张，三个定时任务的实际版式。'
                    '回我 A/B/C 定默认。' % MK.THEMES[name]['_name'])
            ok, msg = notify.send(subject, html=html, text=text)
            print('  发送：%s' % ('已发' if ok else '失败 - ' + msg))

    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
