# -*- coding: utf-8 -*-
"""体检检查项：电源组（原样从 doctor.py 移出，逻辑不变）。

FIXES 等共享状态来自 doctor_core，主文件 re-export 这些函数后
CHECKS 列表仍可照常引用。
"""
import re
import subprocess

from doctor_core import FIXES


# --------------------------------------------------------------- C 电源
def _powercfg(*args):
    p = subprocess.run(['powercfg'] + list(args), capture_output=True, timeout=60)
    return p.returncode, (p.stdout or b'').decode('gbk', errors='replace')


def c_sleep_states():
    rc, out = _powercfg('/a')
    assert rc == 0, 'powercfg /a 执行失败'
    assert re.search(r'待机\s*\(S3\)', out), '系统不支持 S3 待机 —— 按月亮键休眠后无法靠 RTC 定时唤醒'
    hib = '尚未启用休眠' not in out and re.search(r'^\s*休眠\s*$', out, re.M)
    if not hib:
        return ('WARN', 'S3 可用；休眠未启用（不影响定时唤醒，仅断电时不保留会话）')
    return 'S3 待机可用，可供定时唤醒'


def c_unattended():
    rc, out = _powercfg('/q', 'SCHEME_CURRENT', 'SUB_SLEEP',
                        '7bc4a2f9-d8fc-4469-b07b-33eb785aaca0')
    m = re.search(r'当前交流电源设置索引:\s*0x([0-9a-fA-F]+)', out or '')
    if rc == 0 and m:
        sec = int(m.group(1), 16)
        if 0 < sec <= 120:
            FIXES.append('提高"无人参与睡眠超时"（需管理员）：powercfg /setacvalueindex '
                         'SCHEME_CURRENT SUB_SLEEP 7bc4a2f9-d8fc-4469-b07b-33eb785aaca0 900')
            return ('WARN', '无人参与睡眠超时仅 %d 秒（保活机制已覆盖，但建议调到 900 秒）' % sec)
        return '无人参与睡眠超时 %d 秒' % sec
    return ('WARN', '无人参与睡眠超时未显式设置（系统默认约 2 分钟，由保活机制兜底）')


def c_waketimers():
    rc, out = _powercfg('/waketimers')
    if rc != 0:
        return ('WARN', '唤醒定时器列表需管理员权限读取，跳过（以任务 WakeToRun 为准）')
    n = len(re.findall(r'(每日早报|早报闹钟|早报巡检)', out))
    if n:
        return '已登记 %d 个唤醒定时器' % n
    return ('WARN', '未读到已登记的唤醒定时器（可能尚未进入排程）')
