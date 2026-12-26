# -*- coding: utf-8 -*-
"""A101 守卫（2026-12-02 用户质疑"APP 新增任务还要手动开网页配？毫无用户体验"）：

tasks.json 是唯一真源，cron-job.org 任务由 tools/sync_cronjobs.py 自动增删。
锁六条回归（行为断言为主）：
  1. 五个现有任务映射到 5 个 CST 槽，不漏；
  2. APP 新增时段任务 → 自动 create 新槽；改时段 → update 不双建；删/停用 → delete；
  3. 手动建的 5 条（title 随意但 URL=dispatch）被收编为 update，不重复 create；
  4. 非本系统的 job 一律不碰（防止误删用户其他定时任务）；
  5. dispatch body/headers 与 A100 契约完全一致，且 PAT 在输出里脱敏；
  6. workflow 由 push tasks.json / 定时 / 手动三路触发，--apply 落 API。
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "sync_cronjobs.py"
WF = ROOT / ".github" / "workflows" / "sync-cronjobs.yml"
TASKS = ROOT / "backend" / "config" / "tasks.json"
sys.path.insert(0, str(ROOT / "backend" / "src"))
# 集合阶段抓真函数引用：monkeypatch 改的是全局模块属性，
# 若在 finally 里写 `urllib.request.urlopen = urllib.request.urlopen` 等于自赋值，
# 会把假函数永久留在进程里污染后续测试（与 A99 playwright 污染同类）。
_REAL_URLOPEN = urllib.request.urlopen
_REAL_SLEEP = time.sleep


def _load_tool():
    spec = importlib.util.spec_from_file_location("sync_cronjobs", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tasks():
    return json.loads(TASKS.read_text(encoding="utf-8"))["tasks"]


def test_five_tasks_map_to_five_slots_no_loss():
    """每个启用任务都必须映射到自己的 CST 槽（A98）。

    A242：槽位不再写死——用户在 APP 增删任务后，写死的旧槽守卫会误红，
    反而掩盖「真丢槽」。改为从 tasks.json 派生期望集，判定强度不降：
    少一个槽、多一个槽、槽值错都红。
    """
    sc = _load_tool()
    tasks = _tasks()
    expected = sorted({sc.parse_daily_slot(t["cron"]) for t in tasks if t.get("enabled")})
    assert None not in expected, "存在无法解析为非固定日频槽的 cron"
    slots = sorted(sc._desired_jobs(tasks, "fake-pat"))
    assert slots == expected, \
        "任务 CST 槽与 tasks.json 不一致——用户 APP 设定时间会与通知错开（A98 违规）: %r != %r" % (slots, expected)
    assert len(slots) == len(tasks), "任务数与槽数不符（有任务丢槽或重复占槽）"


def test_parse_daily_slot_rejects_nonfixed():
    sc = _load_tool()
    assert sc.parse_daily_slot("30 8 * * *") == (8, 30)
    assert sc.parse_daily_slot("*/5 * * * *") is None, "非固定日频不能被当成单槽"
    assert sc.parse_daily_slot("0 20 * * 1") is None, "带星期的 cron 不能收编进按日槽"
    assert sc.parse_daily_slot("bad") is None


def test_app_adds_new_slot_creates_job():
    """用户在 APP 里加一个 20:00 的任务 → 自动新建槽，不碰已有槽。"""
    sc = _load_tool()
    tasks = _tasks() + [{"id": "new_2000", "name": "新任务", "enabled": True,
                         "cron": "0 20 * * *"}]
    plan = sc.build_plan(tasks, [], "fake-pat")
    assert (20, 0) in [c["slot"] for c in plan["create"]], "新增时段没有自动建 job"
    base_slots = {sc.parse_daily_slot(t["cron"]) for t in _tasks() if t.get("enabled")}
    assert (20, 0) not in base_slots, "测试前提失效：20:00 已是现有槽"
    assert len(plan["create"]) == len(base_slots) + 1, "新任务不能影响已有槽"


def test_task_slot_change_updates_not_duplicates():
    """改时段：旧槽 delete、新槽 create；同一槽改配置则 update。"""
    sc = _load_tool()
    existing = [{
        "jobId": 1, "title": "butler-0830", "url": sc.DISPATCH_URL,
        "schedule": {"hours": [8], "minutes": [30]},
    }]
    plan = sc.build_plan(_tasks(), existing, "fake-pat")
    upd = [u for u in plan["update"] if u["slot"] == (8, 30)]
    assert len(upd) == 1 and upd[0]["jobId"] == 1, "已有槽应 PATCH 更新，不是新建"
    assert all(c["slot"] != (8, 30) for c in plan["create"]), "同槽重复建 job"


def test_deleted_and_disabled_tasks_remove_job():
    """停用任一现存任务 → 对应 cron-job.org job 必须被清掉（槽从任务派生，不写死）。"""
    sc = _load_tool()
    tasks = _tasks()
    victim = next(t for t in tasks if t.get("enabled"))
    slot = sc.parse_daily_slot(victim["cron"])
    stale = {"jobId": 9, "title": "butler-stale", "url": sc.DISPATCH_URL,
             "schedule": {"hours": [slot[0]], "minutes": [slot[1]]}}
    disabled = [dict(t) for t in tasks]
    for t in disabled:
        if t["id"] == victim["id"]:
            t["enabled"] = False
    plan = sc.build_plan(disabled, [stale], "fake-pat")
    assert any(d["jobId"] == 9 for d in plan["delete"]), "删/停用任务后 job 未清掉"


def test_manually_created_jobs_adopted_not_duplicated():
    """A100 让用户手动建的每条槽（title 任意）必须被收编，不能又建一遍。

    A242：槽数从 tasks.json 派生，用户增删任务后守卫仍成立。
    """
    sc = _load_tool()
    tasks = _tasks()
    slots = sorted({sc.parse_daily_slot(t["cron"]) for t in tasks if t.get("enabled")})
    manual = [{
        "jobId": 100 + i, "title": "用户手建-%d" % i, "url": sc.DISPATCH_URL,
        "schedule": {"hours": [h], "minutes": [m]},
    } for i, (h, m) in enumerate(slots)]
    plan = sc.build_plan(tasks, manual, "fake-pat")
    assert len(plan["update"]) == len(slots) and not plan["create"] and not plan["delete"], \
        "手动任务未被收编——会出现双份 dispatch 导致双弹"


def test_foreign_jobs_untouched():
    sc = _load_tool()
    foreign = {"jobId": 77, "title": "我的其它监控", "url": "https://example.com/hook",
               "schedule": {"hours": [8], "minutes": [30]}}
    plan = sc.build_plan(_tasks(), [foreign], "fake-pat")
    assert not plan["delete"] and not plan["update"], "不能删/改用户账号里别的任务"


def test_dispatch_contract_and_redaction():
    sc = _load_tool()
    assert sc._dispatch_body() == {"ref": "master", "inputs": {"trigger_source": "external"}}, \
        "dispatch body 与 A100 external 分支不一致"
    hdrs = sc._job_headers("SUPER_SECRET_PAT")
    assert hdrs["Authorization"] == "Bearer SUPER_SECRET_PAT"
    plan = sc.build_plan(_tasks(), [], "SUPER_SECRET_PAT")
    dumped = json.dumps(sc._redact(plan), ensure_ascii=False)
    assert "SUPER_SECRET_PAT" not in dumped, "PAT 泄漏到日志/输出——严重安全问题"


def test_workflow_triggers_and_apply():
    wf = WF.read_text(encoding="utf-8")
    assert "backend/config/tasks.json" in wf, "push tasks.json 不触发同步——APP 改任务无效"
    assert "workflow_dispatch:" in wf, "缺手动触发入口，首次配置无法立刻建任务"
    assert "schedule:" in wf, "缺每日兜底对账"
    assert "python tools/sync_cronjobs.py --cloud-tasks --apply" in wf, "workflow 没有真正落 API"
    assert "CRONJOB_API_KEY: ${{ secrets.CRONJOB_API_KEY }}" in wf
    assert "DISPATCH_PAT: ${{ secrets.DISPATCH_PAT }}" in wf


def test_dry_run_end_to_end_no_api():
    """端到端：dry-run 必须零网络，输出「全部通知槽 + 2 重建槽」全建计划（A104）。

    A258：数量从 tasks.json 派生（用户 APP 会增删任务），不再写死 5/7——
    A242 后用户在 APP 新增 09:30~14:30 六个任务，写死值让守卫假红，
    反而掩盖真丢槽。判定强度不降：少建/多建任一槽都红。
    """
    import subprocess
    env = dict(__import__("os").environ)
    env.pop("CRONJOB_API_KEY", None)
    env["DISPATCH_PAT"] = "fake"
    r = subprocess.run([sys.executable, str(TOOL)], capture_output=True,
                       env=env, timeout=30)
    out = r.stdout.decode("utf-8", "replace")
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    sc = _load_tool()
    notify_n = len({sc.parse_daily_slot(t["cron"]) for t in _tasks()
                    if t.get("enabled") and sc.parse_daily_slot(t["cron"])})
    refresh_n = 2  # ETF 08:25 + 天气 20:00，A104 固定重建槽
    desired = notify_n + refresh_n
    assert "desired=%d" % desired in out and "create=%d" % desired in out, out
    assert "notify=%d refresh=%d" % (notify_n, refresh_n) in out, \
        "通知槽/重建槽数量与 tasks.json 不符（A104/A258 违规）"


def test_api_retries_429_with_backoff():
    """cron-job.org 新建限流 429 必须退避重试，否则首次建 5 槽必挂一半。"""
    sc = _load_tool()
    calls, sleeps = [], []

    class _Resp:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return b'{"jobs":[]}'

    def fake_urlopen(req, timeout=None):
        calls.append(req.full_url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)
        return _Resp()

    sc.urllib.request.urlopen = fake_urlopen
    sc.time.sleep = lambda s: sleeps.append(s)
    try:
        out = sc._api("PUT", "/jobs", "fake-key", {"job": {}})
        assert out == {"jobs": []}
        assert len(calls) == 2, "429 没有重试"
        assert sleeps and sleeps[0] > 0, "429 后没有退避就重试"
    finally:
        sc.urllib.request.urlopen = _REAL_URLOPEN
        sc.time.sleep = _REAL_SLEEP


def test_create_pacing_avoids_rate_limit():
    """连续新建全部通知槽 + 2 重建槽必须拉开间隔，不能撞 1 次/秒限流（A104）。

    A258：数量从 tasks.json 派生，不写死 7——用户 APP 增删任务后写死值假红。
    """
    sc = _load_tool()
    calls, sleeps = [], []
    real_api, real_sleep = sc._api, sc.time.sleep
    real_validate = sc.validate_dispatch_credential
    sc._api = lambda method, path, api_key, body=None: (calls.append((method, path)) or {"jobs": []})
    sc.validate_dispatch_credential = lambda pat: {"id": 1, "path": ".github/workflows/scheduled.yml"}
    sc.time.sleep = lambda s: sleeps.append(s)
    __import__("os").environ["CRONJOB_API_KEY"] = "fake"
    __import__("os").environ["DISPATCH_PAT"] = "fake"
    try:
        assert sc.main(["--apply"]) == 0
        notify_n = len({sc.parse_daily_slot(t["cron"]) for t in _tasks()
                        if t.get("enabled") and sc.parse_daily_slot(t["cron"])})
        want_puts = notify_n + 2
        assert sum(1 for c in calls if c == ("PUT", "/jobs")) == want_puts
        assert sleeps == [1.2] * (want_puts - 1), "连续新建未拉开 1.2 秒，仍会撞限流"
    finally:
        sc._api = real_api
        sc.validate_dispatch_credential = real_validate
        sc.time.sleep = _REAL_SLEEP


# ---- A104：数据重建触发（refresh-report.yml）必须同样由 tasks.json 自动同步 ----

def test_refresh_jobs_cover_etf_and_weather_no_data_stale():
    """ETF 08:25（A124）+ 天气 20:00 重建槽必须存在——只管通知不管数据会断更。"""
    sc = _load_tool()
    jobs = sc._desired_refresh_jobs(_tasks(), "fake-pat")
    assert sorted(jobs) == [("etf", (8, 25)), ("weather", (20, 0))], jobs
    body = json.loads(jobs[("etf", (8, 25))]["extendedData"]["body"])
    assert body == {"ref": "master", "inputs": {
        "task_id": "etf", "dedupe_key": "25 0 * * *"}}, body
    assert sc.REFRESH_DISPATCH_URL.endswith("refresh-report.yml/dispatches")


def test_app_adds_etf_task_auto_inherits_refresh_slot():
    """新增 ETF 任务落在新槽 → 通知与重建两条触发都自动建，不要求用户开网页。"""
    sc = _load_tool()
    tasks = _tasks() + [{"id": "etf_evening", "enabled": True, "cron": "0 20 * * *",
                         "tags": ["etf"]}]
    plan = sc.build_all_plan(tasks, [], "fake-pat")
    refresh_titles = [c["job"]["title"] for c in plan["refresh"]["create"]]
    assert "butler-rf-etf-1955" in refresh_titles, "新增 ETF 任务没有继承重建触发（A124：-5min 数据先就绪）"
    assert any(c["slot"] == (20, 0) for c in plan["notify"]["create"])


def test_disabling_etf_removes_both_triggers():
    """停用 ETF → 通知与重建触发一起清掉，避免空跑。"""
    sc = _load_tool()
    tasks = [dict(t) for t in _tasks()]
    for t in tasks:
        if "etf" in (t.get("tags") or []):
            t["enabled"] = False
    plan = sc.build_all_plan(tasks, [], "fake-pat")
    assert (8, 25) not in plan["refresh"]["desired_slots"], "停用 ETF 后重建触发未清掉"
    assert (20, 0) in plan["refresh"]["desired_slots"], "天气 20:00 重建不应被 ETF 停用误伤"


def test_refresh_family_does_not_clobber_notify_jobs():
    """两家族 job 必须分开管理：重建任务不能被当通知任务删掉/改写。"""
    sc = _load_tool()
    refresh_job = {
        "jobId": 55, "title": "butler-rf-etf-0825", "url": sc.REFRESH_DISPATCH_URL,
        "schedule": {"hours": [8], "minutes": [25]},
        "extendedData": {"body": json.dumps({"inputs": {"task_id": "etf"}})},
    }
    notify_job = {"jobId": 56, "title": "butler-0830", "url": sc.DISPATCH_URL,
                  "schedule": {"hours": [8], "minutes": [30]}}
    plan = sc.build_all_plan(_tasks(), [refresh_job, notify_job], "fake-pat")
    assert [u["jobId"] for u in plan["refresh"]["update"]] == [55]
    assert [u["jobId"] for u in plan["notify"]["update"]] == [56]
    assert plan["delete"] == [], "两家族互相误删会造成漏通知或断更"


def test_a124_old_0840_refresh_job_is_replaced_not_kept():
    """A124 迁移：线上旧的 butler-rf-etf-0840 必须被删掉并新建 0825，不能两槽并存。"""
    sc = _load_tool()
    old = {"jobId": 77, "title": "butler-rf-etf-0840", "url": sc.REFRESH_DISPATCH_URL,
           "schedule": {"hours": [8], "minutes": [40]}}
    plan = sc.build_all_plan(_tasks(), [old], "fake-pat")
    assert [d["jobId"] for d in plan["delete"]] == [77], "旧 08:40 重建 job 未清理（会双跑）"
    created_refresh = sorted(c["job"]["title"] for c in plan["refresh"]["create"])
    assert created_refresh == ["butler-rf-etf-0825", "butler-rf-weather-2000"], plan
    assert not any(u["jobId"] == 77 for u in plan["update"]), "旧槽不能被 PATCH 成新槽后仍留旧标题"


def test_refresh_workflow_has_dedupe_key_and_shared_group():
    """refresh-report.yml 必须支持 dedupe_key 并与原生 cron 共用并发组。"""
    wf = (ROOT / ".github" / "workflows" / "refresh-report.yml").read_text(encoding="utf-8")
    assert "dedupe_key:" in wf, "缺 dedupe_key 输入，外部与原生会双跑重建"
    assert "inputs.dedupe_key || github.event.schedule" in wf, \
        "并发组未按 dedupe_key 归一，同槽会重复重建"
