#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修复后强制同类审计自检器（A247）。

用户 2026-12-15 质问：「有同类型的问题为什要我问你才能修复呢？不能自己自检自查吗？」
根因不是态度，是工作循环缺一步：只有「点名 bug → 修 → 宣布完成」，
没有「修完 → 同类对象/层级/路径穷举 → 确认后才宣布完成」的强制动作。

强制流程（跨项目）：任何 bug 修复类改动，在说「已修/已完成」之前必须：
  1. 跑本脚本，按改动文件命中域输出矩阵；
  2. 逐项确认每个维度的同类对象都已覆盖（不是只看点名样例）；
  3. 把确认结果写进交付的「已验证 / 未验证 / 本机不可验证」三类；
  4. 用户说出「还有没有同类问题」「为什么我要问你」= 流程失守信号，
     当场补做审计 + 复盘 + 更新硬约束清单，不许当成新需求重做一遍。

用法：
  python tools/same_class_audit.py --files tools/ci_commit_results.py backend/src/butler/runner.py
  python tools/same_class_audit.py --topic cloud_commit
"""
import os
import sys
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..'))

# 通用边界：任何改动都要过一遍，不管命中哪个域。
COMMON_DIMENSIONS = [
    ('对象', '同类对象是否全查（天气/ETF/机票去程/返程/自定义；所有渠道；所有页面）'),
    ('层级', '配置→执行→写结果→持久化→提交上云→云端读回→通知→APP 展示，缺任一层不算修好'),
    ('时间', '6 个静态槽 / 任意 HH:mm / 跨天 / 周末 / 时区 / 迟到补跑'),
    ('边界', '幂等 / 失败重试 / 旧数据兼容 / 双源一致 / 并发写入'),
]

# 域规则：match 是路径/文件名片段；guards 是该域已有的机器化守卫。
RULES = [
    {
        'id': 'cloud_commit',
        'label': '云端提交 / 数据落盘',
        'match': ['ci_commit_results', '.github/workflows/', 'publish_app',
                  'cloud_watchdog', 'git_atomic_push'],
        'dimensions': [
            ('收集路径', '默认收集 / 显式 --files / git push 降级 / 本机发布器，四条逐条问'),
            ('数据类型', 'runs jsonl / notices / reports / .manifest / state 去程 / state 返程 / app_update'),
            ('文件状态', 'tracked 改动 / untracked 新增 / .gitignore 排除项'),
            ('并发边界', '重取 HEAD 重试 / 通知按 id 合并 / 内容去重 / 空 tree 跳过'),
        ],
        'guards': [
            'backend/tests/test_run_result_cloud_commit_guard.py',
            'backend/tests/test_cloud_commit_same_class_guard.py',
            'backend/tests/test_flight_notice_state_dedup_guard.py',
            'backend/tests/test_ci_notice_dedup_guard.py',
        ],
    },
    {
        'id': 'scheduler',
        'label': '调度 / 通知 / 幂等',
        'match': ['butler/runner.py', 'butler/scheduler.py', 'butler/cli.py',
                  'tasks.json', 'jobs.json', 'scheduled.yml'],
        'dimensions': [
            ('对象', '天气 / ETF / 机票去程 / 返程 / 自定义任务，含 APP 新建 custom-*'),
            ('触发通道', '原生 cron / 外部准点 / catch_up 迟到 / sweep 整槽漏跑 / watchdog / 手动 force'),
            ('链路', '调度决策→执行→write_result→提交→read_results→_slot_done→通知→APP 拉取'),
            ('边界', '提前执行 lead / 迟到上界 / 准点让路 / 跨天下一次槽 / 旧任务删除'),
        ],
        'guards': [
            'backend/tests/test_run_result_cloud_commit_guard.py',
            'backend/tests/test_task_lifecycle_guard.py',
            'backend/tests/test_app_new_task_slot_tag_guard.py',
        ],
    },
    {
        'id': 'flight',
        'label': '机票渠道 / 兜底 / 报告',
        'match': ['rebuild/flight/', 'promotion_contract', 'flight_return'],
        'dimensions': [
            ('对象', '去程 + 返程；travelpayouts / 南航 / 龙江 / 春秋 / 海南（新海航）/ 长龙 / 吉祥，逐家查'),
            ('层级', 'resilience 重试 / config+template 兜底 / 报告生成 / state 水位 / 通知'),
            ('降级', '502/405/超时是否兜底补发；降级横幅是否逐家诚实披露'),
            ('报告', 'flight.html 与 flight_return.html 不得互相覆盖；机会榜不退化为同分'),
        ],
        'guards': [
            'backend/tests/test_same_class_rollout_guard.py',
            'backend/tests/test_flight_return_route_guard.py',
            'backend/tests/test_channel_degradation_honesty_guard.py',
        ],
    },
    {
        'id': 'ui',
        'label': 'APP UI / 主题 / 交互',
        'match': ['app/app/src/main', 'compose', 'Screens', 'design-system'],
        'dimensions': [
            ('页面', '首页 / 提醒 / 报告 / 资产 / 任务设置，所有用到该组件的页面'),
            ('主题', '浅色 + 深色同时验证，禁止只改一端'),
            ('首帧', '冷启动首帧 / 无横向滚动 / 手势不回归 / 触控热区'),
            ('预览', '改哪个组件就 record 哪些快照基线；elevation 会画 shadow'),
        ],
        'guards': [
            'backend/tests/test_render_guard.py',
            'backend/tests/test_app_theme_dark_mode_guard.py',
            'backend/tests/test_ui_contrast_guard.py',
            'backend/tests/test_ui_chip_layout_guard.py',
        ],
    },
]


def match_rules(files, topic=None):
    if topic:
        hit = [r for r in RULES if r['id'] == topic]
        return hit
    joined = ' '.join(files)
    return [r for r in RULES if any(m in joined for m in r['match'])]


def render(files, topic=None):
    hit = match_rules(files, topic)
    out = ['# 同类审计矩阵（修完 bug 宣布完成前必须逐项确认）', '']
    if not hit:
        out += ['未命中特定域，只查通用边界：', '']
        rules = []
    else:
        rules = hit
    for r in rules:
        out += ['## %s（%s）' % (r['label'], r['id']), '',
                '| 维度 | 必检项 |', '|---|---|']
        for dim, desc in r['dimensions'] + COMMON_DIMENSIONS:
            out.append('| %s | %s |' % (dim, desc))
        out += ['', '守卫覆盖：']
        missing = []
        for g in r['guards']:
            exists = os.path.isfile(os.path.join(ROOT, g.replace('/', os.sep)))
            out.append('  - [%s] %s' % ('x' if exists else ' ', g))
            if not exists:
                missing.append(g)
        if missing:
            out.append('  **守卫缺口：%d 项文件不存在，需确认是否该补。**' % len(missing))
        out.append('')
    out += ['## 交付前自检', '',
            '- [ ] 每个维度的同类对象都已覆盖（不是只验证点名样例）',
            '- [ ] 新增/放宽的守卫断言覆盖矩阵每一类，含故障注入',
            '- [ ] 交付写清「已验证 / 未验证 / 本机不可验证」三类',
            '- [ ] 全量门禁跑过，确认已修好的功能未回归', '']
    return '\n'.join(out)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--files', nargs='*', default=[])
    ap.add_argument('--topic', choices=[r['id'] for r in RULES])
    ap.add_argument('--list', action='store_true', help='只列已登记的域')
    a = ap.parse_args(argv)
    if a.list:
        for r in RULES:
            print('%s  %s  (%d 维)' % (r['id'], r['label'], len(r['dimensions'])))
        return 0
    if not a.files and not a.topic:
        ap.error('需给 --files 或 --topic；--list 可列域')
    print(render(a.files, a.topic))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
