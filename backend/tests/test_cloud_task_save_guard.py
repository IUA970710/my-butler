# -*- coding: utf-8 -*-
"""守卫：云端任务删除失败必须可见真实原因（2026-11-27 事故）。

事故：用户网络正常，删除云端任务却报"删除失败，请检查网络后重试"。
根因：CloudTaskStore.save() 把 401/409/超时一律吞成 false，UI 只显示误导文案。
修复：3 次重试+最新 sha+真实错误写入 Preferences，UI 显示具体原因。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def test_save_has_retry_and_diagnostics():
    src = (SRC / "data" / "CloudTaskStore.kt").read_text(encoding="utf-8")
    assert "for (attempt in 0 until 3)" in src, "必须有 3 次重试"
    assert "setLastCloudSaveError" in src, "必须记录真实错误原因"
    assert "code != 409 && code != 429" in src, "只对可重试错误重试，其他立即返回"
    assert "resp.errorBody()?.string()" in src, "必须记录服务端错误体"
    # 每次重试都重新 getContent 拿最新 sha（代码结构保证）
    assert src.index("getContent(") < src.index("putContent("), "必须先 GET 拿 sha 再 PUT"


def test_prefs_error_accessor():
    src = (SRC / "data" / "Preferences.kt").read_text(encoding="utf-8")
    assert "KEY_LAST_CLOUD_SAVE_ERROR" in src
    assert "fun getLastCloudSaveError" in src and "fun setLastCloudSaveError" in src


def test_ui_shows_real_reason():
    src = (SRC / "MainActivity.kt").read_text(encoding="utf-8")
    assert "请检查网络后重试" not in src, "禁止误导性网络文案"
    assert 'if (ok) "云端任务已删除" else "删除失败：$reason"' in src, "删除失败必须显示真实原因"
