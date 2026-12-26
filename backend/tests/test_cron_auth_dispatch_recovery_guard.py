# -*- coding: utf-8 -*-
"""2026-12-26 云端 12:30 漏触发守卫：防坏 dispatch 凭据覆盖有效 cron-job 请求头，
并让 watchdog 对已错过的槽自动补跑而非只写告警（且成功后不重复）。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CST = timezone(timedelta(hours=8))
TOKEN = "test-secret-bearer-must-not-leak"


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_preflight_checks_actions_read_only_before_mutation():
    sc = _load("sync_cronjobs_preflight_probe", "tools/sync_cronjobs.py")
    seen = {}

    class Resp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"id": 123, "path": ".github/workflows/scheduled.yml"}).encode()

    class Opener:
        def open(self, req, timeout=None):
            seen.update(method=req.get_method(), url=req.full_url,
                        auth=req.get_header("Authorization"), timeout=timeout)
            return Resp()

    data = sc.validate_dispatch_credential(TOKEN, opener=Opener())
    assert data["id"] == 123
    assert seen["method"] == "GET" and seen["timeout"] == 25
    assert seen["url"].endswith("/repos/IUA970710/my-butler/actions/workflows/scheduled.yml")
    assert seen["auth"] == "Bearer " + TOKEN, "预检必须用即将写入 cron-job 的同一凭据"


def test_rejected_credential_fails_closed_with_zero_cronjob_calls():
    sc = _load("sync_cronjobs_fail_closed_probe", "tools/sync_cronjobs.py")
    real_urlopen = sc.urllib.request.urlopen
    real_api = sc._api
    calls = []
    env_keys = ("CRONJOB_API_KEY", "DISPATCH_PAT")
    saved = {k: os.environ.get(k) for k in env_keys}
    sc._api = lambda method, path, api_key, body=None: (calls.append((method, path)) or {"jobs": []})
    os.environ["CRONJOB_API_KEY"] = "fake-cronjob-key"
    os.environ["DISPATCH_PAT"] = TOKEN
    try:
        for code in (401, 403, 404):
            hits = []
            def denied(req, timeout=None):
                hits.append(req.full_url)
                raise urllib.error.HTTPError(req.full_url, code, "denied", {}, None)
            sc.urllib.request.urlopen = denied
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = sc.main(["--apply", "--json"])
            assert rc == 3, (code, rc)
            assert hits and all("/actions/workflows/scheduled.yml" in u for u in hits)
            assert calls == [], "凭据预检失败后还在改写 cron-job headers"
            assert TOKEN not in out.getvalue() + err.getvalue()
            assert "HTTP %d" % code in err.getvalue() and "拒绝改写" in err.getvalue()
    finally:
        sc.urllib.request.urlopen = real_urlopen
        sc._api = real_api
        for k, v in saved.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v


def _now_after_incident():
    return datetime(2026, 12, 26, 13, 15, 35, tzinfo=CST)


def test_cronjob_failure_recovery_targets_only_missed_slot():
    cw = _load("cloud_watchdog_recovery_probe", "tools/cloud_watchdog.py")
    tasks = [{"id": "weather_daily", "cron": "30 12 * * *", "enabled": True},
             {"id": "stopped", "cron": "30 12 * * *", "enabled": False}]
    probs = [{"title": "butler-1230", "reason": "last_failed", "jobId": 9135362, "lastStatus": 4}]
    before = datetime(2026, 12, 25, 12, 31, 10, tzinfo=CST)
    plan = cw.cronjob_recovery_plan(tasks, probs, {"weather_daily": before}, _now_after_incident())
    assert len(plan) == 1 and plan[0]["task_id"] == "weather_daily", plan
    assert plan[0]["missed_slot"] == "2026-12-26T12:30:00+08:00"
    assert plan[0]["last_success"] == before.isoformat()


def test_recovery_is_idempotent_after_any_success_in_slot():
    cw = _load("cloud_watchdog_idempotent_probe", "tools/cloud_watchdog.py")
    tasks = [{"id": "weather_daily", "cron": "30 12 * * *", "enabled": True}]
    probs = [{"title": "butler-1230", "reason": "last_failed"}]  # 即使 cron-job 仍报旧失败
    after = datetime(2026, 12, 26, 13, 29, 43, tzinfo=CST)
    assert cw.cronjob_recovery_plan(tasks, probs, {"weather_daily": after}, _now_after_incident()) == []


def test_recovery_ignores_unrelated_problem_future_slot_and_disabled():
    cw = _load("cloud_watchdog_boundaries_probe", "tools/cloud_watchdog.py")
    now = datetime(2026, 12, 26, 15, 0, tzinfo=CST)
    tasks = [{"id": "evening", "cron": "0 20 * * *", "enabled": True},
             {"id": "off", "cron": "0 16 * * *", "enabled": False}]
    probs = [{"title": "butler-2000", "reason": "last_failed"}]
    # 20:00 今天还没到点；昨天 20:00 后已成功 → 不能拿未来槽催补跑。
    last = datetime(2026, 12, 25, 20, 1, tzinfo=CST)
    assert cw.cronjob_recovery_plan(tasks, probs, {"evening": last}, now) == []
    # 只报别的 job → 不误补无关任务。
    assert cw.cronjob_recovery_plan(tasks, [{"title": "butler-0900", "reason": "last_failed"}],
                                    {"evening": last}, now) == []


def test_check_emits_recovery_while_keeping_alert_and_action_none():
    cw = _load("cloud_watchdog_wiring_probe", "tools/cloud_watchdog.py")
    now = _now_after_incident()
    tasks = [{"id": "weather_daily", "cron": "30 12 * * *", "enabled": True,
              "tags": ["weather"]}]
    failed_job = [{"title": "butler-1230", "jobId": 9135362, "enabled": True, "lastStatus": 4}]
    real_tasks, real_rows, real_stale = cw._load_tasks, cw._read_jsonl, cw._stale_reports
    rows = [{"status": "ok", "finished_at": "2026-12-25T12:31:10+08:00"}]
    cw._load_tasks = lambda local: tasks
    cw._read_jsonl = lambda path, local: list(rows)
    cw._stale_reports = lambda now, tasks, local: []
    try:
        first = cw.check(now=now, local=False, cronjobs=failed_job, cronjob_checked=True)
        assert first["needs_alert"] is True and first["action"] == "none"
        assert [x["task_id"] for x in first["cronjob_recovery"]] == ["weather_daily"]
        # 补跑成功落盘后，同样仍为 last_failed 的巡检既不重复派发，也不再反复告警。
        rows.append({"status": "ok", "finished_at": "2026-12-26T13:29:43+08:00"})
        second = cw.check(now=now, local=False, cronjobs=failed_job, cronjob_checked=True)
        assert second["needs_alert"] is False and second["cronjob_recovery"] == []
        assert second["cronjob_health"]["status"] == "ok"
        assert second["cronjob_health"]["suppressed_recovered_failures"] == 1
    finally:
        cw._load_tasks, cw._read_jsonl, cw._stale_reports = real_tasks, real_rows, real_stale


def test_stale_alert_suppression_never_swallows_missing_or_disabled():
    cw = _load("cloud_watchdog_stale_alert_probe", "tools/cloud_watchdog.py")
    now = _now_after_incident()
    tasks = [{"id": "weather_daily", "cron": "30 12 * * *", "enabled": True},
             {"id": "etf_daily", "cron": "30 8 * * *", "enabled": True},
             {"id": "evening", "cron": "0 16 * * *", "enabled": True},
             {"id": "off", "cron": "0 16 * * *", "enabled": False}]
    last_ok = {"weather_daily": datetime(2026, 12, 26, 13, 29, 43, tzinfo=CST),
               "etf_daily": datetime(2026, 12, 26, 8, 30, 55, tzinfo=CST),
               "evening": datetime(2026, 12, 25, 16, 1, tzinfo=CST)}
    # 已恢复任务的 last_failed 可以抑制，但 missing / disabled 必须继续告警。
    health = cw.check_cronjob_health(
        [{"title": "butler-1230", "enabled": True, "lastStatus": 4},
         {"title": "butler-0830", "enabled": False, "lastStatus": 1}], tasks)
    out = cw.suppress_recovered_failures(health, tasks, last_ok, now)
    assert {p["reason"] for p in out["problems"]} == {"disabled", "missing"}, out
    assert out["suppressed_recovered_failures"] == 1
    # 无成功记录时必须 fail-closed，不能把从未成功过的任务当「已恢复」。
    out2 = cw.suppress_recovered_failures(health, tasks, {}, now)
    assert {p["reason"] for p in out2["problems"]} == {"last_failed", "disabled", "missing"}, out2


def test_watchdog_workflow_wires_recovery_dispatch():
    wf = (ROOT / ".github/workflows/watchdog.yml").read_text(encoding="utf-8")
    assert "echo \"recover=$RECOVER\" >> $GITHUB_OUTPUT" in wf
    assert "if: steps.check.outputs.recover != ''" in wf
    assert 'gh workflow run scheduled.yml -f task_id="$tid"' in wf
    assert "needs_alert" in wf and "steps.check.outputs.alert == 'true'" in wf
    # 连带发现的同路径旧缺陷：DUE 大写计算却输出小写 $due，超期补跑列表恒空。
    assert 'echo "due=$DUE" >> $GITHUB_OUTPUT' in wf
    assert 'echo "due=$due"' not in wf


def test_sync_workflow_calls_guard_before_apply():
    wf = (ROOT / ".github/workflows/sync-cronjobs.yml").read_text(encoding="utf-8")
    assert "--apply" in wf and "DISPATCH_PAT" in wf
    sc = (ROOT / "tools/sync_cronjobs.py").read_text(encoding="utf-8")
    assert sc.index("validate_dispatch_credential(pat)") < sc.index("existing = _api(\"GET\"")
