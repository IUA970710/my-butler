# -*- coding: utf-8 -*-
"""A34 守卫：资金准备通用化 + 本地提醒进执行动态（2026-11-28 用户实测）。

用户设的「医保」提醒（每月28号 + 股市资金准备 + 提前一天到账），
通知栏却显示「今天交房租 房租资金」，且执行动态页空。
根因：①资金准备文案写死房租；②本地提醒只弹通知不落执行记录。
"""
import os

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..",
                   "app", "app", "src", "main", "java", "com", "example", "butler")


def _read(rel):
    with open(os.path.join(SRC, rel), encoding="utf-8") as f:
        return f.read()


def test_local_notice_store_exists_and_is_safe():
    """本地执行记录存储必须存在，且全程 try-catch 不崩主线程（P0 铁律）。"""
    s = _read("data/LocalNoticeStore.kt")
    assert "object LocalNoticeStore" in s
    assert "NoticeRow(" in s, "必须与云端同结构，直接合并进执行动态"
    assert "fun add(" in s and "fun all(" in s and "fun remove(" in s
    assert 'Context.MODE_PRIVATE' in s, "本地持久化用 SharedPreferences"
    assert "isoNow" in s and "yyyy-MM-dd'T'HH:mm:ssXXX" in s and "Asia/Shanghai" in s, \
        "created_at 必须与云端 ISO-8601 带时区口径一致（字典序即时间序）"
    # 每个公开操作都要有异常兜底
    assert s.count("catch (_: Exception)") >= 4, "读写删清全部要 try-catch，坏数据不许崩主线程"


def test_alarm_writes_local_notice():
    s = _read("notify/LocalAlarmReceiver.kt")
    assert "LocalNoticeStore.add" in s, "本地提醒到点必须写执行记录"
    assert '"local-${task.id}-$kind-' in s, "记录 id 必须带 kind+毫秒，多段提醒不互相覆盖"
    assert "LocalNoticeStore.add" in s.split("Notifier.show")[1], \
        "写记录必须在弹通知之后，通知失败也要尽力记录"


def test_visible_notices_merges_local():
    import _app_src
    s = _app_src.activity_all()
    assert "LocalNoticeStore.all" in s, "执行动态必须合并本地执行记录"
    assert "sortedByDescending { it.created_at }" in s, "云端+本地合并后按时间倒序"
    assert "cloudVisible + local" in s, "本地记录与云端可见通知合并"
    # 本地记录仍要遵守 hidden id（左滑删除生效；A316 同时过滤云端已消费镜像的本地残留）
    block = s[s.index("val local ="):s.index("return (cloudVisible + local)")]
    assert "filterNot { it.id in hidden || it.id in consumedIds }" in block, +        "本地记录必须遵守 hidden id（并剔除已消费镜像），否则删不掉"
    # 前台实时刷新（用户 20:00 收通知、20:09 看执行动态的割裂场景）
    assert "resumeSignal.value +=" in s, "onResume 必须发信号刷新执行动态"
    assert 'filterNot { it.id.startsWith("local-") }' in s, "刷新时须剔除旧本地记录再并回，防重复"
    # 删除真正落本地，防 hidden 集合淘汰后复活
    assert "LocalNoticeStore.remove" in s and "LocalNoticeStore.clear" in s, \
        "左滑删除/清空必须同步清本地记录，防 hidden 淘汰后复活"


def test_no_hardcoded_rent_in_fund_flow():
    """资金准备是通用设置，通知与编辑页禁止写死房租。"""
    alarm = _read("notify/LocalAlarmReceiver.kt")
    screen = _read("ui/Screens.kt")
    assert "今天交房租" not in alarm and "房租资金" not in alarm
    assert "房租金额" not in screen and "房租取钱" not in screen and "缴租" not in screen
    assert 'task.name.ifBlank { "该事项" }' in alarm, "通知用途必须取任务名"
    assert "val purpose = name.ifBlank" in screen, "预览用途必须取任务名"
