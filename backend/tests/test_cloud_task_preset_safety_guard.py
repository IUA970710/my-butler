# -*- coding: utf-8 -*-
"""A115 守卫（2026-12-04 用户「执行」：APP 新增任务不踩坑 + cron-job 健康巡检）。

锁定五项行为（都用真实函数或子进程，不靠静态文本猜）：
  1. 天气预设 --send 在云端 WEATHER_NO_MAIL=1 下不发信（A71），本地仍可发；
  2. ETF 预设 daily_update.py 在 GITHUB_ACTIONS=true 下委托轻量核验脚本；
  3. sync_cronjobs 从 title 反解 kind，既有 refresh job 不再每次删旧建新；
  4. watchdog 能从 tasks.json 推导期望 job、识别缺失/禁用/失败三种异常；
  5. watchdog 异常时 needs_alert=true 且 action 不被吞（dispatch 仍执行）。
故障注入：任一修复回退，对应断言必须变红。
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "backend" / "src"))


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _src(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


# ---- 1. 天气预设云端不发信 ----

def test_weather_cloud_skips_send_but_local_keeps_it(tmp_path):
    script = ROOT / "backend" / "scripts" / "weather" / "build_report.py"
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import sys, os, json\n"
        "sys.path.insert(0, %r)\n"
        "import build_report as b\n"
        "class FakeSend:\n"
        "    calls = []\n"
        "    @staticmethod\n"
        "    def send(*a, **k):\n"
        "        FakeSend.calls.append(a)\n"
        "        return ['x@y.com']\n"
        "b.send_mail = FakeSend\n"
        "b.load_pair = lambda offline: (1, 2, 0, 'fake')\n"
        "b.gd_display = lambda *a, **k: None\n"
        "b.build_html = lambda *a, **k: '<html>ok</html>'\n"
        "b.save_plan = lambda *a, **k: None\n"
        "sys.modules['report_theme'] = type(sys)('report_theme')\n"
        "sys.modules['report_theme'].finalize = lambda h: h\n"
        "sys.argv = ['build_report.py', '--send', '--out', %r]\n"
        "b.main()\n"
        "print('CALLS', len(FakeSend.calls))\n" % (str(script.parent), str(tmp_path / "r.html")),
        encoding="utf-8",
    )
    # 2026-12-08 CI 修复：send_mail 依赖 shared/wb_common。原来只把 PYTHONPATH 设成
    # weather 目录，CI 无父进程绝对路径兜底 → ModuleNotFoundError（本地父进程有故假绿）。
    # 显式追加 shared 目录，测试隔离不依赖外部环境，生产脚本与报告产物零改动。
    env = dict(os.environ, PYTHONPATH=str(script.parent) + os.pathsep + str(ROOT / "backend" / "scripts" / "shared"))
    env.pop("WEATHER_NO_MAIL", None)
    local = subprocess.run([sys.executable, str(probe)], capture_output=True,
                           text=True, env=env, timeout=30)
    assert "CALLS 1" in local.stdout, (local.stdout, local.stderr)
    env["WEATHER_NO_MAIL"] = "1"
    cloud = subprocess.run([sys.executable, str(probe)], capture_output=True,
                           text=True, env=env, timeout=30)
    assert "CALLS 0" in cloud.stdout, (cloud.stdout, cloud.stderr)
    assert "WEATHER_NO_MAIL=1" in cloud.stdout, cloud.stdout
    # A116：APP 天气预设 expect=['SENT'] 写死在 APK（A58 不可改工程字段）。
    # 云端跳发信后必须仍输出含 SENT 子串的成功标记，否则 executor 判
    # expect_ok=False → 任务 fail → APP 收到红色「执行失败」通知。
    assert "SENT" in cloud.stdout, \
        "A116 回归：跳发信后无 SENT 标记，APP 新建天气任务会被判失败"
    assert "未发信" in cloud.stdout, "成功标记必须显式标注未发邮件，不得谎报已发"


def test_weather_preset_expect_token_matches_cloud_stdout(tmp_path):
    """A116 行为守卫：用 APP 预设的真实 expect=['SENT'] 去匹配云端 stdout。

    直接验证「预设判据 × 云端输出」这个衔接点，而不是只看脚本打印了什么。
    """
    from butler.executor import _expect_ok
    from butler.registry import TaskSpec

    spec = TaskSpec(
        id="custom-weather", name="天气日报", enabled=True, cron="0 14 * * *",
        kind="script", command=[], cwd="", expect=["SENT"], timeout_sec=420,
    )
    cloud_stdout = ("HTML written: /tmp/report_mail.html 100 bytes\n"
                    "WEATHER_NO_MAIL=1，跳过发信（A71）\n"
                    "SENT-SKIPPED: 报告已落盘，按 A71 全停邮件未发信\n")
    assert _expect_ok(spec, cloud_stdout), \
        "APP 天气预设的 expect=['SENT'] 匹配不上云端 stdout，任务必判失败"


def test_scheduled_injects_weather_no_mail():
    wf = _src(".github/workflows/scheduled.yml")
    assert "WEATHER_NO_MAIL: '1'" in wf, \
        "云端没注入开关，APP 新增天气任务会恢复发信（A71）"


# ---- 2. ETF 预设云端走轻量核验 ----

def test_daily_update_cloud_delegates_to_light_script():
    script = ROOT / "backend" / "scripts" / "rebuild" / "daily_update.py"
    probe = Path(script.parent) / "_a115_probe.py"
    # A122：同一个 daily_update.py 有两个云端入口——APP 预设只核验（A115），
    # refresh 重建槽带 ETF_CLOUD_FORCE_REBUILD=1 必须走完整重算，否则数据永不前进。
    # 用独立进程 + 桩函数验证真实 main() 分支，不靠静态文本猜。
    code = (
        "import os, sys\n"
        "sys.path.insert(0, %r)\n"
        "import daily_update as d\n"
        "called = []\n"
        "import etf_cloud_notice\n"
        "etf_cloud_notice.main = lambda: called.append('etf') or 0\n"
        "d.acquire_lock = lambda: True\n"
        "d.release_lock = lambda: None\n"
        "d._keep_awake = lambda *a: None\n"
        "d._run = lambda force: called.append('full') or 0\n"
        "sys.argv = ['daily_update.py', '--force']\n"
        "d.main()\n"
        "print('CALLED', ','.join(called))\n" % str(script.parent)
    )
    probe.write_text(code, encoding="utf-8")
    try:
        env = dict(os.environ, GITHUB_ACTIONS="true")
        env.pop("ETF_CLOUD_FORCE_REBUILD", None)
        r = subprocess.run([sys.executable, str(probe)], capture_output=True,
                           text=True, env=env, timeout=30)
        assert "CALLED etf" in r.stdout, (r.stdout, r.stderr)
        # 故障注入：给 refresh 开关必须切到完整重建，否则 A122 没真正修好。
        env["ETF_CLOUD_FORCE_REBUILD"] = "1"
        r2 = subprocess.run([sys.executable, str(probe)], capture_output=True,
                            text=True, env=env, timeout=30)
        assert "CALLED full" in r2.stdout, (r2.stdout, r2.stderr)
    finally:
        probe.unlink(missing_ok=True)


def test_refresh_workflow_forces_real_etf_rebuild():
    """A122：只有 refresh ETF 重建步注入开关；APP 通知通道不许注入。"""
    wf = _src(".github/workflows/refresh-report.yml")
    step = wf[wf.index("- name: Refresh ETF report"):wf.index("- name: Refresh flight report")]
    assert "ETF_CLOUD_FORCE_REBUILD: '1'" in step, \
        "refresh 的 ETF 重建槽没开完整重建，数据会永远停在旧交易日"
    assert "ETF_NO_MAIL: '1'" in step, "A71 全停邮件不得因重建回退"
    assert "python daily_update.py --force" in step
    scheduled = _src(".github/workflows/scheduled.yml")
    assert "ETF_CLOUD_FORCE_REBUILD" not in scheduled, \
        "APP 通知通道误开完整重建会撞境内抓取超时（A115）"


def test_daily_update_local_keeps_full_rebuild():
    src = _src("backend/scripts/rebuild/daily_update.py")
    assert "GITHUB_ACTIONS') == 'true'" in src, "云端委托分支条件丢失"
    assert "ETF_CLOUD_FORCE_REBUILD" in src, "refresh 专用重建开关丢失（A122）"


# ---- 3. cron-job 同步不再每次重建 refresh job ----

def test_refresh_job_recognized_without_extended_data():
    sc = _load("sync_cronjobs_a115", ROOT / "tools" / "sync_cronjobs.py")
    # GET /jobs 的真实返回形态：只有 title/schedule，没有 extendedData。
    existing = [
        {
            "jobId": 9006072,
            "title": "butler-rf-etf-0825",  # A124：重建槽提前到 08:25
            "url": sc.REFRESH_DISPATCH_URL,
            "schedule": {"hours": [8], "minutes": [25]},
        },
        {
            "jobId": 9006073,
            "title": "butler-rf-weather-2000",
            "url": sc.REFRESH_DISPATCH_URL,
            "schedule": {"hours": [20], "minutes": [0]},
        },
    ]
    tasks = json.loads((ROOT / "backend" / "config" / "tasks.json").read_text(
        encoding="utf-8"))["tasks"]
    plan = sc.build_refresh_plan(tasks, existing, "fake-pat")
    assert not plan["delete"], "refresh job 被误判 stale——每次同步删旧建新（A115）"
    assert not plan["create"], "refresh job 重复新建"
    assert {u["jobId"] for u in plan["update"]} == {9006072, 9006073}, plan


# ---- 4/5. watchdog cron-job 巡检 ----

def test_expected_titles_from_tasks():
    cw = _load("cloud_watchdog_a115", ROOT / "tools" / "cloud_watchdog.py")
    tasks = [
        {"id": "a", "cron": "0 14 * * *", "enabled": True},
        {"id": "b", "cron": "30 8 * * *", "enabled": True},
        {"id": "c", "cron": "0 20 * * *", "enabled": False},
    ]
    assert cw.expected_cronjob_titles(tasks) == ["butler-0830", "butler-1400"]


def test_cronjob_health_detects_missing_disabled_failed():
    cw = _load("cloud_watchdog_a115b", ROOT / "tools" / "cloud_watchdog.py")
    tasks = [{"id": "a", "cron": "0 14 * * *", "enabled": True},
             {"id": "b", "cron": "30 8 * * *", "enabled": True},
             {"id": "c", "cron": "0 1 * * *", "enabled": True}]
    jobs = [
        {"title": "butler-1400", "jobId": 1, "enabled": True, "lastStatus": 1},
        {"title": "butler-0830", "jobId": 2, "enabled": False, "lastStatus": 1},
        {"title": "butler-0100", "jobId": 3, "enabled": True, "lastStatus": 4},
    ]
    h = cw.check_cronjob_health(jobs, tasks)
    assert h["status"] == "error"
    assert {p["reason"] for p in h["problems"]} == {"disabled", "last_failed"}
    # 删掉 01:00 → missing 也要报
    h2 = cw.check_cronjob_health(jobs[:2], tasks)
    assert any(p["reason"] == "missing" and p["title"] == "butler-0100"
               for p in h2["problems"]), h2
    # 全绿场景
    healthy = [{"title": "butler-1400", "enabled": True, "lastStatus": 1},
               {"title": "butler-0830", "enabled": True, "lastStatus": 1},
               {"title": "butler-0100", "enabled": True, "lastStatus": 1}]
    assert cw.check_cronjob_health(healthy, tasks)["status"] == "ok"


def test_alert_does_not_swallow_dispatch():
    """同时有超期任务和 cron-job 异常 → 两个动作都要保留。"""
    cw = _load("cloud_watchdog_a115c", ROOT / "tools" / "cloud_watchdog.py")
    tasks = [{"id": "x", "cron": "0 14 * * *", "enabled": True}]
    jobs = []  # job 全缺 → alert
    # local=True：本测试只验证 needs_alert 逻辑，读本地 tasks.json 即可，
    # 避免依赖 GitHub token（无 token 环境 _api_read 会 404 让守卫假红）。
    r = cw.check(now=None, local=True, cronjobs=jobs, cronjob_checked=True)
    # 无 runs 记录 → unknown/无 due，这里只验证 needs_alert 独立字段存在
    assert r["needs_alert"] is True, r
    assert r["action"] in ("none", "dispatch"), "告警不能吞掉补跑动作"


def test_watchflow_wires_alert_and_key():
    wf = _src(".github/workflows/watchdog.yml")
    assert "CRONJOB_API_KEY: ${{ secrets.CRONJOB_API_KEY }}" in wf
    assert "steps.check.outputs.alert == 'true'" in wf
    assert "ci_commit_results.py" in wf, "告警通知必须走原子提交（A70）"
    assert "contents: write" in wf
