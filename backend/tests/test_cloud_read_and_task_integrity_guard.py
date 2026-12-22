# -*- coding: utf-8 -*-
"""A68 守卫：云端读取封装 + 任务配置完整性巡检 + 脆弱断言根治。

2026-11-30 事故复盘：
  - 排查双弹/旧戳/一次性 cron 时反复手写云端读取脚本 → 封装 cloud_read.py
  - APP 把云端 tasks.json 写坏致 CI 红灯 → 加语义级完整性巡检并接入发布门禁
  - test_weather_chart_guard 用文本断言被紧凑格式误报 → 改 JSON 语义断言
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_cloud_read_tool_encapsulates_all_read_paths():
    src = (ROOT / "tools" / "cloud_read.py").read_text(encoding="utf-8")
    for func in ("def token", "def read_file", "def read_json",
                 "def notices", "def runs"):
        assert func in src, "云端只读工具缺少 %s" % func
    # 读取失败必须抛异常，不许吞成空内容/假一致
    assert "ProxyHandler({})" in src, "显式空代理，避免系统代理误判云端不可达"
    assert "绝不修改任何云端文件" in src or "只读" in src


def test_integrity_checker_catches_real_a58_damage():
    """自检必须能抓到：改 command / 关 notify / 改 defaults（A315：丢任务仅警告，不 BLOCK）。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "check_cloud_tasks", ROOT / "tools" / "check_cloud_tasks.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    local = json.loads((ROOT / "backend" / "config" / "tasks.json").read_text(encoding="utf-8"))
    bad = mod._bad_sample(local)
    found = "\n".join(mod.check(local, bad))
    import json as _json
    local_cfg = _json.loads((ROOT / "backend" / "config" / "tasks.json").read_text(encoding="utf-8"))
    victim = next(t["id"] for t in local_cfg["tasks"]
                  if t["id"] not in ("weather_daily", "etf_daily"))
    for frag in ("etf_daily.command", "notify=false",
                 "defaults.notify", "defaults.grace_min"):
        assert frag in found, "完整性检查器漏检 %s" % frag
    # A315：用户 APP 有权删任务（A75/A78）——丢失只 WARN，不 BLOCK，不补回
    assert "WARN 云端已无任务" in found, \
        "丢任务应仅警告，不得以 BLOCK 逼 AI 补回用户已删任务"
    # 一致时不许误报
    assert mod.check(local, json.loads(json.dumps(local))) == []


def test_integrity_check_ignores_json_formatting():
    """APP 写成紧凑格式（无空格/inline）不应被判为差异——只看语义。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "check_cloud_tasks", ROOT / "tools" / "check_cloud_tasks.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    local = json.loads((ROOT / "backend" / "config" / "tasks.json").read_text(encoding="utf-8"))
    compact = json.loads(json.dumps(local, separators=(",", ":")))
    assert mod.check(local, compact) == [], "紧凑格式不应触发完整性红灯"


def test_release_gate_includes_integrity_check():
    src = (ROOT / "tools" / "release_gate.py").read_text(encoding="utf-8")
    assert "check_cloud_tasks.py" in src, "发布门禁必须包含云端任务配置完整性检查"
    assert "4/4" in src and "四道门禁" in src


def test_weather_guard_uses_json_semantics_not_text():
    """脆弱文本断言回归守卫：不许再用 '"cron": "35 8 * * *"' 这种格式敏感匹配。"""
    src = (ROOT / "backend" / "tests" / "test_weather_chart_guard.py").read_text(encoding="utf-8")
    assert "json.loads(TASKS)" in src, "天气任务断言必须按 JSON 语义"
    assert '\'"cron": "35 8 * * *"\' in TASKS' not in src, "脆弱文本断言已回归"
