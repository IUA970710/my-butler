# -*- coding: utf-8 -*-
"""守卫：机票机会分强提醒渠道（2026-11-28）。

高分票（机会分 ≥75）走独立渠道带声音+震动；普通票保持原横幅行为。
不改 Notice Gson 数据类，靠标题解析兼容旧通知。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / 'app' / 'app' / 'src' / 'main' / 'java' / 'com' / 'example' / 'butler'
NOTIFIER = APP / 'notify' / 'Notifier.kt'
POLL = APP / 'notify' / 'PollWorker.kt'


def test_strong_channel_exists():
    src = NOTIFIER.read_text(encoding='utf-8')
    assert 'CHANNEL_STRONG' in src, '缺少机会分强提醒渠道'
    assert '"低价票强提醒"' in src, '渠道须有中文名便于用户管理'
    assert 'enableVibration(true)' in src and 'enableLights(true)' in src, \
        '强提醒渠道必须开启震动+呼吸灯'


def test_show_accepts_strong_flag():
    src = NOTIFIER.read_text(encoding='utf-8')
    assert 'strong: Boolean = false' in src, 'Notifier.show 须支持 strong 参数且默认关闭'
    assert 'if (strong) CHANNEL_STRONG else CHANNEL_ID' in src, \
        '必须按 strong 选渠道'


def test_poll_parses_score_from_title():
    src = POLL.read_text(encoding='utf-8')
    assert '机会分' in src and 'Regex' in src, 'PollWorker 须从标题解析机会分'
    assert '>= 75' in src, '强提醒阈值须为 75'
    assert 'getOrDefault(false)' in src, '解析失败须降级为普通提醒，不得崩溃'


def test_no_notice_data_class_change():
    """不得改 Notice 数据类：Gson 缺字段会崩，靠标题解析更安全。"""
    src = (APP / 'data' / 'NoticeRepository.kt').read_text(encoding='utf-8')
    assert 'opportunity_score' not in src, \
        '不应在 Notice 数据类加字段（旧通知缺字段有反序列化风险）'
