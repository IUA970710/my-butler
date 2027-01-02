import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
# -*- coding: utf-8 -*-
"""守卫：云端通知必须「投递成功才记账」，杜绝执行动态有、通知栏没有。

事故（2026-11-27 17:13 机票 ¥990 命中）：
  fetchNew 提前推进水位 + REPLACE 取消在跑的 worker → 通知永久丢失。
固定为：逐条投递台账 + NonCancellable 原子投递 + APPEND_OR_REPLACE + 回前台补拉。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / 'app' / 'app' / 'src' / 'main' / 'java' / 'com' / 'example' / 'butler'
PREFS = APP / 'data' / 'Preferences.kt'
REPO = APP / 'data' / 'NoticeRepository.kt'
POLL = APP / 'notify' / 'PollWorker.kt'
MAIN = APP / 'MainActivity.kt'


def test_shown_ledger_exists():
    src = PREFS.read_text(encoding='utf-8')
    assert 'KEY_SHOWN_NOTICES' in src, '缺少逐条投递台账 key'
    assert 'fun markNoticeShown' in src and 'getShownNoticeIds' in src


def test_fetch_new_never_advances_watermark_before_delivery():
    src = REPO.read_text(encoding='utf-8')
    i = src.index('suspend fun fetchNew(')
    body = src[i:src.index('\n    /** 测试用', i)]
    assert 'setLastNoticeId' not in body, \
        'fetchNew 不得提前推进水位，否则投递失败会永久漏弹'
    assert 'getShownNoticeIds' in body, '必须按投递台账筛选'
    assert '24 * 60 * 60 * 1000L' in body, '窗口放宽到 24h，不再因 30 分钟过期漏掉机票命中'
    assert 'flight_hit' in body, '需保留升级时机票命中的一次性补救'


def test_mark_processed_after_show():
    src = REPO.read_text(encoding='utf-8')
    i = src.index('fun markProcessed(')
    body = src[i:src.index('\n    }', i) + 6]
    assert 'markNoticeShown' in body, '投递成功后必须逐条记账'


def test_poll_atomic_delivery_and_no_cancel():
    src = POLL.read_text(encoding='utf-8')
    assert 'APPEND_OR_REPLACE' in src, 'REPLACE 会掐掉正在投递的 worker'
    assert 'ExistingWorkPolicy.REPLACE' not in src
    assert 'NonCancellable' in src, '弹窗+记账必须是不可打断的原子动作'
    assert 'repo.markProcessed(listOf(n))' in src, '必须每条通知投递成功后立即记账'
    assert 'repo.markProcessed(fresh)' not in src, '禁止投递前批量记账'


def test_foreground_resume_repolls():
    src = _app_src_mod.activity_all()
    i = src.index('override fun onResume()')
    seg = src[i:i + 400]
    assert 'PollWorker.triggerNow(this)' in seg, '回前台必须补拉一次'
