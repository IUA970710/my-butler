"""窗口复核取消守卫（2026-11-28 用户明确指令）。

用户指令：取消骑行/通风/开窗三大建议的「提前一小时复核」，停止相关邮件推送、
电脑唤醒等。08:25 早报（ETF+天气）属 B13 冻结链路，绝不可动。

锁死三件事：
  1) window_recheck.py 非 --dry 调用直接退出，不发邮件、不写 APP 通知；
  2) build_report.py 的 register_wake 已停用，不再注册复核唤醒；
  3) 两者都保留 --dry/函数壳供内部排查，但无外部副作用。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECHECK = ROOT / 'backend' / 'scripts' / 'weather' / 'window_recheck.py'
BUILD = ROOT / 'backend' / 'scripts' / 'weather' / 'build_report.py'


def test_recheck_refuses_to_send_without_dry():
    src = RECHECK.read_text(encoding='utf-8')
    # 非 dry 必须在参数解析前拦截退出。
    guard = 'if "--dry" not in sys.argv:'
    assert guard in src, '复核脚本缺少非 dry 拦截，误恢复任务会再发邮件'
    i_guard = src.index(guard)
    i_parse = src.index('args = ap.parse_args()')
    assert i_guard < i_parse, '拦截必须在参数解析/发信之前'
    # 拦截分支里必须直接 return（而不是继续往下走发信）。
    block = src[i_guard:i_parse]
    assert 'return 0' in block, '拦截分支未退出，仍会继续发信'
    assert '不再发送邮件/APP通知' in block, '拦截提示缺失'


def test_register_wake_is_disabled():
    src = BUILD.read_text(encoding='utf-8')
    fn = src[src.index('def register_wake'):]
    fn = fn[:fn.index('def main')]
    # 函数体第一条可执行语句就是 return（docstring 之后）。
    body = fn[fn.index('"""', fn.index('"""') + 3) + 3:]
    assert body.strip().startswith('return'), 'register_wake 未停用，仍可能注册复核唤醒'
    assert 'powershell' not in body, '残留 powershell 唤醒注册调用'


def test_app_recheck_alarm_and_receiver_disabled():
    """A21 漏网（2026-11-30 08:00 用户截图「窗口核准已触发」）：
    上一轮只停了 Python 复核脚本，APP 端 Kotlin 闹钟/接收器仍在，
    云端 recheck.yml 仍可被 dispatch → 用户继续收到已取消的复核弹窗。"""
    app = ROOT / 'app' / 'app' / 'src' / 'main' / 'java' / 'com' / 'example' / 'butler' / 'notify'
    sched = (app / 'WeatherRecheckScheduler.kt').read_text(encoding='utf-8')
    recv = (app / 'WeatherRecheckReceiver.kt').read_text(encoding='utf-8')
    assert 'fun schedule' not in sched, 'APP 端不得保留任何复核闹钟排程入口'
    assert 'fun cancelAll' in sched, '升级后必须取消历史版本已排的复核闹钟'
    assert 'am(ctx).setExact' not in sched and 'setExactAndAllowWhileIdle(' not in sched, \
        'APP 端不得再排任何窗口核准闹钟'
    assert 'private fun dispatch' not in recv and 'Notifier.show(' not in recv, \
        '接收器不得再 dispatch 云端复核或弹「窗口核准」通知'
    assert 'WorkManager.getInstance(' not in recv, '接收器不得再排延迟拉取复核结论的任务'
    main = (ROOT / 'app' / 'app' / 'src' / 'main' / 'java' / 'com' / 'example' /
            'butler' / 'MainActivity.kt').read_text(encoding='utf-8')
    assert 'loadWeatherPlan' not in main, '彻底停用后不再为复核闹钟读天气窗口计划（省启动带宽）'
    assert 'WeatherRecheckScheduler.cancelAll' in main, '启动时必须清掉历史版本遗留闹钟'


def test_cloud_recheck_workflow_has_no_trigger():
    wf = (ROOT / '.github' / 'workflows' / 'recheck.yml').read_text(encoding='utf-8')
    assert 'on: {}' in wf, '复核 workflow 必须无任何触发器（含 workflow_dispatch）'
    assert 'workflow_dispatch' not in wf and 'schedule:' not in wf, \
        '复核 workflow 不得保留可被 APP/定时触发的入口'
    assert 'no-op' in wf or 'DISABLED' in wf, '须明确标注 A21 停用'


def test_morning_mail_chain_untouched():
    """B13 冻结：早报发信脚本不能被本次取消动作误删/误改。"""
    send = ROOT / 'backend' / 'scripts' / 'weather' / 'send_mail.py'
    assert send.exists(), '早报发信模块被误删（破坏 B13 冻结链路）'
    local = ROOT / 'tools' / 'local_morning' / 'run_local.py'
    assert local.exists(), '本地早报入口被误删（破坏 B13 冻结链路）'
