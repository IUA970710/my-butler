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
           STORAGE_BACKEND='github')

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
sys.exit(rc)
