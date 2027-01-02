# -*- coding: utf-8 -*-
"""A77 返程票（哈尔滨→深圳）隔离守卫。

用户 2026-12-01 17:38 拍板：只做 HRB→SZX 固定返程，比价日期可自选，航司仍锁三家，
沿用现行评分。核心风险是**去程/返程互相污染**：state 快照、报告文件、通知去重键
任一串台，就会出现"返程不出通知"或"两条线路互相压制"。本守卫锁死四套隔离。
"""
from _screens_src import screens_src
import os
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / 'backend/scripts/rebuild/flight/check.py'
TASKS = ROOT / 'backend/config/tasks.json'
STORE = ROOT / 'app/app/src/main/java/com/example/butler/data/CloudTaskStore.kt'
SCREENS = screens_src() + "\n" + _app_src_mod.pres_all()  # A94/A379: 全部 Screens*.kt + presentation 控制器
NOTIFIER = ROOT / 'app/app/src/main/java/com/example/butler/notify/Notifier.kt'
MAIN = ROOT / 'app/app/src/main/java/com/example/butler/MainActivity.kt'


def _read(p):
    return Path(p).read_text(encoding='utf-8')


def test_return_route_reverses_cfg_and_isolates_state_report_notice():
    """后端：--route return 必须反转航线 + 四套隔离，评分机制不改。"""
    src = _read(CHECK)
    assert 'def apply_return_route' in src, '缺返程配置变换函数'
    assert "if _arg(argv, '--route') != 'return'" in src, 'route 参数未被识别'
    # ① 航线反转
    assert "'from': r.get('to'" in src and "'to': r.get('from'" in src, '航线未反转'
    # ② 日期从任务回读（不能塞 command——A58 工程字段 APP 改不了）
    assert 'window_start' in src and 'window_end' in src, '未从任务回读自选日期'
    assert '--task-id' in src, '缺 --task-id 参数'
    # ③ state 隔离（绝不能共用去程锚点/去重指纹）
    assert "STATE_PATH = os.environ.get('FLIGHT_STATE_RETURN')" in src, 'state 未隔离'
    assert 'state_return.json' in src, '返程 state 文件名不对'
    # ④ 报告隔离
    assert "'flight_return.html' if IS_RETURN else 'flight.html'" in src, '报告文件未隔离'
    # ⑤ 通知隔离：task_id / id 都带 return
    assert "'flight_hit_return' if IS_RETURN else 'flight_hit'" in src, '通知 task_id 未隔离'
    assert "'flight-hit-%s' % ('return-' if IS_RETURN else '')" in src, \
        '通知 id 未隔离（A113 收敛写入后前缀在 append_app_notice 调用处）'
    # ⑥ 评分沿用：锚点设为回深日，不重写评分
    assert "['lunar_eve'] = cfg['window']['end']" in src, '评分锚点未改为回深日'
    assert 'scoring.eve_of' in src, '评分机制被改动（应沿用）'


def test_task_json_has_return_task_with_editable_window():
    """返程任务存在时字段完整；不存在/被停用也合法（A78 用户 APP 唯一写入方）。

    2026-12-01 A78 事故：原守卫写死"返程任务必须存在且 enabled=True"，
    用户在 APP 关启用/删除 → CI 红 → AI 补回，表现为"保存失败/删除又复活"。
    与 A75 watchdog 同一病根。硬规则：云端任务的增删启停权归用户 APP，
    守卫只校验"若存在则字段完整"，绝不强制存在或启用。
    """
    import json
    doc = json.loads(_read(TASKS))
    rt = [t for t in doc['tasks'] if t['id'] == 'flight_return']
    assert len(rt) <= 1, '返程任务重复'
    if not rt:
        return   # A78：用户有权在 APP 删除，删除是合法终态
    t = rt[0]
    assert '--route' in t['command'] and 'return' in t['command'], 'command 未指定返程'
    assert '--task-id' in t['command'], 'command 未传 task-id（日期回读需要）'
    assert t.get('window_start') and t.get('window_end'), '顶层日期字段缺失（APP 改不了日期）'
    assert t['window_start'] < t['window_end'], '默认窗口起止倒置'
    assert t['notify_title'] == '返程机票', '通知标题必须含"返程机票"供 APP 路由'


def test_app_poll_five_minutes_both_paths():
    """A76：WorkManager 与前台服务都改成 5 分钟，口径不分叉。"""
    pw = _read(ROOT / 'app/app/src/main/java/com/example/butler/notify/PollWorker.kt')
    fg = _read(ROOT / 'app/app/src/main/java/com/example/butler/notify/ForegroundPollService.kt')
    assert 'PeriodicWorkRequestBuilder<PollWorker>(5, TimeUnit.MINUTES)' in pw, 'WorkManager 周期未改 5min'
    assert 'delay(5 * 60 * 1000L)' in fg, '前台服务 delay 未改 5min'
    assert '15, TimeUnit.MINUTES' not in pw and '15 * 60 * 1000L' not in fg, '仍残留 15min 周期'


def test_watchdog_preset_removed():
    """A76：APP 新增任务弹窗不再有"任务巡检"预设，兜底也不落 watchdog。"""
    src = _read(STORE)
    assert '"watchdog" to "任务巡检"' not in src, 'watchdog 预设仍在'
    assert '"flight_return" to "返程机票"' in src, '返程预设缺失'
    assert 'task_watchdog.py' not in src, 'newFromPreset 兜底仍指向 watchdog'
    assert 'else -> CloudTask(' in src, '未知预设兜底分支缺失'


def test_app_date_editable_and_persisted():
    """APP：日期字段必须能被 UI 编辑且写回云端（A58 白名单放行）。"""
    src = _read(STORE)
    assert '@SerializedName("window_start") val windowStart' in src, 'CloudTask 缺 window_start'
    assert '@SerializedName("window_end") val windowEnd' in src, 'CloudTask 缺 window_end'
    assert 'addProperty("window_start", t.windowStart)' in src, 'save 未写回 window_start'
    assert 'addProperty("window_end", t.windowEnd)' in src, 'save 未写回 window_end'
    scr = SCREENS
    assert '比价日期范围（哈尔滨 → 深圳，可自选）' in scr, '编辑页无日期输入'
    assert 'isDateOk(winStart)' in scr and 'isDateOk(winEnd)' in scr, '日期未校验'
    assert 'windowStart = if (isReturnTask) winStart' in scr, '保存时未写入新日期'


def test_app_flight_page_dynamic_report_and_routing():
    """A79：返程取消独立 tab，机票监控页按任务启用状态动态显示去程/返程报告。

    REPORT_KEYS 仍保留 flight_return 作为数据源（WebView 池预热 + 通知重拉），
    但 Pager 只有 5 页、报告子 tab 只有 3 个，返程通知跳到机票监控页（index 2）。
    """
    scr = SCREENS
    assert 'arrayOf("weather", "etf", "flight", "flight_return")' in scr, 'REPORT_KEYS 缺返程数据源'
    assert 'pageCount = { 5 }' in scr, 'A79 后 Pager 应为 5 页'
    assert '1, 2, 3 -> ReportPage(' in scr, '报告页应为 3 个（天气/ETF/机票监控）'
    assert '4 -> CloudTaskList(' in scr, '云端任务页索引应为 4'
    assert 'coerceIn(0, 2)' in scr, '报告 tab clamp 应为 2（3 份报告）'
    cloud_scr = _read(ROOT / 'app/app/src/main/java/com/example/butler/ui/ScreensCloud.kt')
    assert 'val flightActiveKey = flightReportKeyFor(tasks)' in scr, '机票页未用统一任务标签选择报告'
    assert 'internal fun flightReportKeyFor(tasks: List<CloudTask>): String' in cloud_scr and 'it.enabled && isOutbound(it)' in cloud_scr and 'it.enabled && isFlight(it) && isReturn(it)' in cloud_scr, '返程报告必须按tags识别custom-*，同时保持去返程互斥'
    assert 'if (page == 3) flightActiveKey else REPORT_KEYS[page - 1]' in scr, \
        '机票页未用动态 key'
    notifier = _read(NOTIFIER)
    assert 'title.contains("返程机票") -> "flight_return"' in notifier, '通知标题未路由（重拉用）'
    main = _app_src_mod.activity_all()
    assert '"flight_return" -> 2' in main, '返程通知应跳到机票监控页（index 2）'
    # A79 互斥：同时启用去程/返程必须在保存前阻止
    assert '去程返程不能同时选' in scr, '缺去程/返程互斥提示'


def test_report_cache_uses_generic_key():
    """返程报告 key=flight_return，loadReportHtml 自动拼 flight_return.html，无需硬编码白名单。"""
    src = _read(ROOT / 'app/app/src/main/java/com/example/butler/data/CloudData.kt')
    assert 'listOf("backend/data/reports/$name.html")' in src, '报告加载不应写死文件名'
