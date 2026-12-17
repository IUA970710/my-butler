"""A69 批次②守卫：单一真相源与契约校验。

1. cron 配对：tasks.json(CST) ↔ scheduled.yml(UTC, lead60) 必须一一对应，
   防止"加了任务忘了加触发点"（A67 一次性 cron 误判的教训）。
2. 版本号递增：发布前本地 versionCode 必须大于云端 app_update.json，
   防止 CI success 但重打旧包（2026-11-30 白跑 3 次的根因）。
3. 通知契约：notices.json 每条必须有可解析的 ISO 时间/必需字段，
   防止 APP 因字段缺失丢弹窗（2026-11-30 created_at 无时区事故）。
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import code_health as ch  # noqa: E402

TASKS = ROOT / "backend" / "config" / "tasks.json"
WF = ROOT / ".github" / "workflows" / "scheduled.yml"
GRADLE = ROOT / "app" / "app" / "build.gradle.kts"
APP_UPDATE = ROOT / "backend" / "data" / "app_update.json"
NOTICES = ROOT / "backend" / "data" / "notifications" / "notices.json"


def test_cron_pairing_between_tasks_and_workflow():
    """预设档任务 cron 必须有专属 workflow 触发点（UTC = CST-9h）。

    A258：用户自定义档（09:30~14:30 等）按 A226 由 */30 高频兜底 + cron-job.org
    准点源覆盖，不要求专属 workflow cron；写死「每任务一触发点」会在用户
    APP 增删任务后假红，掩盖真丢槽。预设 6 档一对一强度不降。
    """
    tasks = json.loads(TASKS.read_text(encoding="utf-8"))
    task_crons = {t["cron"] for t in tasks["tasks"] if t.get("enabled")}
    # APP 预设 6 档的 cron（专属触发点契约只覆盖这些）
    preset_crons = {"0 1 * * *", "30 8 * * *", "35 8 * * *",
                    "0 14 * * *", "0 20 * * *", "30 23 * * *"}
    paced = task_crons & preset_crons
    expected = ch.expected_workflow_crons(paced)
    wf_text = WF.read_text(encoding="utf-8")
    wf_crons = set(re.findall(r"cron:\s*'([^']+)'", wf_text))
    regular_expected = {c for c in expected if ch.cron_to_minutes(c) is not None}
    assert expected <= wf_crons, (
        "预设档任务 cron 缺 workflow 触发点: %s" % sorted(expected - wf_crons)
    )
    assert len(regular_expected) == len(paced), "预设档任务 cron 有无法解析的表达式"
    # 自定义档必须由高频兜底 cron 覆盖（A226 双源之一）
    if task_crons - preset_crons:
        assert re.search(r"cron:\s*'\*/[0-9]+ \* \* \* \*'", wf_text), \
            "存在自定义档任务但 workflow 缺高频兜底 cron——准点源挂掉会漏"


def test_version_code_local_ahead_of_cloud_manifest():
    """本地发布的 versionCode 必须 >= 云端 manifest（相等=已发布，小于=倒退）。"""
    gradle = GRADLE.read_text(encoding="utf-8")
    local = int(re.search(r"versionCode\s*=\s*(\d+)", gradle).group(1))
    cloud = json.loads(APP_UPDATE.read_text(encoding="utf-8"))["versionCode"]
    assert local >= cloud, (
        "本地 versionCode %d < 云端 %d：构建只会重打旧包，用户收不到更新" % (local, cloud)
    )


def test_notice_contract_required_fields_and_timezone():
    """notices.json 每条必须是 APP 可解析的通知（A58 created_at 带 +08:00）。"""
    arr = json.loads(NOTICES.read_text(encoding="utf-8"))
    assert isinstance(arr, list)
    required = ("id", "task_id", "title", "created_at", "consumed")
    for i, n in enumerate(arr):
        for key in required:
            assert key in n, "第 %d 条通知缺字段 %s" % (i, key)
        ts = n["created_at"]
        dt = datetime.fromisoformat(ts)
        assert dt.tzinfo is not None, (
            "第 %d 条通知 created_at 无时区（APP 会丢弹窗）: %s" % (i, ts)
        )
        assert re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", ts), (
            "第 %d 条通知时间非秒级 ISO: %s" % (i, ts)
        )


def test_notice_ids_unique():
    """通知 id 必须唯一，否则 APP 去重水位会误判。"""
    arr = json.loads(NOTICES.read_text(encoding="utf-8"))
    ids = [n.get("id") for n in arr]
    assert len(ids) == len(set(ids)), "通知 id 重复"
