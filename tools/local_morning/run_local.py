#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地早报点火器：让 Windows 计划任务调用新工作区的新版链路。

背景（2026-11-27 双轨事故）：
  旧计划任务原本直接指向 2026-11-24 旧工作区的 guard.py，用旧版代码发信，
  导致"合封改动已上线、本地却仍发旧版 + 独立异动邮件"。
  本脚本把发信权收敛到当前工作区（单一数据源）：注入指向新工作区的环境变量，
  再调用新版 guard.py --due。计划任务只需指向本文件，代码升级对新任务自动生效。

用法（计划任务）：
  python run_local.py            # 正常：跑当前到期的早报任务（发信）
  python run_local.py --dry      # 演练：全链路照跑但不发信
"""
import os
import sys
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.normpath(os.path.join(HERE, '..', '..'))
BACKEND = os.path.join(PROJECT, 'backend')
SCRIPTS = os.path.join(BACKEND, 'scripts')
REBUILD = os.path.join(SCRIPTS, 'rebuild')
GUARD = os.path.join(REBUILD, 'guard')

# 所有共享模块/配置指向当前工作区，避开旧的 _shared 双副本漂移。
ENV = dict(os.environ,
           PYTHONUTF8='1', PYTHONIOENCODING='utf-8',
           WB_SHARED=SCRIPTS + '/shared',
           WB_REBUILD=REBUILD,
           WB_WEATHER=SCRIPTS + '/weather',
           WB_GUARD_DIR=GUARD,
           WB_GUARD_STATE=os.path.join(GUARD, 'state.json'),
           PY=sys.executable,
           PROJECT=PROJECT,
           # daily_update.py 的 OUT = dirname(ROOT)/output = backend/scripts/output
           OUT=os.path.join(SCRIPTS, 'output'),
           REPORTS_DIR=os.path.join(BACKEND, 'data', 'reports'),
           STORAGE_BACKEND='github',
           # A9：机票命中只发 APP 弹窗，不发邮件（A5 未经确认不发信）。
           # 2026-11-26 合封后发信权收归早报，机票邮件是邮件时代遗留，本地链路关闭。
           FLIGHT_NO_MAIL='1')

if '--dry' in sys.argv:
    ENV['ETF_NO_MAIL'] = '1'

cmd = [sys.executable, os.path.join(GUARD, 'guard.py'), '--due']
if '--force' in sys.argv:
    cmd.append('--force')
if '--dry' in sys.argv:
    cmd.append('--dry')

print('[local_morning] 工作区:', PROJECT)
print('[local_morning] 调用:', ' '.join(cmd))
sys.stdout.flush()
rc = subprocess.call(cmd, cwd=GUARD, env=ENV)

# 2026-11-27 APP 无弹窗事故：guard 成功后把通知 + 报告发布到私有仓库，
# 供 APP 轮询。演练（--dry）不发布，绝不污染真实数据/水位。
if rc == 0 and '--dry' not in sys.argv:
    print('[local_morning] 发布通知与报告到 APP...')
    sys.stdout.flush()
    try:
        pub = subprocess.call([sys.executable, os.path.join(HERE, 'publish_app.py')],
                              cwd=HERE, env=ENV)
        if pub != 0:
            print('[local_morning] 发布失败 rc=%d（不影响邮件，但 APP 数据会旧）' % pub)
    except Exception as exc:
        print('[local_morning] 发布异常（不影响邮件）：%s' % exc)

sys.exit(rc)
