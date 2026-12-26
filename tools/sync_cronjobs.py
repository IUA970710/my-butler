#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A101 cron-job.org 外部触发器自动同步器。

背景（2026-12-02 用户质疑）：A100 让用户在网页手动建 5 条定时任务，
但 APP 里新增/改时段/删任务时还要再开网页单独配置——"毫无用户体验"。
根治：tasks.json 是唯一真源，本工具把它推导成 cron-job.org 任务集并自动增删。

A104（2026-12-02 ETF 断更）：GitHub cron 整槽漏跑同样打在 refresh-report.yml，
通知准点了数据仍是旧的。本工具同时管理两个触发家族：
  - notify：scheduled.yml —— 命中判定 + APP 弹窗（A98 时效契约）
  - refresh：refresh-report.yml —— 真正抓数重算报告（ETF/天气 20:00）
两者槽位都从 tasks.json 推导，新增任务自动继承，用户零网页操作。

设计：
  - 以"时间槽"为单位（不是任务）：同一时刻多个任务只需 1 条 dispatch，
    run_due 会把该槽所有到期任务一次跑完；APP 新增任务若落在已有槽不新增网页任务。
  - 幂等归属：title 前缀 `butler-` 或 url == DISPATCH_URL 的任务视为本系统管理；
    其余任务一律不碰（用户可能在同账号放别的定时任务）。
  - 手动建的 5 条（A100 临时方案）会被"收编"：同槽改配置、异槽删除，不产生重复。
  - 每次运行都 PATCH 既有任务，让 PAT 轮换后 headers 自动同步。

用法：
  python tools/sync_cronjobs.py --dry-run            # 只打印计划，零 API
  python tools/sync_cronjobs.py --apply              # 真的同步
  python tools/sync_cronjobs.py --apply --json       # CI 用，JSON 输出

环境变量：
  CRONJOB_API_KEY  cron-job.org Console → Settings → API key
  DISPATCH_PAT     GitHub fine-grained PAT（仅本仓库 Actions 读写）
  SYNC_TASKS_PATH  可选，覆盖 tasks.json 路径（测试用）
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from _common import GITHUB_API, DEFAULT_REPO, github_token, gh_headers, no_redirect_opener
except ImportError:
    GITHUB_API, DEFAULT_REPO = "https://api.github.com", "IUA970710/my-butler"
    github_token = gh_headers = no_redirect_opener = None

API = "https://api.cron-job.org"
WORKFLOW = "scheduled.yml"
BRANCH = "master"
DISPATCH_URL = "%s/repos/%s/actions/workflows/%s/dispatches" % (GITHUB_API, DEFAULT_REPO, WORKFLOW)
# A104：数据重建同样不能依赖 GitHub cron（2026-12-02 ETF 原 08:40 整槽漏跑断更）。
# A124（2026-12-08）：ETF 重建槽由 08:40 提前到 08:25，08:30 核验通知不变。
# 第二个外部触发家族：dispatch refresh-report.yml 真正重算报告，槽位仍从 tasks.json 推导。
REFRESH_WORKFLOW = "refresh-report.yml"
REFRESH_DISPATCH_URL = "%s/repos/%s/actions/workflows/%s/dispatches" % (
    GITHUB_API, DEFAULT_REPO, REFRESH_WORKFLOW)
REFRESH_TITLE_PREFIX = "butler-rf-"
# tag -> (报告类型, 相对任务槽的分钟偏移)。
#   etf：任务槽 08:30 只做状态核验/通知（A121），真正抓数重建 A124 起提前 5 分钟到
#        08:25（-5min）。提前的是不弹通知的数据 job，准点通知通道仍 08:30（A120 不破）：
#        用户 08:30 点通知进 APP 时数据已重建完，消掉原先 10 分钟的旧数据窗口。
#        A102 原 +10min（08:40）是历史配置，已被 A124 覆盖。
#   flight：任务槽本身 command=check.py 已是全量重建，外部 scheduled 触发已覆盖，
#           不再重复建 refresh job（避免同一时刻两次 check.py 竞争 state.json）。
#   weather：任务槽 build_report.py 已重建；但 20:00 第二轮整页刷新在 tasks.json 没有
#           对应任务，用 EXTRA_REFRESH_SLOTS 绑定 weather 任务存在性自动继承。
REPORT_BY_TAG = {"etf": ("etf", -5)}
EXTRA_REFRESH_SLOTS = [("weather", 20, 0)]   # (报告类型, 小时, 分钟)
TASKS_PATH = ROOT / "backend" / "config" / "tasks.json"
TITLE_PREFIX = "butler-"
SCHEDULE_TZ = "Asia/Shanghai"   # cron-job.org 用 PHP 时区串；tasks.json 的 cron 是 CST


def _dispatch_body() -> dict:
    # 必须与 A100 / test_external_scheduler_contract_guard 完全一致
    return {"ref": BRANCH, "inputs": {"trigger_source": "external"}}


def _job_headers(pat: str) -> dict:
    return {
        "Authorization": "Bearer " + pat,
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def validate_dispatch_credential(pat: str, opener=None) -> dict:
    """在改写 cron-job.org 前，用只读 GitHub API 验证 dispatch 凭据。

    事故（2026-12-26）：DISPATCH_PAT 在 GitHub secret 中已失效，但 sync
    仍显示成功；每次 PATCH 都把坏 Bearer 写进全部 job。下一次准点触发
    butler-1230 返回 JobStatus=4，直到 watchdog 才暴露。

    这里只 GET scheduled.yml 的 workflow 元数据（需要 Actions read），
    不创建任何 run；任何非 200/非 workflow 响应都 fail-closed，调用方必须
    在触碰 cron-job.org 前中止，保留远端上一份已知可用的请求头。
    """
    if not pat:
        raise RuntimeError("DISPATCH_PAT 为空，拒绝改写 cron-job.org")
    url = "%s/repos/%s/actions/workflows/%s" % (GITHUB_API, DEFAULT_REPO, WORKFLOW)
    req = urllib.request.Request(url, headers=_job_headers(pat), method="GET")
    fn = opener.open if opener is not None else urllib.request.urlopen
    try:
        with fn(req, timeout=25) as resp:
            status = getattr(resp, "status", None)
            if status is None:
                try:
                    status = resp.getcode()
                except (AttributeError, TypeError):
                    status = None
            if status not in (None, 200):
                raise RuntimeError("HTTP %s" % status)
            data = json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        # 只报状态码，不回显可能带有凭据的上游正文。
        hint = "（凭据无效/已撤销/权限不足，或无权访问该仓库）" if exc.code in (401, 403, 404) else ""
        raise RuntimeError("DISPATCH_PAT 预检失败：GitHub Actions 返回 HTTP %d%s；"
                           "拒绝改写 cron-job.org，远端旧配置保持不变" % (exc.code, hint)) from exc
    except RuntimeError as exc:
        raise RuntimeError("DISPATCH_PAT 预检失败：%s；拒绝改写 cron-job.org，远端旧配置保持不变"
                           % str(exc)) from exc
    except Exception as exc:
        raise RuntimeError("DISPATCH_PAT 预检失败：%s；拒绝改写 cron-job.org，远端旧配置保持不变"
                           % type(exc).__name__) from exc
    if not isinstance(data, dict) or not data.get("id"):
        raise RuntimeError("DISPATCH_PAT 预检失败：GitHub 未返回 workflow 元数据；拒绝改写 cron-job.org")
    return data


def _refresh_body(kind: str, slot: tuple[int, int]) -> dict:
    """与 refresh-report.yml 的 workflow_dispatch 输入严格对应。

    dedupe_key 填该槽对应的原生 cron 串，让外部触发与原生兜底共用并发组，
    避免两条链路同一时刻各跑一次重建（双写 state.json / 双次 git push）。
    """
    hour, minute = slot
    # refresh-report.yml 的 schedule 用 UTC（CST-8）：08:25 CST -> 00:25 UTC -> '25 0 * * *'
    utc_hour = (hour - 8) % 24
    return {"ref": BRANCH, "inputs": {
        "task_id": kind,
        "dedupe_key": "%d %d * * *" % (minute, utc_hour),
    }}


def parse_daily_slot(cron: str) -> tuple[int, int] | None:
    """把 tasks.json 的日频 cron 解析成 (hour, minute) CST 槽。

    仅支持固定时刻的日频（APP TIME_SLOTS 六档全是这种）：`m h * * *`。
    非日频或分钟/小时为通配符的任务返回 None——由原生 GitHub schedule +
    watchdog 覆盖，不误建 cron-job.org 任务。
    """
    if not cron or not isinstance(cron, str):
        return None
    parts = cron.split()
    if len(parts) != 5:
        return None
    minute, hour, dom, month, dow = parts
    if any(p != "*" for p in (dom, month, dow)):
        return None
    def _num(value: str, low: int, high: int) -> int | None:
        if not value.isdigit():
            return None
        n = int(value)
        return n if low <= n <= high else None
    m = _num(minute, 0, 59)
    h = _num(hour, 0, 23)
    return (h, m) if h is not None and m is not None else None


def _slot_title(hour: int, minute: int) -> str:
    return "%s%02d%02d" % (TITLE_PREFIX, hour, minute)


def _desired_jobs(tasks: list[dict], pat: str) -> dict[tuple[int, int], dict]:
    """按任务集推导期望的 cron-job.org 任务（按槽去重）。"""
    out: dict[tuple[int, int], dict] = {}
    for task in tasks:
        if not task.get("enabled", True):
            continue
        slot = parse_daily_slot(task.get("cron", ""))
        if slot is None:
            continue
        hour, minute = slot
        if slot in out:
            continue
        out[slot] = {
            "title": _slot_title(hour, minute),
            "url": DISPATCH_URL,
            "enabled": True,
            "saveResponses": False,
            "requestMethod": 1,   # POST
            "schedule": {
                "timezone": SCHEDULE_TZ,
                "expiresAt": 0,
                "hours": [hour],
                "minutes": [minute],
                "mdays": [-1],
                "months": [-1],
                "wdays": [-1],
            },
            "extendedData": {
                "headers": _job_headers(pat),
                "body": json.dumps(_dispatch_body(), separators=(",", ":")),
            },
        }
    return out


def _existing_slot(job: dict) -> tuple[int, int] | None:
    sched = job.get("schedule") or {}
    hours, minutes = sched.get("hours") or [], sched.get("minutes") or []
    if len(hours) != 1 or len(minutes) != 1:
        return None
    h, m = hours[0], minutes[0]
    if not isinstance(h, int) or not isinstance(m, int):
        return None
    return (h, m)


def _is_owned(job: dict) -> bool:
    """兼容旧调用：任一家族都属于本系统管理。"""
    return _family(job) is not None


def _family(job: dict) -> str | None:
    """判定 job 属于哪个触发家族：notify / refresh / 外部（用户自己建的）。"""
    title = str(job.get("title", ""))
    url = str(job.get("url", "")).rstrip("/")
    # URL 精确匹配优先：即使 title 被用户改过也不会漏管/误管。
    if url == REFRESH_DISPATCH_URL.rstrip("/") or title.startswith(REFRESH_TITLE_PREFIX):
        return "refresh"
    if url == DISPATCH_URL.rstrip("/") or title.startswith(TITLE_PREFIX):
        return "notify"
    return None


def _refresh_slot(base: tuple[int, int], offset_min: int) -> tuple[int, int]:
    total = base[0] * 60 + base[1] + offset_min
    return ((total // 60) % 24, total % 60)


def _desired_refresh_jobs(tasks: list[dict], pat: str) -> dict[tuple[str, tuple[int, int]], dict]:
    """从 tasks.json 推导数据重建触发（按 报告类型+槽 去重）。

    新增任务只要带 etf tag 就自动继承 08:25 重建（A124，任务槽 -5min）；停用/删除则自动清掉，
    与通知触发共用同一套增删链路，不需要用户开网页。
    """
    out: dict[tuple[str, tuple[int, int]], dict] = {}
    active_weather = False
    for task in tasks:
        if not task.get("enabled", True):
            continue
        tags = task.get("tags") or []
        if "weather" in tags:
            active_weather = True
        slot0 = parse_daily_slot(task.get("cron", ""))
        if slot0 is None:
            continue
        for tag, (kind, offset) in REPORT_BY_TAG.items():
            if tag not in tags:
                continue
            slot = _refresh_slot(slot0, offset)
            key = (kind, slot)
            if key in out:
                continue
            out[key] = _make_refresh_job(kind, slot, pat)
    if active_weather:
        for kind, hour, minute in EXTRA_REFRESH_SLOTS:
            key = (kind, (hour, minute))
            if key not in out:
                out[key] = _make_refresh_job(kind, (hour, minute), pat)
    return out


def _make_refresh_job(kind: str, slot: tuple[int, int], pat: str) -> dict:
    hour, minute = slot
    return {
        "title": "%s%s-%02d%02d" % (REFRESH_TITLE_PREFIX, kind, hour, minute),
        "url": REFRESH_DISPATCH_URL,
        "enabled": True,
        "saveResponses": False,
        "requestMethod": 1,   # POST
        "schedule": {
            "timezone": SCHEDULE_TZ,
            "expiresAt": 0,
            "hours": [hour],
            "minutes": [minute],
            "mdays": [-1],
            "months": [-1],
            "wdays": [-1],
        },
        "extendedData": {
            "headers": _job_headers(pat),
            "body": json.dumps(_refresh_body(kind, slot), separators=(",", ":")),
        },
    }


def _refresh_kind(job: dict) -> str:
    """A115：从 job 反解报告类型。

    官方 `GET /jobs` 的 Job 对象**不含 extendedData**（只有 `GET /jobs/<id>`
    的 DetailedJob 才有），所以从 body 读 task_id 恒为空——每次同步都把既有
    refresh job 判成 stale：删旧建新、jobId 天天变、多耗 API 配额。
    本系统的 refresh job 由 `_make_refresh_job` 建，title 形如
    `butler-rf-etf-0825`（A124；旧 0840 为历史示例），类型嵌在 title 里，可靠且零额外 API 调用。
    优先仍读 extendedData（兼容将来 API 返回详情），缺失时回落 title。
    """
    body = {}
    try:
        body = json.loads((job.get("extendedData") or {}).get("body") or "{}")
    except (ValueError, TypeError):
        pass
    kind = str((body.get("inputs") or {}).get("task_id") or "")
    if not kind:
        title = str(job.get("title") or "")
        if title.startswith(REFRESH_TITLE_PREFIX):
            rest = title[len(REFRESH_TITLE_PREFIX):]
            kind = rest.rsplit("-", 1)[0] if "-" in rest else rest
    return kind


def build_refresh_plan(tasks: list[dict], existing: list[dict], pat: str) -> dict:
    """纯函数：推导数据重建触发的 create/update/delete 计划。"""
    desired = _desired_refresh_jobs(tasks, pat)
    claimed: set[tuple[str, tuple[int, int]]] = set()
    update, delete, keep = [], [], []
    for job in existing:
        if _family(job) != "refresh":
            continue
        jid = job.get("jobId")
        slot = _existing_slot(job)
        kind = _refresh_kind(job)
        key = (kind, slot)
        if slot is None or key not in desired or key in claimed:
            delete.append({"jobId": jid, "title": job.get("title"), "reason": "stale_or_duplicate",
                           "family": "refresh"})
            continue
        claimed.add(key)
        update.append({"jobId": jid, "slot": slot, "job": desired[key], "family": "refresh"})
    create = [{"slot": k[1], "kind": k[0], "job": job, "family": "refresh"}
              for k, job in desired.items() if k not in claimed]
    return {
        "create": sorted(create, key=lambda x: x["job"]["title"]),
        "update": sorted(update, key=lambda x: x["job"]["title"]),
        "delete": delete,
        "keep": sorted(claimed, key=str),
        "desired_slots": sorted({s for _, s in desired}),
    }


def build_all_plan(tasks: list[dict], existing: list[dict], pat: str) -> dict:
    """通知触发 + 数据重建触发合并成一个执行计划（仍是纯函数）。"""
    notify_existing = [j for j in existing if _family(j) == "notify"]
    refresh_existing = [j for j in existing if _family(j) == "refresh"]
    n = build_plan(tasks, notify_existing, pat)
    r = build_refresh_plan(tasks, refresh_existing, pat)
    merged = {k: n.get(k, []) + r.get(k, []) for k in ("create", "update", "delete", "keep")}
    merged["desired_slots"] = sorted(set(n["desired_slots"]) | set(r["desired_slots"]))
    merged["notify"] = {"desired_slots": n["desired_slots"], "create": n["create"],
                        "update": n["update"], "delete": n["delete"]}
    merged["refresh"] = {"desired_slots": r["desired_slots"], "create": r["create"],
                         "update": r["update"], "delete": r["delete"]}
    return merged


def build_plan(tasks: list[dict], existing: list[dict], pat: str) -> dict:
    """纯函数：推导 create/update/delete/keep 计划（不联网，便于守卫行为断言）。"""
    desired = _desired_jobs(tasks, pat)
    claimed: set[tuple[int, int]] = set()
    update, delete, keep = [], [], []
    for job in existing:
        if not _is_owned(job):
            continue
        jid = job.get("jobId")
        slot = _existing_slot(job)
        if slot is None or slot not in desired or slot in claimed:
            delete.append({"jobId": jid, "title": job.get("title"), "reason": "stale_or_duplicate"})
            continue
        claimed.add(slot)
        target = desired[slot]
        # 每次都 PATCH：让 PAT 轮换后 headers 自动同步；同时修正标题/URL 漂移。
        update.append({"jobId": jid, "slot": slot, "job": target})
    create = [{"slot": slot, "job": job} for slot, job in desired.items() if slot not in claimed]
    return {
        "create": sorted(create, key=lambda x: x["slot"]),
        "update": sorted(update, key=lambda x: x["slot"]),
        "delete": delete,
        "keep": sorted(claimed),
        "desired_slots": sorted(desired),
    }


def _api(method: str, path: str, api_key: str, body: dict | None = None) -> dict:
    """带 429 退避重试的 API 调用。

    cron-job.org 官方限流：新建任务 1 次/秒、5 次/分；批量同步 5 槽必然撞限流，
    首次上线实测 PUT /jobs 第 2 条就 HTTP 429。这里按 Retry-After（或指数退避）
    重试，避免"任务建一半"导致 APP 设定时间与通知错开（A98 违规）。
    """
    payload = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        API + path, data=payload, method=method,
        headers={"Authorization": "Bearer " + api_key,
                 "Content-Type": "application/json",
                 "User-Agent": "haodong-cron-sync"},
    )
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < 5:
                raw = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    delay = float(raw) if raw else min(2 ** attempt, 8)
                except (TypeError, ValueError):
                    delay = min(2 ** attempt, 8)
                time.sleep(max(delay, 0.2) + 0.3)
                continue
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise RuntimeError("cron-job.org API %s %s -> HTTP %d: %s"
                               % (method, path, exc.code, detail)) from exc
    raise RuntimeError("cron-job.org API %s %s -> HTTP 429 after retries" % (method, path))


def _load_tasks(path: Path, api_mode: bool) -> list[dict]:
    if not api_mode:
        return json.loads(path.read_text(encoding="utf-8"))["tasks"]
    tok = github_token() if github_token else ""
    if not tok:
        raise RuntimeError("GitHub token missing for cloud tasks read")
    url = "%s/repos/%s/contents/backend/config/tasks.json" % (GITHUB_API, DEFAULT_REPO)
    req = urllib.request.Request(url, headers=gh_headers(tok))
    with no_redirect_opener().open(req, timeout=25) as resp:
        data = json.load(resp)
    return json.loads(base64.b64decode(data["content"]))["tasks"]


def _redact(plan: dict) -> dict:
    """输出脱敏：绝不打印 PAT / API key。"""
    safe = json.loads(json.dumps(plan))
    for group in ("create", "update"):
        for item in safe.get(group, []):
            hdrs = (item.get("job", {}).get("extendedData", {}).get("headers") or {})
            if "Authorization" in hdrs:
                hdrs["Authorization"] = "Bearer ***"
    return safe


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真的调用 API；默认只 dry-run")
    ap.add_argument("--json", action="store_true", help="输出 JSON（CI 使用）")
    ap.add_argument("--cloud-tasks", action="store_true", help="从 GitHub API 读 tasks.json")
    ap.add_argument("--tasks-path", default=str(TASKS_PATH))
    a = ap.parse_args(argv)

    api_key = os.environ.get("CRONJOB_API_KEY", "").strip()
    pat = os.environ.get("DISPATCH_PAT", "").strip() or (github_token() if github_token else "")
    if not pat:
        print("ERROR: 缺 DISPATCH_PAT（支持 fine-grained PAT 或带 repo/workflow 权限的 GitHub OAuth 会话；需本仓库 Actions 访问）", file=sys.stderr)
        return 2
    tasks = _load_tasks(Path(a.tasks_path), a.cloud_tasks)
    if a.apply and not api_key:
        print("ERROR: --apply 需要 CRONJOB_API_KEY", file=sys.stderr)
        return 2

    if a.apply:
        # 写前预检：无效凭据绝不能 PATCH 到全部 job，把原本可用的旧请求头覆盖坏。
        try:
            validate_dispatch_credential(pat)
        except RuntimeError as exc:
            print("ERROR: %s" % exc, file=sys.stderr)
            return 3

    existing = _api("GET", "/jobs", api_key).get("jobs", []) if a.apply else []
    plan = build_all_plan(tasks, existing, pat)
    result = {"mode": "apply" if a.apply else "dry-run",
              "dispatch_url": DISPATCH_URL, "refresh_dispatch_url": REFRESH_DISPATCH_URL,
              "plan": _redact(plan), "applied": []}

    if a.apply:
        for idx, item in enumerate(plan["create"]):
            job = item["job"]
            # 官方新建限流 1 次/秒：连续建 5 槽必须拉开，避免撞 429（实测会撞）
            if idx:
                time.sleep(1.2)
            r = _api("PUT", "/jobs", api_key, {"job": job})
            result["applied"].append({"action": "create", "slot": item["slot"], "jobId": r.get("jobId")})
        for item in plan["update"]:
            _api("PATCH", "/jobs/%s" % item["jobId"], api_key, {"job": item["job"]})
            result["applied"].append({"action": "update", "slot": item["slot"], "jobId": item["jobId"]})
        for item in plan["delete"]:
            _api("DELETE", "/jobs/%s" % item["jobId"], api_key)
            result["applied"].append({"action": "delete", "title": item["title"], "jobId": item["jobId"]})

    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("[cron-sync] mode=%s desired=%d create=%d update=%d delete=%d"
              % (result["mode"], len(plan["desired_slots"]), len(plan["create"]),
                 len(plan["update"]), len(plan["delete"])))
        print("[cron-sync]   notify=%d refresh=%d (refresh 负责真正抓数重建，A104)"
              % (len(plan["notify"]["desired_slots"]), len(plan["refresh"]["desired_slots"])))
        for item in plan["create"]:
            print("  + 新建 %s @ %02d:%02d CST" % (item["job"]["title"], *item["slot"]))
        for item in plan["update"]:
            print("  ~ 更新 %s (jobId=%s)" % (item["job"]["title"], item["jobId"]))
        for item in plan["delete"]:
            print("  - 删除 %s (jobId=%s)" % (item["title"], item["jobId"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
