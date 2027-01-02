# -*- coding: utf-8 -*-
"""A366 首页“最新提醒 → 查看详情”根治守卫（2026-12-28）。

真证：v263 首页最新提醒=本地20:00医保，整卡可点；实际点“查看详情”仍停首页。
根因：首页卡只对报告 target(weather/etf/flight) 写入 incomingNotice，医保/房租等通用
提醒 target 为空被静默丢弃；本地闹钟系统通知同样空 target，进 effect 后只清空无去向。
用户澄清的目标页：必须直达现有「本地任务」清单（原「情报 → 本地任务」同一屏，
保留编辑/删除/开关），不是新建全屏提醒详情、不是弹窗、不是报告页。

锁定：报告直达原报告不回归；通用首页卡与系统通知（含v263空target旧PendingIntent、
v264旧哨兵）统一进现有本地任务；真空白仍清空；A324不弹任何通知详情窗。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / 'app/app/src/main/java/com/example/butler'
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
MAIN = _app_src_mod.activity_all()
NOTIFIER = (APP / 'notify/Notifier.kt').read_text(encoding='utf-8')
HUB = (APP / 'ui/ScreensCategory.kt').read_text(encoding='utf-8')
ALL_KT = '\n'.join(p.read_text(encoding='utf-8') for p in APP.rglob('*.kt'))


def _card(src=MAIN):
    # A379：首页通知卡点击逻辑已上提 AppRootController.openNoticeCard。
    return src[src.index('fun openNoticeCard('):src.index('// ---- 报告刷新 ----')]


def _effect(src=MAIN):
    return src[src.index('fun handleIncomingNotice()'):src.index('fun maybeShowPushGuide()')]


def _generic_branch(eff):
    return eff[eff.index('} else if (d.target.isBlank()) {'):]


def _normalizes_generic_card(src):
    card = _card(src)
    return ('.ifBlank { Notifier.TARGET_LOCAL_TASKS }' in card
            and 'incomingNotice.value = IncomingNotice(n.title' in card)


def _effect_routes_generic(eff):
    tail = _generic_branch(eff)
    return ('categoryRoute = "本地任务"' in tail and 'incomingNotice.value = null' in tail
            and 'showResults = false' in tail and 'showEdit = false' in tail)


def test_home_generic_notice_is_not_silently_dropped():
    card = _card()
    assert _normalizes_generic_card(MAIN), '首页医保/房租等通用提醒空target又被静默丢弃'
    assert 'val target = Notifier.targetForNotice(n.task_id, n.title).ifBlank { Notifier.TARGET_LOCAL_TASKS }' in card
    assert 'if (target.isNotBlank())' in card and 'incomingNotice.value = IncomingNotice(n.title' in card


def test_generic_notice_reuses_existing_local_tasks_screen_not_invented_detail():
    assert not (APP / 'ui/NoticeDetailScreen.kt').exists(), '必须撤掉自造提醒详情页，回到用户指定的现有本地任务页'
    assert 'NoticeDetailScreen' not in ALL_KT, '源码不得残留第二套提醒详情路由'
    direct = HUB[HUB.index('fun CategoryRouteScreen('):HUB.index('// A331：')]
    for token in ('if (route == "本地任务") {',
                  'LocalTasksScreen(localTasks, onBack, onAddLocal, onEditLocal, onDeleteLocal, onToggleLocal)',
                  'return'):
        assert token in direct, f'直接落地未复用现有本地任务屏及完整操作回调：{token}'
    # 原「情报→本地任务」子路由与其局部返回原样保留（旧A331守卫独立锁定）。
    assert 'LocalTasksScreen(localTasks, subBack, onAddLocal, onEditLocal, onDeleteLocal, onToggleLocal)' in HUB
    assert 'onOpenLocalTasks = { subRoute = "本地任务" }' in HUB


def test_effect_sends_generic_to_local_tasks_and_keeps_report_direct_chain():
    eff = _effect()
    assert 'if (d.target.isNotBlank() && !Notifier.resolvesToLocalTasks(d.target)) {' in eff
    assert _effect_routes_generic(eff), '通用提醒 effect 未切到本地任务或未清互斥/消费态'
    blank = eff[eff.index('} else if (d.target.isBlank()) {'):eff.index('} else {', eff.index('} else if (d.target.isBlank()) {'))]
    assert 'incomingNotice.value = null' in blank, '真正空target兜底仍须清空，不阻塞PushGuide'
    # 报告分支旧能力不回归。
    for token in ('showResults = true', 'requestResultsPage(', 'jumpToken++', 'CloudData.loadReportHtml'):
        assert token in eff
    assert 'resultsPagerState.requestScrollToPage(page)' in _app_src_mod.read('MainActivity.kt')
    when_pos = MAIN.index('when {', MAIN.index('Box(Modifier.fillMaxSize())'))
    assert 'incomingNotice.value?.target ==' not in MAIN[when_pos:when_pos+500], '通用提醒不再另开顶层独立页，应复用categoryRoute本地任务'
    assert 'c.categoryRoute != null -> CategoryRouteScreen(' in MAIN


def test_notifier_contract_new_and_old_pending_intents_route_to_local_tasks():
    assert 'const val TARGET_LOCAL_TASKS = "__local_tasks__"' in NOTIFIER
    assert 'const val LEGACY_TARGET_NOTICE = "__notice_detail__"' in NOTIFIER
    assert 'target == TARGET_LOCAL_TASKS || target == LEGACY_TARGET_NOTICE' in NOTIFIER
    assert 'putExtra(EXTRA_TARGET, target.ifBlank { TARGET_LOCAL_TASKS })' in NOTIFIER, '本地医保等空target系统通知仍无去向'
    nf = MAIN[MAIN.index('private fun noticeFrom('):MAIN.index('override fun onNewIntent(')]
    assert '.ifBlank { Notifier.TARGET_LOCAL_TASKS }' in nf, 'v263旧通用PendingIntent空target必须升级后直达本地任务'
    # 报告映射仍逐项保留；通用哨兵不得混入报告tab推断。
    for mapping in ('taskId == "flight_hit" || taskId.startsWith("flight_") -> "flight"',
                    'taskId == "etf" || taskId.startsWith("etf_") -> "etf"',
                    'taskId == "weather" || taskId.startsWith("weather_") -> "weather"',
                    'else -> ""'):
        assert mapping in NOTIFIER, f'旧报告target映射回归：{mapping}'
    eff = _effect()
    assert 'requestResultsPage(' in eff and 'resultsPagerState.requestScrollToPage(page)' in _app_src_mod.read('MainActivity.kt') and 'CloudData.loadReportHtml' in eff


def test_direct_local_tasks_back_returns_home_while_original_child_back_stays_local():
    # 纯状态机：两类入口同一页面，返回目标各自为首页/父大类。
    def back(entered_from_home):
        return 'HomeScreen' if entered_from_home else 'CategoryHub'
    assert back(True) == 'HomeScreen' and back(False) == 'CategoryHub'
    sig = HUB[HUB.index('fun CategoryRouteScreen('):HUB.index('// A331：')]
    assert 'LocalTasksScreen(localTasks, onBack,' in sig, '直接入口返回必须走顶层onBack，不能传只会清null的subBack'
    assert 'val subBack = { subRoute = null }' in HUB and 'LocalTasksScreen(localTasks, subBack' in HUB
    assert len((APP / 'MainActivity.kt').read_text(encoding='utf-8').splitlines()) <= 650, 'MainActivity超650行硬上限'


def test_fault_injection_old_swallow_or_wrong_page_turns_red():
    # 故障1：首页空target不归一（v263旧实现）→ 静默丢弃。
    old_card = MAIN.replace('Notifier.targetForNotice(n.task_id, n.title).ifBlank { Notifier.TARGET_LOCAL_TASKS }', 'Notifier.targetForNotice(n.task_id, n.title)')
    assert old_card != MAIN and not _normalizes_generic_card(old_card)
    # 故障2：effect把通用目标误当报告或只消费不落地（v263旧实现）。
    wrong_eff = _effect().replace('showResults = false', 'showResults = true')
    assert wrong_eff != _effect() and not _effect_routes_generic(wrong_eff)
    drop_eff = _effect().replace('categoryRoute = "本地任务"', '/* dropped */')
    assert drop_eff != _effect() and not _effect_routes_generic(drop_eff)
    # 故障3：自造已撤详情页回潮必须被同一检出函数判红。
    def invented_detail(src):
        return 'NoticeDetailScreen' in src or (APP / 'ui/NoticeDetailScreen.kt').exists()
    assert not invented_detail(ALL_KT)
    assert invented_detail(ALL_KT + '\nNoticeDetailScreen(d)')
