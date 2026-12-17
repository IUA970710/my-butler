"""单一发信链路守卫（2026-11-27 双轨事故）。

事故：本地旧工作区计划任务用旧版代码发信，导致同日 3 封邮件（含独立异动、
旧版样式），而云端合封版从未在本地执行。守卫锁住三条：
  1. 旧主题字面量不得在任何活跃脚本复活（发件指纹）
  2. 计划任务 wrapper 必须指向当前工作区，不得指向旧工作区
  3. 云端 CI 必须关闭发信（ETF_NO_MAIL / weather 无 --send）
"""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "backend" / "scripts"
WRAPPER = ROOT / "tools" / "local_morning" / "run_local.py"
TASKS = ROOT / "backend" / "config" / "tasks.json"
WORKFLOW = ROOT / ".github" / "workflows" / "scheduled.yml"
OLD_WORKSPACE = "2026-11-24-17-42-03"

# 旧版独立异动邮件的主题/日志字面量——一旦在任何脚本里出现即判失败
OLD_FINGERPRINTS = (
    "异动提醒已发送",
    "个标的 >",
    "⚠ 异动提醒 ·",
)


def test_no_old_alert_fingerprint_in_active_scripts():
    """活跃 Python 脚本里不得复活旧版独立异动邮件的主题/日志字面量。"""
    hits = []
    for path in SCRIPTS.rglob("*.py"):
        text = path.read_text(encoding="utf-8", errors="replace")
        for fp in OLD_FINGERPRINTS:
            if fp in text:
                hits.append((str(path.relative_to(ROOT)), fp))
    assert not hits, "旧版独立异动邮件字面量复活：%s" % hits


def test_local_wrapper_points_to_current_workspace():
    """本地点火器必须指向当前工作区，禁止硬编码旧工作区路径。"""
    src = WRAPPER.read_text(encoding="utf-8")
    assert OLD_WORKSPACE not in src, "wrapper 仍指向旧工作区"
    assert "GUARD = os.path.join(REBUILD, 'guard')" in src, "未调用新版 guard"
    assert "WB_SHARED" in src and "WB_GUARD_DIR" in src, "未注入新工作区环境变量"


def test_cloud_ci_mail_disabled():
    """云端 CI 只做数据/报告，不发邮件——避免与本地 08:25 重复。"""
    wf = WORKFLOW.read_text(encoding="utf-8")
    assert "ETF_NO_MAIL: '1'" in wf, "云端 ETF 发信未关闭"

    tasks = json.loads(TASKS.read_text(encoding="utf-8"))
    weather = next(t for t in tasks["tasks"] if t["id"] == "weather_daily")
    assert "--send" not in weather["command"], "云端天气任务仍在发信"
    assert "SENT" not in weather["expect"], "云端天气成功标记仍是发信"
