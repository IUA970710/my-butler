#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""定时任务失联巡检：检查 5 个定时任务的最近运行状态，异常时发告警邮件。

检查项：
    机票 3 个  -> heartbeat.check()（按各自预期调度时刻判定）
    ETF 看板   -> rebuild/daily_update.log 的 mtime
    天气日报   -> C:/tmp/report_mail.html 的 mtime

用法：
    python task_watchdog.py              # 巡检，有异常则发告警邮件
    python task_watchdog.py --dry        # 只巡检并打印异常，不发信
    python task_watchdog.py --hours 72   # 自定义文件陈旧阈值（默认 48 小时）

设计原则：巡检脚本本身绝不抛异常中断；发信失败只报告，不影响巡检结论。
"""
import argparse
import datetime
import json
import os
import sys

SHARED = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SHARED)

import heartbeat  # noqa: E402
import wb_common as common  # noqa: E402

CST = heartbeat.CST

_REBUILD = os.environ.get('WB_REBUILD') or r'C:/Users/MyUser/WorkBuddy/2026-11-24-17-42-03/rebuild'
_RUN_DIR = os.environ.get('RUN_DIR') or r'C:/tmp'
FILE_CHECKS = [
    ('ETF 看板', os.path.join(_REBUILD, 'daily_update.log'), '每天 08:30'),
    ('天气日报', os.path.join(_RUN_DIR, 'report_mail.html'), '每天 08:35'),
]
TASK_CHECKS = [
    ('机票监控① 14:00', 'daily-14'),
    ('机票监控② 23:30', 'daily-2330'),
    ('机票监控③ 01:00', 'daily-01'),
]
MAIL_CFG = os.path.join(SHARED, 'mail_config.json')
GUARD_DIR = os.path.join(_REBUILD, 'guard')
GUARD_STATE = os.path.join(GUARD_DIR, 'state.json')
FLIGHT_STATE = os.path.join(_REBUILD, 'flight', 'state.json')
JOBS_CFG = os.path.join(GUARD_DIR, 'jobs.json')

# AI 层 automation 已停用，心跳文件不再由 AI 更新。改为读 guard 真实执行记录：
# guard state.json 的 history 按日期记录每个 job 的 ok/at；flight state.json 记录 last_run。
JOB_TO_HEARTBEAT = {
    'flight_1400': 'daily-14',
    'flight_2330': 'daily-2330',
    'flight_0100': 'daily-01',
}


def guard_job_status(now):
    """返回 {heartbeat_key: (状态, 距上次小时, 说明)}，优先用 guard 真实记录。"""
    result = {}
    try:
        with open(GUARD_STATE, encoding='utf-8') as f:
            g = json.load(f)
        history = g.get('history') or {}
    except (OSError, ValueError):
        history = {}
    try:
        with open(JOBS_CFG, encoding='utf-8') as f:
            jobs_cfg = json.load(f)
        start_dates = {j['id']: j.get('start_date')
                       for j in (jobs_cfg.get('jobs') or []) if j.get('id')}
    except (OSError, ValueError):
        start_dates = {}
    today = datetime.date.today().isoformat()
    for jid, key in JOB_TO_HEARTBEAT.items():
        # 尚未到启用日的任务不算失联（与 doctor.py 的 start_date 口径一致）
        sd = start_dates.get(jid)
        if sd and today < sd:
            result[key] = ('OK', None, '尚未启用（start_date=%s）' % sd)
            continue
        stamps = []
        for day, jobs in history.items():
            rec = (jobs or {}).get(jid) or {}
            # guard --dry 的记录 ok=true 但带 dry=true，不能当真实运行
            if rec.get('ok') and not rec.get('dry') and rec.get('at'):
                try:
                    stamps.append(datetime.datetime.strptime(
                        '%s %s' % (day, rec['at']), '%Y-%m-%d %H:%M:%S').replace(tzinfo=CST))
                except ValueError:
                    pass
        if stamps:
            last = max(stamps)
            hours = (now - last).total_seconds() / 3600.0
            expected = heartbeat.SCHEDULE[key]
            # 超出预期调度间隔 + 2h 宽限即判陈旧（每任务每天一次）
            status = 'OK' if hours <= 26.0 else 'STALE'
            result[key] = (status, hours,
                           'guard 记录 %s（%.1f 小时前）' % (last.strftime('%m-%d %H:%M'), hours))
            continue
        # guard 无记录时退回 flight/state.json 的 last_run
        try:
            with open(FLIGHT_STATE, encoding='utf-8') as f:
                fs = json.load(f)
            raw = fs.get('last_run')
            if raw and not fs.get('last_run_dry'):
                last = heartbeat.parse_ts(raw)
                if last:
                    hours = (now - last).total_seconds() / 3600.0
                    result[key] = ('OK' if hours <= 26.0 else 'STALE', hours,
                                   'flight 记录 %s（%.1f 小时前）' % (last.strftime('%m-%d %H:%M'), hours))
                    continue
            dry_note = '仅有演练记录，未真实运行' if raw else None
        except (OSError, ValueError):
            dry_note = None
        result[key] = ('UNKNOWN', None,
                       dry_note or 'guard 与 flight 均无执行记录')
    return result


def file_status(path, threshold, now):
    """返回 (状态, 距今小时, 最后更新时间文本)。"""
    try:
        mtime = datetime.datetime.fromtimestamp(os.path.getmtime(path), CST)
        hours = (now - mtime).total_seconds() / 3600.0
        status = 'OK' if hours <= threshold else 'STALE'
        return status, hours, mtime.strftime('%Y-%m-%d %H:%M')
    except OSError:
        return 'UNKNOWN', None, '文件不存在'


def collect(threshold):
    now = datetime.datetime.now(CST)
    rows = []
    guard_status = guard_job_status(now)
    for label, key in TASK_CHECKS:
        status, hours, note = guard_status.get(key, ('UNKNOWN', None, '无记录'))
        rows.append({'name': label, 'schedule': heartbeat.SCHEDULE[key],
                     'status': status, 'hours': hours,
                     'last': '%.1f 小时前' % hours if hours is not None else '—',
                     'note': note})
    for label, path, schedule in FILE_CHECKS:
        status, hours, last = file_status(path, threshold, now)
        rows.append({'name': label, 'schedule': schedule, 'status': status,
                     'hours': hours, 'last': last, 'note': last})
    return rows


def render_html(rows):
    abnormal = [r for r in rows if r['status'] != 'OK']
    title = '定时任务失联告警（%d 项异常）' % len(abnormal)
    body = ''.join(
        '<tr><td style="padding:7px 10px;border-bottom:1px solid #eee;white-space:nowrap">%s</td>'
        '<td style="padding:7px 10px;border-bottom:1px solid #eee;color:#c0392b">%s</td>'
        '<td style="padding:7px 10px;border-bottom:1px solid #eee">%s</td>'
        '<td style="padding:7px 10px;border-bottom:1px solid #eee">%s</td></tr>'
        % (r['name'], r['status'], r['last'], r['note'])
        for r in abnormal)
    html = (
        '<div style="font-family:-apple-system,Segoe UI,Microsoft YaHei,sans-serif;'
        'font-size:14px;line-height:1.6;color:#222">'
        '<div style="font-size:17px;font-weight:600;color:#c0392b;padding-bottom:10px">%s</div>'
        '<table style="border-collapse:collapse;background:#fafafa;border-radius:6px">%s</table>'
        '<div style="margin-top:14px;color:#888;font-size:12px">'
        '本邮件由任务巡检自动发出。异常仅代表"到点未见运行痕迹"，'
        '不代表数据错误；请检查设备是否休眠、automation 是否被停用。</div></div>'
        % (title, body))
    return title, html


def gated(html):
    """保留用户既定的手机端邮件规范：retheme + gate（只记录不拦截）。"""
    try:
        if GUARD_DIR not in sys.path:
            sys.path.insert(0, GUARD_DIR)
        import mailkit
        html = mailkit.retheme(html)
        mailkit.gate(html, 'watchdog')
    except Exception as exc:  # noqa: BLE001
        common.log('mail gate unavailable: %s' % exc, level='WARN')
    return html


def main(argv=None):
    ap = argparse.ArgumentParser(description='定时任务失联巡检')
    ap.add_argument('--dry', action='store_true', help='只巡检不发信')
    ap.add_argument('--hours', type=float, default=48.0, help='产物文件陈旧阈值（小时）')
    args = ap.parse_args(argv)

    rows = collect(args.hours)
    for r in rows:
        print('[%s] %-18s 预期 %-12s 最后 %s' % (
            r['status'], r['name'], str(r['schedule']), r['last']))
        if r['status'] != 'OK':
            print('       -> %s' % r['note'])

    abnormal = [r for r in rows if r['status'] != 'OK']
    if not abnormal:
        print('ALL_OK')
        return 0

    subject, html = render_html(rows)
    if args.dry:
        print('[DRY] ' + subject)
        return 0

    cfg = common.load_mail_config(MAIL_CFG)
    if not cfg:
        print('ALERT_SKIP: %s 不可用' % MAIL_CFG)
        return 1
    try:
        recipients = common.send_mail(subject, gated(html), cfg,
                                      subtype='html', sender_name='WorkBuddy 任务巡检')
        print('ALERT_SENT to ' + ', '.join(recipients))
    except Exception as exc:  # noqa: BLE001
        print('ALERT_FAILED: %s: %s' % (type(exc).__name__, str(exc)[:160]))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
