# -*- coding: utf-8 -*-
"""机票自检隔离守卫：自检绝不许写生产 notices.json / flight.html。

背景（2026-11-27 12:00 事故）：
  selftest_flight.py 只隔离 FLIGHT_CFG/FLIGHT_STATE，没隔离 NOTICES_FILE，
  每次体检都用假价格（¥710/¥770）往生产通知文件写 flight_hit，
  造成假弹窗 + 同时间戳污染（硬约束 C2）。本守卫锁定隔离清单完整。
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REBUILD = os.path.normpath(os.path.join(HERE, '..', 'scripts', 'rebuild'))
SELFTEST = os.path.join(REBUILD, 'flight', 'selftest_flight.py')


def test_selftest_isolates_all_check_outputs():
    src = open(SELFTEST, encoding='utf-8').read()
    env_block = re.search(r"env = \{(.*?)\}", src, re.S)
    assert env_block, '未找到自检 env 隔离块'
    block = env_block.group(1)
    for key in ('FLIGHT_CFG', 'FLIGHT_STATE', 'NOTICES_FILE', 'REPORTS_DIR'):
        assert key in block, '自检未隔离 %s —— 会污染生产数据' % key


def test_notices_file_points_into_tmp():
    src = open(SELFTEST, encoding='utf-8').read()
    assert re.search(r"'NOTICES_FILE':\s*os\.path\.join\(tmp,", src), \
        'NOTICES_FILE 必须指向 tmp 目录'
