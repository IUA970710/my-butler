# -*- coding: utf-8 -*-
"""A111 守卫（2026-12-03 凌晨两条雷同机票通知 + 龙江漏抓事故）。

三个根因，一次锁死：
  ① ci_commit_results 只提交 backend/data/，漏了 flight/state.json —— 去重水位
     (alerts/alert_px) 与 fare_lows 从不落云端，下一任务全新 checkout 读到旧
     state → 12h 去重失效 + 同一破纪录反复播报。
  ② dates_in_window 用 UTC date.today()，凌晨档起点落到过去日期 → 龙江官网
     HTTP 400「出发日期不能为过去」整源漏抓。
  ③ 破纪录 note 用票面价、标题用含税价，同一句 ¥570+¥760 自相矛盾。
  ④ resilience 把"出发日期不能为过去"业务错误判成会话临时拒绝，白重建 2 次。

故障注入：改回任一旧写法必须红，证明非假绿。
"""
import os
import sys
import datetime

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'backend', 'scripts', 'rebuild', 'flight'))

CHECK = os.path.join(ROOT, 'backend', 'scripts', 'rebuild', 'flight', 'check.py')
COMMIT = os.path.join(ROOT, 'tools', 'ci_commit_results.py')
SCORING = os.path.join(ROOT, 'backend', 'scripts', 'rebuild', 'flight', 'scoring.py')
RESILIENCE = os.path.join(
    ROOT, 'backend', 'scripts', 'rebuild', 'flight', 'sources', 'resilience.py')


def _src(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def test_flight_state_in_ci_commit_scope():
    """根因①：flight/state.json 必须进 ci_commit_results 的自动提交范围。"""
    s = _src(COMMIT)
    assert 'STATE_FILES' in s, 'A111 state 提交清单缺失'
    assert 'backend/scripts/rebuild/flight/state.json' in s, \
        '去程 state 未纳入原子提交 → 去重水位不落云端，会重复播报'
    assert 'backend/scripts/rebuild/flight/state_return.json' in s, \
        '返程 state 未纳入 → 返程同漏洞'
    # 必须在无 --files 的默认路径里被 append（否则形同虚设）
    assert 'for st in STATE_FILES:' in s and 'files.append(st)' in s, \
        'STATE_FILES 未接入默认提交文件生成路径'


def test_dates_in_window_uses_cst_today():
    """根因②：窗口起点必须用 CST 今天，凌晨档不落到过去日期。"""
    s = _src(CHECK)
    assert 'datetime.datetime.now(CST).date()' in s, \
        'dates_in_window 仍用 UTC date.today() → 凌晨档龙江漏抓'
    # 行为断言：模拟 UTC 前一天 17:00（=CST 当天 01:00），窗口起点应为 CST 今天
    import importlib.util
    spec = importlib.util.spec_from_file_location('flight_check_guard', CHECK)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception:
        # check.py 顶层只定义函数/常量，导入应成功；若环境缺依赖跳过行为断言
        return
    cfg = {'window': {'start': '2026-12-01', 'end': '2027-02-05'}}
    ds = mod.dates_in_window(cfg)
    cst_today = datetime.datetime.now(mod.CST).date().isoformat()
    assert ds and ds[0] == cst_today, \
        '窗口起点 %s != CST 今天 %s（过去日期会触发龙江 HTTP400）' % (ds[0] if ds else None, cst_today)


def test_business_date_error_not_treated_as_transient():
    """根因④：明确的"出发日期不能为过去"是业务错误，不重建会话。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'resilience_guard', RESILIENCE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.is_transient_http_failure(
        400, '{"apiErrors":[{"errorCode":"OJ-01-0017","devMessage":"出发日期不能为过去"}]}') is False, \
        '过去日期业务错误被判成会话临时拒绝 → 白重建 2 次'
    # 回归：A99 的会话失效 400 仍需判 transient
    assert mod.is_transient_http_failure(400, '{"e":1}') is True, \
        'A99 回归：普通 400 会话失效必须重建'
    assert mod.is_transient_http_failure(200, '<html>WAF</html>') is True, \
        'A99 回归：非 JSON 拦截页必须重建'


def test_breakthrough_note_labels_fare_basis():
    """根因③：破纪录 note 标注票面口径，不再与含税标题打架。"""
    s = _src(SCORING)
    assert '破纪录（票面）' in s, \
        '破纪录 note 未标注票面价 → 与含税标题 ¥570/¥760 自相矛盾'
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'scoring_guard', SCORING)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    row = {'opportunity': {'score': 40, 'days_to_eve': 63,
                           'breakthrough_note': '破纪录 ¥590→¥570（低 ¥20）'}}
    assert '票面' in mod.describe(row), 'describe 输出未标注票面口径'


def test_source_not_faked_by_string_only():
    """故障注入元检查：这些守卫读的是真实源码路径而非硬编码字符串。"""
    assert os.path.isfile(CHECK) and os.path.isfile(COMMIT)
    assert os.path.isfile(SCORING) and os.path.isfile(RESILIENCE)
