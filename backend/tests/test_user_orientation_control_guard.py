# -*- coding: utf-8 -*-
"""SC-20261228-ORIENTATION-USER-CONTROLLED：手机方向锁定/自动旋转归用户，自动化不得改。

用户2026-12-28晚附控制中心截图（红圈蓝色方向锁定）明确不满：“你操作控制我手机这个
方向锁定可以不动吗？每次我锁定了你就给打开”。这是设备设置自主权红线，不是衡序APP
内部报告页的手势方向锁定。允许只读settings get/wm user-rotation查询；禁止任何持久化
自动化脚本写入/重置系统rotation设置或通过ADB wm/cmd window切换方向。如测试必须改
系统方向，只能先停并取得用户明确同意，不能擅自改回。
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RULE_ID = "SC-20261228-ORIENTATION-USER-CONTROLLED"
QUOTE = "你操作控制我手机这个方向锁定可以不动吗？每次我锁定了你就给打开"

PATTERNS = [
    ("settings/content写旋转键", re.compile(
        r"(?is)\b(?:settings\s+(?:put|delete)|content\s+(?:insert|update|delete))\b.{0,200}?\b(?:accelerometer_rotation|user_rotation|auto_rotate)\b")),
    ("旋转键反向写", re.compile(
        r"(?is)\b(?:accelerometer_rotation|user_rotation|auto_rotate)\b.{0,160}?(?:settings\s+(?:put|delete)|\bputInt\b|\bputString\b|--bind\s+value)")),
    ("wm/cmd window方向切换", re.compile(
        r"(?i)\b(?:wm\s+(?:user-rotation\s+(?:lock|free|reset|[0-3])\b|set-rotation\b|rotation\s+(?:lock|free|reset|[0-3])\b)|cmd\s+window\s+user-rotation\s+(?:lock|free|reset|[0-3])\b)")),
    ("Android框架写全局旋转键", re.compile(
        r"(?is)Settings\.System\.put(?:Int|String)\s*\([^)]{0,260}(?:ACCELEROMETER_ROTATION|USER_ROTATION)")),
]
CODE_SUFFIXES = {".py", ".ps1", ".psm1", ".sh", ".bash", ".bat", ".cmd", ".kt", ".java",
                 ".js", ".cjs", ".mjs", ".ts", ".json", ".yml", ".yaml"}
SKIP_DIRS = {"__pycache__", "build", ".gradle", "node_modules", ".git"}


def scan_files(files):
    """返回命中 (相对路径, 规则, 脱敏片段)；命中即说明持久化代码可能改写用户方向状态。"""
    hits = []
    for p in files:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for label, rx in PATTERNS:
            m = rx.search(text)
            if m:
                line = text.count("\n", 0, m.start()) + 1
                frag = " ".join(m.group(0).split())[:160]
                hits.append((str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p), label, line, frag))
    return hits


def automation_files():
    roots = [ROOT / "tools", ROOT / "backend/scripts", ROOT / "app/app/src/main", ROOT / ".github/workflows"]
    out = []
    for base in roots:
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if p.is_file() and p.suffix.lower() in CODE_SUFFIXES and not any(part in SKIP_DIRS for part in p.parts):
                out.append(p)
    out += [p for p in ROOT.iterdir() if p.is_file() and p.suffix.lower() in {".py", ".ps1", ".sh", ".bat", ".cmd"}]
    return out


def test_no_persistent_automation_writes_device_rotation():
    files = automation_files()
    assert len(files) > 100, "扫描范围异常，不能假绿"
    hits = scan_files(files)
    assert not hits, (
        "自动化不得改写用户手机方向锁定/自动旋转/user_rotation/wm方向；只允许只读查询。命中：\n" + "\n".join(map(str, hits)) +
        "\n如测试必须改变设备方向，先停止并取得用户明确同意，不能擅自切换或改回。"
    )


@pytest.mark.parametrize("payload", [
    "adb shell settings put system accelerometer_rotation 1",
    "adb -s PHONE shell settings put system user_rotation 1",
    "shell settings delete system accelerometer_rotation",
    "content insert --uri content://settings/system --bind name:s:accelerometer_rotation --bind value:i:1",
    "wm user-rotation lock 0",
    "adb shell cmd window user-rotation free",
    "Settings.System.putInt(resolver, Settings.System.ACCELEROMETER_ROTATION, 1)",
])
def test_fault_injection_detects_rotation_mutations(tmp_path, payload):
    (tmp_path / "bad_driver.py").write_text("subprocess.run([" + repr(payload) + "])\n", encoding="utf-8")
    hits = scan_files([tmp_path / "bad_driver.py"])
    assert hits, "故障注入未被识别：" + payload


@pytest.mark.parametrize("payload", [
    "adb shell settings get system accelerometer_rotation",
    "adb shell settings get system user_rotation",
    "adb shell wm user-rotation",
    "Settings.System.getInt(resolver, Settings.System.ACCELEROMETER_ROTATION, 0)",
    "// 报告页手势方向锁定与手机系统方向锁定无关",
])
def test_readonly_and_app_gesture_code_not_flagged(tmp_path, payload):
    (tmp_path / "ok_driver.py").write_text("# " + payload + "\nvalue = '" + payload + "'\n", encoding="utf-8")
    assert scan_files([tmp_path / "ok_driver.py"]) == []


def test_rule_and_user_original_quote_recorded_in_public_constraints():
    doc = (ROOT / "docs/需求硬约束清单.md").read_text(encoding="utf-8")
    assert RULE_ID in doc and QUOTE in doc
    assert "方向锁定" in doc and "只读" in doc and "不得" in doc
