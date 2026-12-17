"""L1 真机冒烟脚本守卫（无设备也可跑）。

验证：①脚本存在且仅依赖 adb；②零期望解析正确（危险入口被过滤）；
③logcat 只认崩溃签名；④报告诚实标注 not_run；⑤自检命令可执行。
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "device_smoke" / "run_smoke.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("run_smoke", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_script_exists_and_has_no_third_party_device_deps():
    assert SCRIPT.exists(), "L1 冒烟脚本缺失"
    src = SCRIPT.read_text(encoding="utf-8")
    # 只用标准库 + adb，不引入 uiautomator2 / appium / maestro（用户本机无 Java/SDK）
    for banned in ("import uiautomator2", "import appium", "from appium", "import maestro"):
        assert banned not in src, f"脚本引入了额外依赖：{banned}"
    for needed in ("adb devices", "install", "monkey", "pidof", "screencap", "uiautomator", "logcat", "input", "keyevent"):
        assert needed in src, f"脚本缺少关键 adb 动作：{needed}"


def test_zero_expectation_parse_filters_dangerous_entries():
    mod = _load_module()
    xml = "\n".join([
        '<node text="执行动态" class="android.widget.TextView" clickable="true" bounds="[10,20][200,80]" />',
        '<node text="删除" class="android.widget.Button" clickable="true" bounds="[10,90][200,150]" />',
        '<node text="发送邮件" class="android.widget.Button" clickable="true" bounds="[10,160][200,220]" />',
        '<node text="天气日报" class="android.widget.TextView" clickable="true" bounds="[10,230][200,290]" />',
        '<node text="不可点" class="android.widget.TextView" clickable="false" bounds="[10,300][200,360]" />',
    ])
    entries = mod.parse_ui_dump(xml)
    texts = {e["text"] for e in entries}
    assert "执行动态" in texts and "天气日报" in texts
    assert "删除" not in texts and "发送邮件" not in texts
    assert "不可点" not in texts


def test_logcat_classifier_only_flags_crash_signatures():
    mod = _load_module()
    assert mod.classify_logcat("I Tag: normal operation\nI Tag: another line") == []
    hits = mod.classify_logcat("E AndroidRuntime: FATAL EXCEPTION: main\nE ActivityManager: ANR in com.example.butler")
    assert len(hits) == 2 and any("FATAL" in h for h in hits) and any("ANR" in h for h in hits)


def test_report_honestly_marks_not_run(tmp_path):
    mod = _load_module()
    results = [
        {"name": "设备连接", "status": mod.STATUS_PASS, "detail": "在线", "shot": ""},
        {"name": "首帧截图", "status": mod.STATUS_SKIP, "detail": "无设备未跑", "shot": ""},
    ]
    path = mod.build_report(results, tmp_path, {"模式": "unit test"})
    text = path.read_text(encoding="utf-8")
    assert "not_run" in text and "passed" in text
    assert "不等于通过" in text, "必须声明 not_run 含义，避免误读为通过"


def test_selftest_cli_passes(tmp_path):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--self-test", "--out", str(tmp_path)],
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "[self-test] OK" in proc.stdout
