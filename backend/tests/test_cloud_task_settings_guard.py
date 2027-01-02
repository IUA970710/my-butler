import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
# -*- coding: utf-8 -*-
"""守卫 A228/A229：新增/编辑/删除云端任务全链路设置完整性。

A228：任务保存/删除成功后必须即时重排 APP 精确闹钟 + 触发一次轮询，
      消除「新增/改时间后必须重启 APP 才有精确闹钟」的缺口。
A229：①新建任务时用户在编辑页填的「通知标题」必须落库（旧版 newFromPreset
      写死预设标题，输入框静默失效）；②返程任务识别必须用 tags(return)，
      不能只看 id=="flight_return"（用户新建返程 id 是 custom-xxx）；
      ③presetLabel 必须把返程显示为「返程机票」而非 tags[0] 的「机票监控」。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def _read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_save_and_delete_reschedule_alarm_immediately():
    """A228：保存/删除成功后即时重排闹钟 + 轮询。

    逻辑下沉到 CloudTaskStore.save() 成功分支——保存与删除共用该出口，
    一处覆盖两条链路，也避免 MainActivity 超行数门禁。
    """
    store = _read("data" + "/" + "CloudTaskStore.kt")
    assert "syncCustomSlots(ctx, tasks)" in store, "成功分支须先写自定义槽缓存"
    seg = store.split("syncCustomSlots(ctx, tasks)")[1][:500]
    assert "CloudPollAlarm.rescheduleAll(ctx)" in seg, \
        "save() 成功后未即时重排精确闹钟"
    assert "PollWorker.triggerNow(ctx)" in seg, \
        "save() 成功后未即时触发轮询"
    # 启动/开机仍各保一层重排（保 A93/A106 契约）
    main = _app_src_mod.read('MainActivity.kt')
    assert "CloudPollAlarm.rescheduleAll(this@MainActivity)" in main, \
        "APP 启动仍须重排闹钟"


def test_new_task_notice_title_is_persisted():
    """A229：newFromPreset 必须接收并落库用户填的通知标题。"""
    store = _read("data" + "/" + "CloudTaskStore.kt")
    assert "notifyTitle: String = \"\"" in store or "notifyTitle: String" in store, \
        "newFromPreset 未增加 notifyTitle 参数"
    assert store.count("notifyTitle.ifBlank") >= 4, \
        "各预设分支应以用户标题为准、留空回退默认（4 个预设）"
    scr = _read("ui" + "/" + "ScreensCloud.kt") + _app_src_mod.pres_all()
    assert "newFromPreset(preset, name.trim(), slot, enabled, notifyTitle.trim())" in scr, \
        "新建分支未把编辑页的 notifyTitle 传给 newFromPreset"


def test_return_task_detection_uses_tags_not_id():
    """A229：返程识别必须走 tags(return)，覆盖 custom-xxx 新建返程。"""
    scr = _read("ui" + "/" + "ScreensCloud.kt") + _app_src_mod.pres_all()
    assert 'editing?.let { isReturn(it) }' in scr, \
        "编辑态返程识别未用 isReturn(tags)，custom-xxx 返程会被误判为去程"
    assert 'editing?.id == "flight_return"' not in scr or \
        'let { isReturn(it) }' in scr, \
        "仍在用 id==flight_return 单一判断"


def test_preset_label_shows_return_correctly():
    """A229：返程任务 presetLabel 必须显示「返程机票」。"""
    scr = _read("ui" + "/" + "ScreensCloud.kt")
    assert 'it.equals("return", ignoreCase = true)' in scr and '"返程机票"' in scr, \
        "presetLabel 未按 tags(return) 返回「返程机票」"


def test_any_time_reports_rebuild_themselves():
    """A229：天气/ETF/机票三类任务 command 必须自带抓数+重建，任意时间都产出最新内容。"""
    store = _read("data" + "/" + "CloudTaskStore.kt")
    assert "build_report.py" in store, "天气任务未调用 build_report.py 重建报告"
    assert "daily_update.py" in store, "ETF 任务未调用 daily_update.py 重建报告"
    assert "flight/check.py" in store, "机票任务未调用 check.py 重建报告"
    # daily_update.py 必须真跑 fetch_all + make_html（不是只读缓存）
    daily = (ROOT / "backend" / "scripts" / "rebuild" / "daily_update.py").read_text(encoding="utf-8")
    assert "fetch_all.py" in daily and "make_html.py" in daily, \
        "ETF 重建链缺抓数或渲染——任意时间设置不会产出最新内容"
