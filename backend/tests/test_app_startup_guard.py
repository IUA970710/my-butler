# -*- coding: utf-8 -*-
"""APP 冷启动 P0 守卫：禁止再次出现"点开就闪退"。

2026-11-26 事故：targetSdk=35 上新增前台服务未声明 foregroundServiceType，
Android 14+ 抛 MissingForegroundServiceTypeException 直接杀进程；
云端构建 success 只证明编译通过，没证明能启动。此文件把启动期硬约束
变成自动检查，任何新增系统能力/启动期代码都必须过这几关。
"""
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
MANIFEST = os.path.join(ROOT, 'app', 'app', 'src', 'main', 'AndroidManifest.xml')
GRADLE = os.path.join(ROOT, 'app', 'app', 'build.gradle')
FOREGROUND_SVC = os.path.join(
    ROOT, 'app', 'app', 'src', 'main', 'java', 'com', 'example', 'butler',
    'notify', 'ForegroundPollService.kt')
MAIN_ACTIVITY = os.path.join(
    ROOT, 'app', 'app', 'src', 'main', 'java', 'com', 'example', 'butler',
    'MainActivity.kt')


def _read(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def test_target_sdk_35_requires_foreground_service_type():
    """声明了前台服务且 targetSdk>=34 时，必须声明类型与对应权限。"""
    m = _read(MANIFEST)
    g = _read(GRADLE) if os.path.exists(GRADLE) else ''
    gradle_kts = g or (_read(os.path.join(ROOT, 'app', 'app', 'build.gradle.kts'))
                       if os.path.exists(os.path.join(ROOT, 'app', 'app', 'build.gradle.kts')) else '')
    target = re.search(r'targetSdk\s*=\s*(\d+)', gradle_kts)
    target_n = int(target.group(1)) if target else 0
    if '.ForegroundPollService' not in m and 'ForegroundPollService' not in m:
        return  # 未启用前台服务则不适用
    if target_n < 34:
        return
    assert 'android:foregroundServiceType=' in m, (
        'P0: targetSdk>=34 声明前台服务必须有 android:foregroundServiceType，'
        '否则 Android 14+ 启动即抛 MissingForegroundServiceTypeException 闪退')
    assert 'FOREGROUND_SERVICE_DATA_SYNC' in m, (
        'P0: dataSync 类型前台服务必须声明 FOREGROUND_SERVICE_DATA_SYNC 权限')


def test_service_start_foreground_wrapped():
    """前台服务的 startForeground 必须在 try 里，失败降级而不是抛出去杀进程。"""
    s = _read(FOREGROUND_SVC)
    assert 'try {' in s and 'startForeground' in s
    assert 'catch (e: Exception)' in s, 'P0: startForeground 必须有 catch 兜底'
    assert 'ServiceCompat.startForeground' in s, (
        'Android 14+ 必须用带 type 的 ServiceCompat.startForeground')


def test_startup_coroutines_guarded():
    """冷启动期的两条协程都必须有异常兜底，任何失败只能退化不能闪退。"""
    import _app_src
    a = _app_src.activity_all()
    # 启动期排程协程
    assert 'schedule init failed' in a, 'P0: 启动排程协程缺异常兜底'
    # 云端加载协程
    assert 'load failed, keep cached UI' in a, 'P0: 云端加载协程缺异常兜底'


def test_foreground_service_start_called_in_try():
    """Activity/Receiver 启动前台服务的调用点必须包 try。"""
    for p in (MAIN_ACTIVITY, os.path.join(
            ROOT, 'app', 'app', 'src', 'main', 'java', 'com', 'example',
            'butler', 'notify', 'BootReceiver.kt')):
        s = _read(p)
        if 'ForegroundPollService.start' in s:
            assert 'try { ForegroundPollService.start' in s, (
                f'P0: {os.path.basename(p)} 中启动前台服务必须包 try')
