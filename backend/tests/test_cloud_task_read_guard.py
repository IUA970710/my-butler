# -*- coding: utf-8 -*-
"""守卫：A90（2026-12-01 P0）——云端任务「读取失败」真根因根治与错误可见。

事故：用户 v41 实测「云端任务还是读取失败啊」（网络正常、云端 6 个任务 JSON 完好）。
真根因：A85 为补 window_* 的 null，用 `gson.fromJson(...).map { it.copy(...) }` 归一化。
Gson 反序列化 Kotlin data class 走 Unsafe、绕过构造函数——JSON 里缺的字段填 null 而非
Kotlin 默认值。云端 6 个任务里 flight_* 4 个没有 kind、weather/etf 2 个没有 notify_level，
两者都是非空 String；copy() 重新调用构造函数做 null 检查 → NPE → 被 catch 吞成 emptyList
→ UI 永远「读取失败」。A88 的「空结果保留缓存」只治缓存被覆盖，缓存本就为空时无效。

修法（A90）：
1. load() 不再用 Gson 反射构造 data class，改成逐字段 JsonObject 读取 + 默认值；
2. 读取失败的真实原因写 Preferences.lastCloudReadError，UI 显示具体原因而非一概「请检查网络」。
本守卫锁住这两条，防止回退回「吞异常 + 空列表 + 误导文案」。
"""
from _screens_src import screens_src
from pathlib import Path
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
CTS = (JAVA / "data" / "CloudTaskStore.kt").read_text(encoding="utf-8")
PREF = (JAVA / "data" / "Preferences.kt").read_text(encoding="utf-8")
MAIN = _app_src_mod.read("MainActivity.kt")
SCR = screens_src()


def test_a90_no_gson_reflection_construction():
    """load() 禁止 Gson 反射构造 CloudTask / 禁止 copy()，避免缺字段 null 触发 NPE。"""
    assert "gson.fromJson(it, CloudTask::class.java)" not in CTS, \
        "A90：Gson 反射构造会把云端缺失的 kind/notify_level 填 null"
    assert ".copy(" not in CTS.split("fun load(")[1].split("fun save(")[0], \
        "A90：load() 内禁止 copy()（会重新触发非空参数 null 检查）"


def test_a90_every_field_has_safe_default():
    """load() 逐字段读取必须给云端可能缺失的字段提供非 null 默认值。"""
    for frag in (
        'fun s(key: String, def: String = ""): String',
        'kind = s("kind", "script")',
        'notifyLevel = s("notify_level", "all")',
        'enabled = b("enabled", true)',
        'timeoutSec = i("timeout_sec", 600)',
        'command = ls("command")',
        'windowStart = s("window_start")',
    ):
        assert frag in CTS, "A90：load() 缺少安全默认字段读取 %r" % frag


def test_a90_read_error_recorded_and_surfaced():
    """真实读取错误必须写 Preferences 并传到 UI，空列表时不再误导为检查网络。"""
    assert "KEY_LAST_CLOUD_READ_ERROR" in PREF, "Preferences 缺少读取错误键"
    assert "fun getLastCloudReadError" in PREF and "fun setLastCloudReadError" in PREF, \
        "Preferences 缺少读取错误访问器"
    assert "setLastCloudReadError" in CTS, "load() 必须记录真实读取错误"
    assert "getLastCloudReadError" in MAIN, "MainActivity 必须读取真实错误到 compose state"
    assert "cloudReadError" in MAIN and "cloudReadError" in SCR, \
        "真实错误必须从 MainActivity 传到 ResultsScreen/CloudTaskList"
    # A232：空态文案拆到 AppStateView（title + reason=readError），真实错误仍逐字 surfaced。
    assert "云端任务读取失败" in SCR and "reason = if (readError.isBlank())" in SCR and "else readError" in SCR, \
        "空列表必须显示具体错误，而非一律「请检查网络后刷新」"
    assert "请检查网络后刷新" not in SCR, "A90：禁止误导性通用文案"
