# -*- coding: utf-8 -*-
"""A43 守卫（2026-11-29 用户实测事故）：机会榜全 40 分根治。

事故链：
  1) flight/state.json 被 .gitignore 排除 → 云端 runner 每次全新 checkout 都没有；
  2) price_score（依赖历史中位价）+ breakthrough_score（依赖基准票）全归零；
  3) 只剩时间分，前 5 张票都在除夕 7 天内全是 40 → 机会榜 5 行清一色 40.0。
用户上一版（本地有 state）是 66.2/64.0/62.9/61.2/56.8，可区分。

三条硬约束：
  - state.json 是公开机票价格快照（非 A6 财务/健康敏感数据），必须入库；
  - 云端 refresh-report 重算后必须提交 state，快照才能累积；
  - 机会分全同分判定为退化，拒绝写坏报告 + CI 红灯。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'backend' / 'scripts'
sys.path.insert(0, str(SCRIPTS / 'rebuild' / 'flight'))
import check as flight_check  # noqa: E402


def _opp(score):
    return {'opportunity': {'score': score}}


def test_state_not_gitignored():
    """state.json 必须可入库，否则云端 checkout 读不到历史快照。"""
    gi = (ROOT / '.gitignore').read_text(encoding='utf-8')
    assert 'backend/scripts/rebuild/flight/state.json' not in [
        line.strip() for line in gi.splitlines()
        if line.strip() and not line.strip().startswith('#')
    ], 'flight/state.json 不能仍在 .gitignore（公开机票快照，须入库供云端评分）'


def test_state_file_has_snapshots():
    """本地入库的 state 必须含真实历史快照，云端 checkout 才有评分依据。"""
    import json
    p = SCRIPTS / 'rebuild' / 'flight' / 'state.json'
    assert p.exists(), 'state.json 必须存在并随仓库入库'
    st = json.loads(p.read_text(encoding='utf-8'))
    assert len(st.get('snapshots') or []) >= 5, '历史快照至少 5 条，价格分才算得出'
    assert st.get('learn') or st.get('last_best'), '需有基准/锚点供突破分使用'
    # A52-A：按出发日的历史最低价纪录必须随 state 上云，否则云端重算无纪录可比，
    # 突破分会全 0（与 A43 快照缺失导致的全 40 同类事故）。
    lows = st.get('fare_lows') or {}
    assert len(lows) >= 20, 'fare_lows 至少覆盖 20 个出发日，实际 %d' % len(lows)
    assert all(isinstance(v, dict) and v.get('low', 0) > 0 for v in lows.values()), \
        '每条纪录必须是正数最低票价'


def test_workflow_commits_state_on_flight():
    """A240：refresh-report 重算机票后必须把 state 一起原子提交。
    原用 git add -f + 裸 push，被并发提交拒后吞失败 → 改走 ci_commit_results.py。"""
    wf = (ROOT / '.github' / 'workflows' / 'refresh-report.yml').read_text(encoding='utf-8')
    i = wf.index('- name: Commit refreshed report')
    j = wf.find('\n      - name: ', i + 5)
    step = wf[i:j if j > 0 else len(wf)]
    code = '\n'.join(l for l in step.splitlines() if not l.strip().startswith('#'))
    assert 'backend/scripts/rebuild/flight/state.json' in code, \
        'flight 重算后必须把 state.json 纳入提交，否则快照无法累积'
    assert 'ci_commit_results.py' in code, 'state 必须走原子提交工具上云（A70）'


def test_workflow_fails_on_degenerate_score():
    """云端重算检测到全同分退化时必须红灯，拒绝覆盖好报告。"""
    wf = (ROOT / '.github' / 'workflows' / 'refresh-report.yml').read_text(encoding='utf-8')
    assert 'FLIGHT_SCORE_DEGENERATE' in wf, 'workflow 必须检测退化标记'


def test_degenerate_detection_all_same():
    """前 5 名分数全同 → 退化 True。"""
    rows = [_opp(40.0) for _ in range(5)]
    assert flight_check.opportunity_scores_are_degenerate(rows) is True


def test_degenerate_detection_distinct():
    """分数可区分 → 不退化（上一版正常数据的形态）。"""
    rows = [_opp(s) for s in (66.2, 64.0, 62.9, 61.2, 56.8)]
    assert flight_check.opportunity_scores_are_degenerate(rows) is False


def test_degenerate_detection_real_mixed():
    """真实三维分数形态（时间分相同但价格/突破不同）→ 不退化。"""
    rows = [
        {'opportunity': {'score': 40.0}},
        {'opportunity': {'score': 38.5}},
        {'opportunity': {'score': 35.2}},
        {'opportunity': {'score': 30.0}},
        {'opportunity': {'score': 28.8}},
    ]
    assert flight_check.opportunity_scores_are_degenerate(rows) is False


def test_export_refuses_degenerate():
    """export_app_report 遇退化必须打标记并跳过写报告。"""
    src = (SCRIPTS / 'rebuild' / 'flight' / 'check.py').read_text(encoding='utf-8')
    start = src.index('def export_app_report')
    end = src.index('def opportunity_scores_are_degenerate')
    fn = src[start:end]
    assert 'opportunity_scores_are_degenerate(rows)' in fn, '写报告前必须检测退化'
    assert 'FLIGHT_SCORE_DEGENERATE' in fn, '退化必须打标记供 CI 判失败'
    assert fn.index('opportunity_scores_are_degenerate(rows)') < fn.index('with open(out'), \
        '检测必须在写报告之前'


def test_no_static_back_to_top_in_report():
    """A45：静态「回到顶部」按钮已从报告生成器移除——悬浮按钮改由 APP 层统一注入。
    报告 HTML 由 check.py 生成后被 APP 和邮件共用；静态按钮会混进邮件正文且常驻
    机会榜标题行，与悬浮按钮形成双入口。故生成器里禁止再有该按钮。"""
    src = (SCRIPTS / 'rebuild' / 'flight' / 'check.py').read_text(encoding='utf-8')
    assert 'href="#report-top"' not in src, '报告生成器禁止再有静态回到顶部链接'
    assert '↑ 回到顶部' not in src, '报告生成器禁止再有静态回到顶部文案'
