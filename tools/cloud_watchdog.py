#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A77 云端 watchdog：核对每个任务最后成功时间，输出超期需补跑的任务。

背景（2026-12-01 23:30 夜间机票整槽漏跑）：GitHub cron 会直接丢弃某次调度，
--sweep 只能在"下一次触发存在"时兜底；若整晚无任何触发，仍会断更。
本脚本由独立 workflow 每 2 小时跑一次，读云端真实的 runs/{task}.jsonl
最后成功时间，按 cron 间隔 + grace 判断是否超期，输出 JSON 供 workflow dispatch。

防空转铁律（A75 教训）：
  - 只读云端真实执行记录（runs jsonl），不读本机路径、不猜；
  - 只输出"确实超期"的任务，正常任务是空列表、零 dispatch；
  - 每个任务按 cron 间隔判断，不用固定阈值（ETF 日频/机票 3 次/天气 2 次各异）；
  - 不写 tasks.json、不碰 APP 编辑链路（A78）。

用法：
  python tools/cloud_watchdog.py            # 从 GitHub API 读，输出 JSON
  python tools/cloud_watchdog.py --local    # 从本地 data/ 读（CI checkout 后）
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# CI checkout 后本地路径：backend/data/runs/*.jsonl
LOCAL_DATA = Path(__file__).resolve().parents[1] / "backend" / "data"

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from _common import github_token, gh_headers, GITHUB_API, DEFAULT_REPO, no_redirect_opener
except ImportError:  # 本地单测可能只拷了本文件
    github_token = None

from croniter import croniter

# 各任务允许的最大"距上次成功"时间 = cron 间隔 × 倍数 + grace(分钟)。
# 倍数 1.5：日频任务 36h、机票 3/日约 12h——留足 GitHub cron 延迟(≤80min)余量，
# 又不至于漏跑 1 天以上才报警。
LATENCY_FACTOR = 1.5
GRACE_MIN = 120

# A104：runs/{task}.jsonl 只证明"通知任务跑过"，不证明"数据真的重建了"。
# 2026-12-02 ETF 通知准点但数据停在 11-30——refresh-report.yml 槽被 GitHub cron
# 整槽丢掉，watchdog 却因为 etf_daily run 成功而全绿。这里补第二道：直接读报告戳。
# 阈值按各报告真实重建频率留足余量（ETF/天气日频、机票 3 次/日）。
REPORT_FRESHNESS = {
    "etf": ("etf.html", 30.0),
    "weather": ("weather.html", 30.0),
    "flight": ("flight.html", 16.0),
}
STAMP_RE = re.compile(r"更新时间[：:]\s*(20\d\d-\d\d-\d\d\s+\d\d:\d\d)")
CST = timezone(timedelta(hours=8))

# A115（2026-12-04）：cron-job.org 准点通道健康巡检。
# 免费服务连续失败 25 次会**静默自动禁用** job；PAT 过期也会让 dispatch 返回 401
# （JobStatus=4）。这些失效 GitHub 侧 runs 照常、watchdog 原本全绿，用户要等到
# 漏通知才发现。这里每 2h 直接读真实 job 状态，异常写 APP 通知（A71 不发邮件）。
CRONJOB_API = "https://api.cron-job.org"
CRONJOB_STATUS_FAILED_MIN = 2   # JobStatus: 0 未知/1 OK/>=2 各类失败（官方 Data Types）


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _api_read(path: str) -> bytes:
    tok = github_token()
    if not tok:
        raise RuntimeError("github token missing")
    url = f"{GITHUB_API}/repos/{DEFAULT_REPO}/contents/" + urllib.parse.quote(path, safe="/")
    req = urllib.request.Request(url, headers=gh_headers(tok))
    with no_redirect_opener().open(req, timeout=25) as r:
        d = json.load(r)
    return base64.b64decode(d["content"])


def _read_jsonl(path: str, local: bool) -> list[dict]:
    if local:
        p = LOCAL_DATA / path  # path 形如 runs/{tid}.jsonl，保留子目录
        if not p.exists():
            return []
        lines = p.read_text(encoding="utf-8").splitlines()
    else:
        lines = _api_read("backend/data/" + path).decode("utf-8", "ignore").splitlines()
    out = []
    for ln in lines:
        if not ln.strip():
            continue
        try:
            out.append(json.loads(ln))
        except (ValueError, TypeError):
            continue
    return out


def _load_tasks(local: bool) -> list[dict]:
    if local:
        p = LOCAL_DATA.parent / "config" / "tasks.json"
        return json.loads(p.read_text(encoding="utf-8"))["tasks"]
    return json.loads(_api_read("backend/config/tasks.json"))["tasks"]


def _last_success(rows: list[dict]) -> datetime | None:
    for r in reversed(rows):
        if r.get("status") != "ok":
            continue
        ts = r.get("finished_at") or r.get("started_at")
        if ts:
            try:
                return _parse(ts)
            except ValueError:
                continue
    return None


def _max_age_hours(cron: str, now: datetime) -> float:
    """用 cron 相邻两次间隔推算允许最大滞后小时数。"""
    try:
        itr = croniter(cron, now)
        nxt = itr.get_next(datetime)
        nxt2 = itr.get_next(datetime)
        interval_h = (nxt2 - nxt).total_seconds() / 3600.0
    except (ValueError, KeyError):
        interval_h = 24.0  # 解析失败按日频保守处理
    return max(0.5, interval_h * LATENCY_FACTOR) + GRACE_MIN / 60.0


def _report_stamp(kind: str, local: bool) -> datetime | None:
    """读报告顶部「更新时间：YYYY-MM-DD HH:MM」戳（CST）；没有/读失败返回 None。"""
    name = REPORT_FRESHNESS[kind][0]
    try:
        if local:
            p = LOCAL_DATA / "reports" / name
            if not p.exists():
                return None
            text = p.read_text(encoding="utf-8", errors="replace")
        else:
            text = _api_read("backend/data/reports/" + name).decode("utf-8", "replace")
        m = STAMP_RE.search(text)
        if not m:
            return None
        return datetime.strptime(m.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=CST)
    except Exception:
        return None


def _stale_reports(now: datetime, tasks: list[dict], local: bool = False) -> list[dict]:
    """按 tags 自动纳入报告新鲜度核对：新增带 etf/weather/flight tag 的任务自动覆盖。"""
    active = set()
    for t in tasks:
        if t.get("enabled", True):
            for tag in REPORT_FRESHNESS:
                if tag in (t.get("tags") or []):
                    active.add(tag)
    # 天气 20:00 第二轮整页刷新在 tasks.json 无对应任务，但天气任务存在即需核对。
    if "weather_daily" in {t.get("id") for t in tasks if t.get("enabled", True)}:
        active.add("weather")
    out = []
    for kind in sorted(active):
        name, limit_h = REPORT_FRESHNESS[kind]
        stamp = _report_stamp(kind, local)
        if stamp is None:
            out.append({"kind": kind, "report": name, "reason": "no_stamp", "limit_h": limit_h})
            continue
        age_h = (now - stamp).total_seconds() / 3600.0
        if age_h > limit_h:
            out.append({"kind": kind, "report": name, "stamp": stamp.isoformat(),
                        "age_h": round(age_h, 2), "limit_h": limit_h})
    return out


def _cronjob_title_slot(task: dict) -> tuple[str, int, int] | None:
    """启用且固定日频的 APP 任务 → (cron-job 标题, CST 小时, 分钟)。"""
    if not task.get("enabled", True):
        return None
    cron = str(task.get("cron") or "").split()
    if len(cron) != 5 or any(p != "*" for p in cron[2:]):
        return None
    if not cron[0].isdigit() or not cron[1].isdigit():
        return None
    hour, minute = int(cron[1]), int(cron[0])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return "butler-%02d%02d" % (hour, minute), hour, minute


def expected_cronjob_titles(tasks: list[dict]) -> list[str]:
    """从 tasks.json 启发式推导应有的 notify job 标题（与 sync_cronjobs 同口径）。"""
    return sorted({info[0] for t in tasks if (info := _cronjob_title_slot(t)) is not None})


def cronjob_recovery_plan(tasks: list[dict], problems: list[dict],
                          last_success: dict[str, datetime], now: datetime) -> list[dict]:
    """cron-job 报异常时，只补最近一个已错过且尚无成功记录的槽。

    2026-12-26 事故：12:30 准点槽因坏鉴权未触发，watchdog 13:15 已确认
    last_failed，但旧逻辑只告警、due/stale 都为空 → Dispatch recovery runs
    被跳过，直到 13:29 原生兜底才补上。这里仅把“已到点 + 上次成功在该槽
    之前”的受影响任务交给既有手动补跑入口。

    幂等：补跑成功会写 runs/{tid}.jsonl，last_success 晚于该槽后返回空；
    cron-job 的 lastStatus 即使仍停在旧失败值，也不会每两小时重复补跑。
    """
    failed_titles = {str(p.get("title") or "") for p in problems if p.get("title")}
    if not failed_titles:
        return []
    now_cst = now.astimezone(CST)
    out = []
    for t in tasks:
        info = _cronjob_title_slot(t)
        if info is None:
            continue
        title, hour, minute = info
        tid = str(t.get("id") or "")
        last = last_success.get(tid)
        if title not in failed_titles or last is None:
            continue
        if last.tzinfo is None:
            last = last.replace(tzinfo=now_cst.tzinfo)
        # 最近一次应触发的 CST 日频槽；今天尚未到点则回看昨天。
        slot = now_cst.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if slot > now_cst:
            slot -= timedelta(days=1)
        if last.astimezone(CST) < slot:
            out.append({"task_id": tid, "title": title, "reason": "missed_cronjob_slot",
                        "missed_slot": slot.isoformat(),
                        "last_success": last.astimezone(CST).isoformat()})
    return out


def read_cronjobs(api_key: str, opener=None) -> list[dict]:
    """读 cron-job.org 真实 job 列表；读失败抛异常（A51 不许当健康）。"""
    if not api_key:
        raise RuntimeError("CRONJOB_API_KEY missing")
    req = urllib.request.Request(
        CRONJOB_API + "/jobs",
        headers={"Authorization": "Bearer " + api_key, "Accept": "application/json"},
    )
    fn = opener.open if opener is not None else urllib.request.urlopen
    with fn(req, timeout=25) as r:
        data = json.load(r)
    if data.get("someFailed"):
        raise RuntimeError("cron-job.org returned someFailed=true (list incomplete)")
    return data.get("jobs") or []


def check_cronjob_health(jobs: list[dict], tasks: list[dict]) -> dict:
    """核对本系统管理的 job：缺失 / 禁用 / 上次失败 → problems 非空即告警。

    只管 `butler-` 前缀的 job，不碰用户账号里其他定时任务（A101 同口径）。
    """
    expected = expected_cronjob_titles(tasks)
    by_title = {str(j.get("title") or ""): j for j in jobs
                if str(j.get("title") or "").startswith("butler-")}
    problems = []
    for title in expected:
        job = by_title.get(title)
        if job is None:
            problems.append({"title": title, "reason": "missing"})
            continue
        if not job.get("enabled", True):
            problems.append({"title": title, "reason": "disabled",
                             "jobId": job.get("jobId")})
        status = job.get("lastStatus")
        if isinstance(status, int) and status >= CRONJOB_STATUS_FAILED_MIN:
            problems.append({"title": title, "reason": "last_failed",
                             "jobId": job.get("jobId"), "lastStatus": status})
    return {"expected": expected, "managed": sorted(by_title),
            "problems": problems, "status": "error" if problems else "ok"}


def suppress_recovered_failures(health: dict, tasks: list[dict],
                                last_success: dict[str, datetime],
                                now: datetime) -> dict:
    """已由补跑/准点成功覆盖的陈旧 last_failed 不再每两小时重复告警。

    cron-job.org 的 lastStatus 只在自身下一次触发时才刷新；补跑成功后它仍
    停在 4，旧逻辑会一直写「云端定时触发器异常」，直到该槽下一次准点触发。
    missing / disabled 不受影响，仍始终告警。
    """
    if not health or not health.get("problems"):
        return health
    problems = []
    for p in health["problems"]:
        if p.get("reason") != "last_failed":
            problems.append(p)
            continue
        title = str(p.get("title") or "")
        matched = [t for t in tasks
                   if (info := _cronjob_title_slot(t)) is not None and info[0] == title]
        if not matched or any(str(t.get("id") or "") not in last_success for t in matched):
            problems.append(p)
            continue
        if cronjob_recovery_plan(matched, [p], last_success, now):
            problems.append(p)
    out = dict(health)
    out["problems"] = problems
    out["status"] = "error" if problems else "ok"
    out["suppressed_recovered_failures"] = len(health["problems"]) - len(problems)
    return out


def check(now: datetime | None = None, local: bool = False,
          reports: list[dict] | None = None,
          cronjobs: list[dict] | None = None,
          cronjob_checked: bool = False) -> dict:
    now = now or datetime.now().astimezone()
    tasks = _load_tasks(local)
    due, healthy, unknown = [], [], []
    last_ok: dict[str, datetime] = {}
    for t in tasks:
        if not t.get("enabled", True):
            continue
        tid = t.get("id", "")
        # 一次性/调试任务不纳入 watchdog（避免 smoke 等误报）
        if tid.endswith("_1630") or tid == "smoke" or "return" in tid:
            continue
        rows = _read_jsonl(f"runs/{tid}.jsonl", local)
        last = _last_success(rows)
        if last is None:
            unknown.append({"task_id": tid, "reason": "no_success_record"})
            continue
        if last.tzinfo is None:
            last = last.replace(tzinfo=now.tzinfo)
        last_ok[tid] = last
        elapsed_h = (now - last).total_seconds() / 3600.0
        limit_h = _max_age_hours(t.get("cron", "0 0 * * *"), now)
        item = {
            "task_id": tid, "cron": t.get("cron"),
            "last_success": last.isoformat(),
            "elapsed_h": round(elapsed_h, 2),
            "limit_h": round(limit_h, 2),
        }
        if elapsed_h > limit_h:
            due.append(item)
        else:
            healthy.append(item)
    # 报告新鲜度：调用方可注入（测试）；生产走云端报告实读。
    stale = reports if reports is not None else _stale_reports(now, tasks, local)
    # A115：cron-job.org 巡检结果可选注入；未注入（老守卫/本地）不改变既有 action。
    cj = None
    if cronjob_checked:
        cj = check_cronjob_health(cronjobs or [], tasks)
        recovery = cronjob_recovery_plan(tasks, cj.get("problems") or [], last_ok, now)
        cj = suppress_recovered_failures(cj, tasks, last_ok, now)
    else:
        recovery = []
    return {
        "checked_at": now.isoformat(),
        "mode": "local" if local else "api",
        "due": due, "healthy": healthy, "unknown": unknown,
        "stale_reports": stale,
        "cronjob_health": cj,
        "cronjob_recovery": recovery,
        # A115：告警与补跑是两个独立动作，不能互相吞——同时有超期任务和
        # cron-job 异常时，两个 workflow 步骤都要执行。
        "needs_alert": bool(cj and cj["problems"]),
        "action": "dispatch" if (due or stale) else "none",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true", help="从本地 backend/data 读")
    ap.add_argument("--json", action="store_true", help="只输出 JSON")
    a = ap.parse_args(argv)
    try:
        kwargs = {}
        # A115：只有配了 key 才巡检；没配不算假绿（构建/本地场景可跳过），
        # 但 CI 必配并会在 workflow 层校验 key 存在，缺 key 单独红灯。
        api_key = os.environ.get("CRONJOB_API_KEY", "").strip()
        if api_key and not a.local:
            kwargs["cronjobs"] = read_cronjobs(api_key)
            kwargs["cronjob_checked"] = True
        result = check(local=a.local, **kwargs)
    except Exception as exc:
        # 读失败绝不能当"健康"——输出 unknown 让 workflow 红灯，防假绿（A51）
        result = {"checked_at": datetime.now().astimezone().isoformat(),
                  "due": [], "healthy": [], "unknown": [{"reason": "read_error", "error": repr(exc)}],
                  "action": "error"}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["action"] != "error" else 1


if __name__ == "__main__":
    raise SystemExit(main())
