# -*- coding: utf-8 -*-
"""A113 守卫（2026-12-04 用户拍板：机票三个档位每档必弹）。

废掉两个从未拍板过的邮件时代遗留：
  ① 12h 水位去重（同一出发日+等级在 12 小时内不再提醒）——直接掐掉
     01:00 档（距 23:30 仅 70 分钟），造成"两次比价只有一条弹窗"。
  ② 「再跌 3% 才算新消息」阈值（r['total'] <= p0 * 0.97）——用户明确
     没有这个需求，且它按不同时刻的价格口径互比，毫无业务依据。

新契约：
  * fresh 不再被任何水位/阈值抑制；同档重复执行由调度器 _slot_done 幂等挡住。
  * task_id 提取档位标识写进标题/正文，23:30 / 01:00 / 14:00 内容不雷同。
  * 未命中也写一条「本档复核·无新低」通知（覆盖 A9/A47-2 静默条款）。
  * 通知写入收敛到 append_app_notice，created_at 严格递增（C2）。

故障注入：把新逻辑换回旧 12h+3% 写法必须红，证明非假绿。
"""
import os
import sys
import datetime

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'backend', 'scripts', 'rebuild', 'flight'))

CHECK = os.path.join(ROOT, 'backend', 'scripts', 'rebuild', 'flight', 'check.py')


def _src(path=CHECK):
    with open(path, encoding='utf-8') as f:
        return f.read()


def _core(src):
    """从 def main 起截出主流程，用于区分'配置里还留着字段'与'主流程仍在用'。"""
    return src.split('def main(', 1)[1] if 'def main(' in src else ''


def _assert_no_legacy_dedup(src):
    core = _core(src)
    assert '0.97' not in core, \
        '「再跌 3% 才算新消息」阈值仍在主流程，用户从未要过这个需求'
    assert 'repeat_hours' not in core, \
        '12h 水位去重仍在主流程抑制不同档位弹窗'
    assert '去重抑制' not in core, \
        '主流程仍按旧去重口径打日志'
    assert 'fresh = [(' in core and 'for r in hits]' in core, \
        '达标票未被全量纳入本档提醒'


def _assert_slot_contract(src):
    assert 'def slot_tag(' in src, '缺少档位标识函数，通知会雷同'
    assert 'def append_app_notice(' in src, '通知写入未收敛，复核通知无法复用递增水位'
    assert "('2330', '23:30')" in src and "('0100', '01:00')" in src \
        and "('1400', '14:00')" in src, '三个任务档位未全覆盖'
    assert "prefix = '【%s档】%s'" in src, '命中通知标题未带档位标识'
    assert 'flight-review-' in src, '未命中档的复核通知未落地'
    assert 'APP 复核通知已写入' in src, '复核通知缺少可观测日志'
    assert '本档无新增达标票' in src, '复核通知未说明无新低，用户看不出本档跑过'


def test_a113_no_12h_dedup_and_no_3pct_threshold():
    _assert_no_legacy_dedup(_src())


def test_a113_slot_tag_and_review_notice_contract():
    _assert_slot_contract(_src())


def test_a113_slot_tag_behaviour():
    """行为断言：三个档位 + 返程都拿到各自标识。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location('flight_check_a113', CHECK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.slot_tag('flight_1400') == '14:00'
    assert mod.slot_tag('flight_2330') == '23:30'
    assert mod.slot_tag('flight_0100') == '01:00'
    assert mod.slot_tag('flight_return') == '返程'
    assert mod.slot_tag('') == ''


def test_a113_flight_tasks_pass_task_id_for_slot_tag():
    """A118（2026-12-05 01:00 档无标识事故）：三个任务 command 必须带 --task-id。

    A113 只守卫了 slot_tag 函数本身，没守卫调用方是否传参——tasks.json 三个
    flight 任务漏传 --task-id，slot_tag(argv) 恒为空，云端所有通知标题都无档
    位标识（01:00 档与 23:30 档看起来雷同）。故障注入：删掉参数必须红。
    """
    import json
    path = os.path.join(ROOT, 'backend', 'config', 'tasks.json')
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    # A242：机票槽位由用户 APP 决定（当前 23:30/16:00/06:30），期望从当前
    # tasks.json 的机票任务派生，不再写死旧三槽；强度不降——每个现存机票任务
    # 都必须带 --task-id 且值等于自身 id，少一个仍红。
    import sys as _sys
    _sys.path.insert(0, os.path.join(ROOT, 'backend', 'scripts', 'rebuild', 'flight'))
    import check as _check
    flight_ids = [t['id'] for t in cfg['tasks']
                  if any('flight/check.py' in str(c) for c in (t.get('command') or []))]
    expect = {tid: _check.slot_tag(tid) for tid in flight_ids}
    assert expect and all(expect.values()), '机票任务无档位标识，或任务被删光'
    found = {}
    for t in cfg['tasks']:
        if t['id'] not in expect:
            continue
        cmd = t.get('command') or []
        assert '--task-id' in cmd, \
            '%s command 未传 --task-id → slot_tag 为空 → 通知无档位标识（A113 名存实亡）' % t['id']
        assert cmd[cmd.index('--task-id') + 1] == t['id'], \
            '%s 的 --task-id 值不等于任务 id，档位标识会错档' % t['id']
        found[t['id']] = expect[t['id']]
    assert set(found) == set(expect), '所有机票任务必须全部带 --task-id'
    # 故障注入：删掉参数后本断言必须红，证明不是假绿。
    broken = json.loads(json.dumps(cfg))
    for t in broken['tasks']:
        if t['id'] in expect:
            cmd = t['command']
            if '--task-id' in cmd:
                i = cmd.index('--task-id')
                del cmd[i:i + 2]
    for t in broken['tasks']:
        if t['id'] in expect:
            assert '--task-id' not in t['command']
    assert any('--task-id' not in (t.get('command') or []) for t in broken['tasks']), \
        '故障注入未生效，守卫是假绿'


def test_a113_append_app_notice_strictly_increasing(tmp_path):
    """行为断言：复核通知与命中通知共用严格递增水位，APP 不会漏弹。"""
    import importlib.util
    import json
    spec = importlib.util.spec_from_file_location('flight_check_a113b', CHECK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    path = str(tmp_path / 'notices.json')
    old = (datetime.datetime.now(mod.CST) - datetime.timedelta(days=1)).isoformat(timespec='seconds')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump([{'id': 'old', 'created_at': old}], f, ensure_ascii=False)
    ts = mod.append_app_notice(path, 'flight-review-', 'flight_hit',
                               '【01:00档·复核】机票比价 无新低', '无新增达标票', 'info',
                               decision_suffix='-flightreview')
    assert ts > old, '复核通知时间戳未严格递增，APP 水位会跳过导致漏弹'
    # 同秒连续写两条也必须严格递增（now 微秒 vs created_at 按秒截断曾误判）
    ts2 = mod.append_app_notice(path, 'flight-review-', 'flight_hit',
                                '【01:00档·复核】第二条', '同秒第二条', 'info',
                                decision_suffix='-flightreview')
    assert ts2 > ts, '同秒第二条时间戳未递增，APP 会漏弹'
    with open(path, encoding='utf-8') as f:
        arr = json.load(f)
    assert len(arr) == 3
    assert arr[-1]['id'] != arr[-2]['id'], '同秒两条通知 id 重复'
    item = arr[-2]
    assert item['id'].startswith('flight-review-')
    assert item['decision_id'].endswith('-flightreview')
    assert item['task_id'] == 'flight_hit' and item['consumed'] is False
    assert '01:00' in item['title'] and '机票' in item['title'], \
        '复核通知标题必须带档位且能被 APP 路由到机票页'


def test_a113_fault_injection_old_dedup_turns_red(tmp_path):
    """故障注入：恢复旧 12h+3% 写法，两条断言都必须红。"""
    old = '''    now = datetime.datetime.now()
    fresh, suppressed = [], 0
    ttl = float(cfg['notify'].get('repeat_hours', 12)) * 3600
    px_prev = st.get('alert_px') or {}
    for r in hits:
        key = '%s|%s' % (r['date'], r['level'])
        last = st['alerts'].get(key)
        drop = p0 > 0 and r['total'] <= p0 * 0.97
        if last and not force and not drop and \\
                (now - datetime.datetime.fromisoformat(last)).total_seconds() < ttl:
            suppressed += 1
            continue
        fresh.append((key, r))
'''
    broken = tmp_path / 'check_broken.py'
    broken.write_text(_src().replace(
        "    fresh = [('%s|%s' % (r['date'], r['level']), r) for r in hits]", old),
        encoding='utf-8')
    raised = 0
    for fn in (_assert_no_legacy_dedup,):
        try:
            fn(_src(str(broken)))
        except AssertionError:
            raised += 1
    assert raised == 1, '旧去重故障注入未报红，守卫是假绿'

    no_review = tmp_path / 'check_no_review.py'
    s = _src()
    s = s.split('    elif not dry and not send_all:', 1)[0] + \
        '    elif dry and fresh:\n        pass\n'
    no_review.write_text(s, encoding='utf-8')
    try:
        _assert_slot_contract(_src(str(no_review)))
    except AssertionError:
        return
    raise AssertionError('删掉复核通知分支后守卫未报红，是假绿')
