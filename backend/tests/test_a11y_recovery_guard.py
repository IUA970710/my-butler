"""无障碍服务覆盖安装后自动恢复与 App 自检的守卫（A195）。

根因：HyperOS/AOSP 在覆盖安装后冷启或 force-stop 时会从
Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES 移除组件，且全局开关归零。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
ENSURE = TOOLS / "ensure_a11y.py"
SMOKE = TOOLS / "device_smoke" / "run_smoke.py"
SVC = ROOT / "app/app/src/main/java/com/example/butler/autobook/AutoBookService.kt"
SCREEN = ROOT / "app/app/src/main/java/com/example/butler/ui/AutoBookSettingsScreen.kt"


def _load_ensure():
    assert ENSURE.exists(), "缺少 tools/ensure_a11y.py"
    spec = importlib.util.spec_from_file_location("ensure_a11y", ENSURE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ensure_a11y_restores_and_verifies_bound_service():
    """恢复脚本必须写回组件+全局开关，并以 dumpsys Bound services 作为唯一验收。"""
    m = _load_ensure()
    assert m.COMPONENT == "com.example.butler/.autobook.AutoBookService"
    cmds = m.restore_commands()
    joined = " ".join(cmds)
    assert "settings put secure enabled_accessibility_services" in joined
    assert "settings put secure accessibility_enabled 1" in joined
    assert "dumpsys accessibility" in joined
    # 真实绑定：组件出现在 Bound services 中
    bound = "Bound services:{Service[label=衡序, feedbackType[FEEDBACK_SPOKEN]]}"
    assert m.bound_contains_service(bound) is True
    assert m.bound_contains_service("Bound services:{}") is False
    # 仅 Enabled services 有组件不算绑定（本次事故里两者都空）
    enabled_only = "Bound services:{}\nEnabled services:{{com.example.butler/com.example.butler.autobook.AutoBookService}}"
    assert m.bound_contains_service(enabled_only) is False
    # 判定是否需要恢复
    assert m.needs_restore("", "0", False) is True
    assert m.needs_restore(m.COMPONENT, "1", True) is False
    assert m.needs_restore(m.COMPONENT, "0", True) is True


def test_smoke_runs_a11y_restore_after_verification():
    """真机冒烟脚本末尾必须自动恢复无障碍，防止 uiautomator/冷启把服务留在关闭态。"""
    src = SMOKE.read_text(encoding="utf-8")
    assert "ensure_a11y" in src
    assert "restore" in src or "--restore" in src


def test_app_self_check_reads_global_switch_and_component_list():
    """App 自检必须同时校验全局无障碍开关与真实激活列表，不能只信设置页 UI。"""
    src = SVC.read_text(encoding="utf-8")
    assert "ACCESSIBILITY_ENABLED" in src
    assert "ENABLED_ACCESSIBILITY_SERVICES" in src
    assert "fun isEnabled(" in src
    screen = SCREEN.read_text(encoding="utf-8")
    assert "AutoBookService.isEnabled(ctx)" in screen
