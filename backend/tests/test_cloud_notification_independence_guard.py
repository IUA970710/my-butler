"""A58 守卫：APP 通知必须脱离本机电脑，且 APP 同步不得破坏云端调度配置。

根因（2026-11-30 11:39 用户拍板）：
  云端 tasks.json 被 APP 的 `feat: update cloud tasks from haodong app` 覆盖成
  notify=false / grace_min=0 / retry=0，云端定时任务跑完不再写通知；每天能弹的
  两条其实是本机 automation 推的，电脑一关就全断。
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASKS_CFG = ROOT / "backend" / "config" / "tasks.json"
CLOUD_TASK_KT = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" /
                 "example" / "butler" / "data" / "CloudTaskStore.kt")
SCHEDULED_YML = ROOT / ".github" / "workflows" / "scheduled.yml"


def test_cloud_tasks_notify_must_be_enabled():
    """所有云端任务的 notify 不得显式 false（本地权威配置）。"""
    cfg = json.loads(TASKS_CFG.read_text(encoding="utf-8"))
    assert cfg.get("defaults", {}).get("notify") is True, "defaults.notify 必须为 true"
    for task in cfg.get("tasks", []):
        assert task.get("notify") is not False, (
            f"任务 {task.get('id')} 显式 notify=false：云端跑完不写通知，关机后无弹窗"
        )


def test_app_sync_preserves_cloud_engineering_fields():
    """APP 保存任务时只允许覆盖 UI 可编辑字段，工程字段必须保留云端原值。"""
    kt = CLOUD_TASK_KT.read_text(encoding="utf-8")
    assert "engineeringBy" in kt, "APP 同步必须按 id 保留云端原任务对象"
    assert 'orig.entrySet()' in kt, "必须把云端原字段逐项复制回写"
    assert 'root.add("tasks", gson.toJsonTree(tasks))' not in kt, (
        "旧写法会用 APP 内存对象整体覆盖云端工程字段"
    )
    # UI 可编辑字段白名单必须全部出现，防止改成只写部分字段
    for editable in ("name", "enabled", "cron", "notify_title"):
        assert f'addProperty("{editable}"' in kt, f"必须允许 UI 编辑 {editable}"
    # 工程字段不得出现在覆盖列表里（注释说明除外）
    body = kt[kt.find("val merged = tasks.map"):kt.find('root.add("tasks"')]
    for field in ("notify", "grace_min", "retry", "timeout_sec", "command", "cwd", "expect"):
        assert f'addProperty("{field}"' not in body, f"禁止 APP 覆盖工程字段 {field}"


def test_scheduled_workflow_commits_notice_changes():
    """云端任务写入的通知必须被 workflow 提交到仓库，不能只写本地。"""
    yml = SCHEDULED_YML.read_text(encoding="utf-8")
    assert "Merge remote notices" in yml
    assert "git add backend/data/" in yml
    assert "git push" in yml
    assert "python -m butler.cli run" in yml


def test_a70_ci_result_commit_is_atomic_and_not_silent():
    """A70（2026-11-30 P0）：CI 提交结果必须原子+重试+合并，push 失败不许静默吞。

    事故链：23:34 CI 写好机票命中通知并发信，但 commit 步骤用裸 git push，
    撞本机 23:32 抢推 → fetch first 被拒，continue-on-error 吞掉 → 通知整批丢失，
    APP 不弹、用户靠杀进程才看到新报告。修复 = 原子提交（同 A26/A35 机制）。
    """
    yml = SCHEDULED_YML.read_text(encoding="utf-8")
    step = yml[yml.index("- name: Commit results"):yml.index("- name: Upload artifacts")]
    assert "ci_commit_results.py" in step, "CI 结果必须走原子提交工具"
    # 关键：失败必须红灯——不许再出现吞掉 push 失败的 continue-on-error。
    assert "continue-on-error" not in step, \
        "Commit results 不得吞失败（A70：push 被拒必须红灯，不许静默丢通知）"
    assert "if ! python" in step, "原子提交失败必须触发降级分支而非静默继续"

    tool = (ROOT / "tools" / "ci_commit_results.py")
    assert tool.exists(), "缺 CI 原子提交工具"
    src = tool.read_text(encoding="utf-8")
    for token in ("MAX_RETRY = 3", "重取最新 HEAD", "cloud_notices",
                  "'PATCH'", "force': False"):
        assert token in src, "原子提交工具缺要素: %s" % token


def _constraint_row(doc: str, aid: str) -> str:
    """按 A 编号取硬约束行（语义定位，不依赖整篇文档的固定措辞）。

    速查版把 A58–A61 合并成一行，完整措辞在下方分节——拼接所有命中行，
    这样改任一处措辞不会让守卫误判，删掉整条约束才会红。
    """
    return "\n".join(line for line in doc.splitlines() if aid in line)


def test_no_workstation_only_notice_path_claim():
    """文档不得再把本机 automation 描述为通知主链路（A58 硬约束）。

    语义断言：只校验 A58 约束行的**关键语义标记**存在，不锁整句措辞。
    2026-11-30 曾因 APP 写紧凑格式导致文本断言误报，此处避免同类脆弱性。
    """
    row = _constraint_row((ROOT / "docs" / "需求硬约束清单.md").read_text(encoding="utf-8"), "A58")
    assert row, "硬约束清单缺少 A58 行"
    for token in ("关机也要弹", "GitHub Actions", "本机 automation"):
        assert token in row, "A58 行缺少语义标记 %s" % token
    assert "不得是通知唯一来源" in row, "A58 必须声明本机不得是通知唯一来源"


def test_mail_insurance_is_locked_to_user_decision():
    """A59：邮件是用户明确保留的保险，取消权只能归用户（2026-11-30 12:30 拍板）。"""
    doc = (ROOT / "docs" / "需求硬约束清单.md").read_text(encoding="utf-8")
    row = _constraint_row(doc, "A59")
    assert row, "硬约束清单缺少 A59 语义"
    for token in ("邮件是保险", "取消权归用户", "WakeToRun=True"):
        assert token in row, "A59 行缺少语义标记 %s" % token
    # B13 语义：workflow 里有不发邮件声明（用正则容忍标点/换行差异）
    yml = SCHEDULED_YML.read_text(encoding="utf-8")
    import re
    assert re.search(r"云端只做数据更新[^\\n]*不发邮件", yml), "workflow 缺云端不发邮件声明"


def test_guard_alert_mail_permanently_disabled():
    """A60：保障体检/任务失败告警邮件永久停发，早报邮件不受影响。"""
    doctor = (ROOT / "backend" / "scripts" / "rebuild" / "guard" / "doctor.py").read_text(encoding="utf-8")
    guard = (ROOT / "backend" / "scripts" / "rebuild" / "guard" / "guard.py").read_text(encoding="utf-8")
    assert "A60" in doctor and "告警邮件已按用户拍板停发" in doctor
    assert "notify.send(" not in doctor, "doctor.py 不得再发告警邮件"
    assert "A60" in guard and "告警邮件已按用户拍板停发" in guard
    body = guard[guard.find("def send_alert"):guard.find("ALERT_TIP")]
    assert "notify.send(" not in body, "guard.py send_alert 必须短路，不得发信"
    doc = (ROOT / "docs" / "需求硬约束清单.md").read_text(encoding="utf-8")
    assert "A60" in doc and "告警邮件永久停发" in doc


def test_local_publisher_does_not_overwrite_cloud_notices():
    """本机早报发布器不得写自动通知，也不得用本地旧通知覆盖云端新通知。"""
    src = (ROOT / "tools" / "local_morning" / "publish_app.py").read_text(encoding="utf-8")
    assert "LOCAL_NOTICE_DISABLED" in src
    assert "auto notices skipped: A58 cloud-owned" in src
    assert "notices merged before publish" in src
    assert "if rel == 'backend/data/notifications/notices.json':" in src


def test_cloud_etf_task_does_not_recompute_offshore():
    """境外 runner 抓不到境内 ETF 数据源，云端任务只核验状态+写通知。"""
    cfg = json.loads(TASKS_CFG.read_text(encoding="utf-8"))
    etf = next(t for t in cfg["tasks"] if t["id"] == "etf_daily")
    command = " ".join(etf["command"])
    assert "daily_update.py" not in command, (
        "云端重算 ETF 必然 480s 超时→写 error 通知，关机时收到失败弹窗"
    )
    assert "etf_cloud_notice.py" in command
    assert (ROOT / "backend" / "scripts" / "rebuild" / "etf_cloud_notice.py").is_file()


def test_etf_fetch_is_bounded_on_cloud():
    """境外 runner 抓取必须有界降级，避免整任务超时写成失败弹窗。"""
    src = (ROOT / "backend" / "scripts" / "rebuild" / "daily_update.py").read_text(encoding="utf-8")
    assert "timeout_sec=None" in src, "run() 必须支持子脚本级超时"
    assert "TimeoutExpired" in src, "超时必须终止子进程并保留旧数据继续"
    assert "run('fetch_all.py', 'quotes', 'shares', 'cons', timeout_sec=" in src
    assert "run('fetch_margin.py', 'szse', timeout_sec=" in src
    assert "run('fetch_margin.py', 'sse', timeout_sec=" in src
