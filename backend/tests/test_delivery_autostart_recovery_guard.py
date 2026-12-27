"""A352：HyperOS 覆盖安装撤销 MIUI 自启动后，安装出口必须自动恢复并读回核验。"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
INSTALLER = TOOLS / "install_release.py"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# 真机 2026-12-27 09:54 摘录：升级后 MIUIOp 为 ignore，其他白名单仍然 allow。
REVOKED = """Uid mode: CAMERA: foreground
WAKE_LOCK: allow; time=+36m28s251ms ago; duration=+67ms
RUN_ANY_IN_BACKGROUND: allow; time=+1d6h33m18s431ms ago
START_FOREGROUND: allow; time=+31m44s649ms ago (running)
SCHEDULE_EXACT_ALARM: allow
POST_NOTIFICATION: allow
MIUIOP(10004): ignore
MIUIOP(10008): ignore; rejectTime=+19h15m30s831ms ago
MIUIOP(10023): allow
"""
# 真机恢复后实际读回；历史 rejectTime 不代表当前模式。
RESTORED = REVOKED.replace("MIUIOP(10008): ignore; rejectTime=+19h15m30s831ms ago",
                           "MIUIOP(10008): allow; rejectTime=+19h15m30s831ms ago")


def test_real_fixture_revoked_op_is_detected_and_restored_mode_passes():
    m = _load("ensure_delivery")
    assert m.MIUI_AUTO_START_OP == "10008"
    modes = m.parse_appops(REVOKED)
    assert modes["MIUIOP(10008)"] == "ignore"
    assert modes["RUN_ANY_IN_BACKGROUND"] == "allow"
    assert m.missing_authorizations(REVOKED, is_miui=True) == ["MIUIOP(10008)"]
    assert m.missing_authorizations(RESTORED, is_miui=True) == []
    # 非小米设备不得被私有 op 误拦；但通用后台/唤醒权限仍必须放行。
    assert m.missing_authorizations(REVOKED, is_miui=False) == []
    assert m.missing_authorizations("RUN_ANY_IN_BACKGROUND: ignore\nWAKE_LOCK: allow", False) == [
        "RUN_ANY_IN_BACKGROUND"]


def test_uid_level_ignore_overrides_package_allow_and_must_not_be_masked():
    """真机注入发现：包级 allow 时 UID 级仍 ignore，旧解析后写胜出会假绿。"""
    m = _load("ensure_delivery")
    mixed = "\n".join([
        "Uid mode: RECEIVE_SMS: ignore",
        "CAMERA: foreground",
        "MIUIOP(10008): ignore",
        "POST_NOTIFICATION: allow",
        "RECEIVE_SMS: ignore",
        "WAKE_LOCK: allow; duration=+67ms",
        "RUN_ANY_IN_BACKGROUND: allow",
        "MIUIOP(10008): allow; rejectTime=+19h32m38s152ms ago",
    ])
    modes = m.parse_appops(mixed)
    assert modes["MIUIOP(10008)"] == "ignore"
    assert modes["RUN_ANY_IN_BACKGROUND"] == "allow" and modes["POST_NOTIFICATION"] == "allow"
    assert m.missing_authorizations(mixed, is_miui=True) == ["MIUIOP(10008)"]
    # 两级都放行后，即使 UID 段和包级顺序不同也必须判通过。
    fixed = mixed.replace("MIUIOP(10008): ignore", "MIUIOP(10008): allow")
    assert m.missing_authorizations(fixed, is_miui=True) == []


def test_restore_commands_explicitly_grant_miui_autostart_and_do_not_touch_unrelated_ops():
    m = _load("ensure_delivery")
    cmds = m.restore_commands(is_miui=True)
    assert cmds[:2] == ["cmd appops set com.example.butler 10008 allow",
                         "cmd appops set --uid com.example.butler 10008 allow"]
    for op in ("RUN_ANY_IN_BACKGROUND", "WAKE_LOCK"):
        assert "cmd appops set com.example.butler %s allow" % op in cmds
        assert "cmd appops set --uid com.example.butler %s allow" % op in cmds
    assert "cmd deviceidle whitelist +com.example.butler" in cmds
    assert "cmd appops get com.example.butler" in cmds and "cmd deviceidle whitelist" in cmds
    assert not any(op in " ".join(cmds) for op in ("10020", "10021", "POST_NOTIFICATION"))
    non_miui = m.restore_commands(is_miui=False)
    assert not any("10008" in c for c in non_miui)
    assert m.idle_whitelisted("user,com.example.butler,10375") is True
    assert m.idle_whitelisted("user,com.other,10375") is False
    assert m.idle_whitelisted("com.example.butler") is False


def _fake_device(monkeypatch, m, *, miui="V816", ops="ignore", idle=False):
    state = {"ops": ops, "idle": idle, "calls": []}

    def fake_call(base, args, timeout=30):
        state["calls"].append(args)
        if args[:4] == ["shell", "getprop", "ro.miui.ui.version.name"]:
            return miui
        if args[:4] == ["shell", "cmd", "appops", "get"]:
            return state["ops"]
        if args[:3] == ["shell", "cmd", "deviceidle"] and args[3] == "whitelist":
            if len(args) > 4 and args[4].startswith("+"):
                state["idle"] = True
                return ""
            return "user,com.example.butler,10375" if state["idle"] else "user,com.other,10000"
        if args[:3] == ["shell", "cmd", "appops"] and args[3] == "set":
            rest = args[4:]
            if rest[0] == "--uid":
                rest = rest[1:]
                assert rest[0] == m.PKG and rest[2] == "allow"
                if rest[1] == m.MIUI_AUTO_START_OP:
                    state["ops"] = state["ops"].replace("MIUIOP(10008): ignore; rejectTime", "MIUIOP(10008): allow; rejectTime")
                return ""
            assert rest[0] == m.PKG and rest[2] == "allow"
            if rest[1] == m.MIUI_AUTO_START_OP:
                state["ops"] = state["ops"].replace("MIUIOP(10008): ignore; rejectTime", "MIUIOP(10008): allow; rejectTime")
            return ""
        raise AssertionError("unexpected adb call %r" % (args,))

    monkeypatch.setattr(m.ensure_a11y, "adb_call", fake_call)
    monkeypatch.setattr(m.time, "sleep", lambda _: None)
    return state


def test_restore_repairs_revoked_autostart_then_reads_back(monkeypatch):
    m = _load("ensure_delivery")
    state = _fake_device(monkeypatch, m, ops=REVOKED)
    assert m.restore("adb", serial="S") is True
    sets = [c for c in state["calls"] if c[:3] == ["shell", "cmd", "appops"] and c[3] == "set"]
    assert sets[0] == ["shell", "cmd", "appops", "set", m.PKG, "10008", "allow"]
    assert ["shell", "cmd", "deviceidle", "whitelist", "+" + m.PKG] in state["calls"]
    assert state["ops"] == RESTORED and state["idle"] is True
    # 恢复后必须真实回读（get + whitelist），不能只凭写命令返回成功。
    after_write = state["calls"][state["calls"].index(sets[-1]) + 1:]
    assert ["shell", "cmd", "appops", "get", m.PKG] in after_write
    assert ["shell", "cmd", "deviceidle", "whitelist"] in after_write


def test_check_only_detects_revocation_without_writing_and_non_miui_skips_private_op(monkeypatch):
    m = _load("ensure_delivery")
    state = _fake_device(monkeypatch, m, ops=REVOKED, idle=True)
    assert m.restore("adb", check_only=True) is False
    assert not any(c[3] == "set" for c in state["calls"] if c[:3] == ["shell", "cmd", "appops"])
    state2 = _fake_device(monkeypatch, m, miui="", ops=RESTORED.replace("MIUIOP(10008): allow", "MIUIOP(10008): ignore"), idle=True)
    assert m.restore("adb") is True
    assert not any("10008" in " ".join(c) for c in state2["calls"])


def test_install_entry_runs_delivery_restore_and_fails_closed(monkeypatch, tmp_path, capsys):
    installer = _load("install_release")
    apk = tmp_path / "app-release.apk"
    adb = tmp_path / "adb.exe"
    apk.write_bytes(b"apk")
    adb.write_bytes(b"adb")
    cmds = installer.install_and_ensure_commands(str(apk))
    assert cmds[:3] == ["install", "-r", str(apk)]
    assert "ensure_a11y.restore()" in cmds and "ensure_delivery.restore()" in cmds
    calls = []
    monkeypatch.setattr(installer.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=b"Success", stderr=b""))
    monkeypatch.setattr(installer.ensure_a11y, "restore", lambda adb, serial=None: calls.append(("a11y", serial)) or True)
    monkeypatch.setattr(installer.ensure_delivery, "restore", lambda adb, serial=None, adb_port=None: calls.append(("delivery", serial, adb_port)) or True)
    assert installer.main([str(apk), "--adb", str(adb), "--serial", "S", "--adb-port", "5044"]) == 0
    assert calls == [("a11y", "S"), ("delivery", "S", 5044)]
    calls.clear()
    monkeypatch.setattr(installer.ensure_delivery, "restore", lambda adb, serial=None, adb_port=None: calls.append(("delivery", serial, adb_port)) or False)
    assert installer.main([str(apk), "--adb", str(adb), "--serial", "S", "--adb-port", "5044"]) == 1
    assert calls == [("a11y", "S"), ("delivery", "S", 5044)]
    # 真机冒烟重装路径同样必须调用，不得只修正式安装入口。
    smoke = (TOOLS / "device_smoke" / "run_smoke.py").read_text(encoding="utf-8")
    assert "ensure_delivery" in smoke and "ensure_delivery.restore(adb, a.serial)" in smoke
