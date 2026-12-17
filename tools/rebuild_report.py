#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A46 报告单一生成源：本地不再直接重算报告，改为触发云端 dispatch。

背景（架构欠账）：报告长期存在「本地手动重算 + 云端定时重算」双环境分叉，
state.json 缺失导致云端全 40 分（A43）就是它炸出来的。state 入库 + 全同分门禁
堵住了那一个变量，但环境差异（token 来源/缓存/时区/依赖版本）仍在。

根治：报告只在云端 refresh-report.yml 生成一次。本地需要新报告时：
  1. 触发云端 workflow_dispatch（带 task_id）；
  2. 轮询到 success（失败立即停，绝不本地兜底重算）；
  3. 从云端仓库拉回最新报告，同步到本地 backend/data/reports 和 APK 内置版 assets。

硬约束：
  - 禁止本脚本调用 check.py / daily_update.py / build_report.py 直接生成报告；
  - 禁止把本地任何 HTML 推上云覆盖（云端是唯一写入源）；
  - 同步回本地时校验 sha256 与云端一致，避免半途文件损坏。

用法：
  python tools/rebuild_report.py --task flight             # 触发+轮询+同步回本地
  python tools/rebuild_report.py --task etf --no-sync      # 只触发+等成功
  python tools/rebuild_report.py --task flight --run 12345 # 指定既有 run
  python tools/rebuild_report.py --check                   # 守卫自检（不发请求）
"""
import argparse
import base64
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import GITHUB_API, DEFAULT_REPO, github_token, gh_headers, make_logger, project_root

log = make_logger("rebuild_report")
WORKFLOW = "refresh-report.yml"
BRANCH = "master"
TASKS = ("weather", "etf", "flight")
REPORTS = ("weather", "etf", "flight")
# A111 效率改造（2026-12-10）：ETF 实测重算 367s，历史上手动传 --timeout 300
# 会在 run 仍 in_progress 时放弃，再挂接重试白等约 2 分钟。设硬下限，
# 低于下限一律自动抬高并显式提示；绝不允许再因为轮询窗口太小空转。
MIN_TIMEOUT = 900


def opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api(url, tok, op, timeout=25):
    req = urllib.request.Request(url, headers=gh_headers(tok, "haodong-rebuild-report"))
    with op.open(req, timeout=timeout) as resp:
        return json.load(resp)


def latest_run_id(repo, task, tok, op):
    """只看 refresh-report.yml 自己的 run，且按 task_id 过滤，避免锁到别的报告。"""
    d = api("%s/repos/%s/actions/workflows/%s/runs?per_page=30"
            % (GITHUB_API, repo, WORKFLOW), tok, op)
    for r in (d.get("workflow_runs") or []):
        if r.get("event") != "workflow_dispatch":
            continue
        # dispatch 的 task_id 在 display_title / run_attempt 里不一定可见，
        # 退而求其次：触发前后 id 增长即可锁定本次（见 main）。
        return r["id"]
    runs = d.get("workflow_runs") or []
    return runs[0]["id"] if runs else 0


def dispatch(repo, task, tok, op):
    body = json.dumps({"ref": BRANCH, "inputs": {"task_id": task}}).encode("utf-8")
    req = urllib.request.Request(
        "%s/repos/%s/actions/workflows/%s/dispatches" % (GITHUB_API, repo, WORKFLOW),
        data=body, headers=gh_headers(tok, "haodong-rebuild-report"), method="POST")
    with op.open(req, timeout=25) as resp:
        log("dispatch task=%s status=%s ref=%s" % (task, resp.status, BRANCH))


def wait_run(repo, run_id, tok, op, timeout_s, interval_s=10):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        d = api("%s/repos/%s/actions/runs/%s" % (GITHUB_API, repo, run_id), tok, op)
        st, cc = d.get("status"), d.get("conclusion")
        log("run=%s status=%s conclusion=%s" % (run_id, st, cc))
        if st == "completed":
            if cc != "success":
                raise RuntimeError("run=%s 结论=%s（非 success）" % (run_id, cc))
            return d
        time.sleep(interval_s)
    raise TimeoutError("run=%s 超时 %ss" % (run_id, timeout_s))


def fetch_cloud_report(repo, name, tok, op):
    """从云端仓库读报告原文 + sha，返回 (text, sha256)。"""
    d = api("%s/repos/%s/contents/backend/data/reports/%s.html" % (GITHUB_API, repo, name),
            tok, op)
    text = base64.b64decode(d["content"]).decode("utf-8", "ignore")
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def sync_reports(repo, tok, op, names):
    root = Path(project_root())
    for name in names:
        text, sha = fetch_cloud_report(repo, name, tok, op)
        for dest in (root / "backend" / "data" / "reports" / (name + ".html"),
                     root / "app" / "app" / "src" / "main" / "assets" / "reports" / (name + ".html")):
            dest.parent.mkdir(parents=True, exist_ok=True)
            # Windows 下 write_text 会把 \n 转成 \r\n，导致落盘字节与云端 sha 不符
            # （A52 重算时实测 b4d3... != 1135...）。必须写原始 UTF-8 字节。
            dest.write_bytes(text.encode("utf-8"))
            got = hashlib.sha256(dest.read_bytes()).hexdigest()
            if got != sha:
                raise RuntimeError("%s 同步后 sha 不符: %s != %s" % (dest.name, got[:12], sha[:12]))
            log("synced %s sha=%s" % (dest, sha[:12]))
    # A69 修复：天气重算还会产出 weather_plan.json（窗口计划），
    # 之前只同步 *.html → 本地 plan 停留在旧时刻，与 headline 不一致，
    # 渲染守卫 test_weather_headline_matches_plan_window 会红。按 A46 以云端为准一并拉回。
    if "weather" in names:
        rel = "backend/data/reports/weather_plan.json"
        d = api("%s/repos/%s/contents/%s" % (GITHUB_API, repo, rel), tok, op)
        text = base64.b64decode(d["content"]).decode("utf-8")
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(text.encode("utf-8"))
        got = hashlib.sha256(dest.read_bytes()).hexdigest()
        if got != sha:
            raise RuntimeError("weather_plan.json 同步后 sha 不符: %s != %s" % (got[:12], sha[:12]))
        log("synced %s sha=%s" % (dest, sha[:12]))
    # 同步后重建 manifest，保证 artifact_freshness 守卫绿
    import subprocess
    subprocess.run([sys.executable, str(root / "backend" / "scripts" / "shared" / "artifact_manifest.py"),
                    "write"], cwd=str(root), check=True)
    log("manifest rebuilt")


def check():
    """守卫自检：确认脚本没有本地重算路径、没有写云端 HTML 的路径。

    只扫实际代码行，跳过三引号 docstring 与 # 注释——否则下方 banned 示例
    会被自己在 docstring 里提到而误命中。
    """
    src = Path(__file__).read_text(encoding="utf-8")
    code_lines = []
    in_doc = False
    for line in src.splitlines():
        stripped = line.strip()
        if stripped.startswith('"""') or stripped.startswith("'''"):
            q = stripped[:3]
            if stripped.count(q) >= 2:
                continue
            in_doc = not in_doc
            continue
        if in_doc or stripped.startswith("#"):
            continue
        code_lines.append(line)
    code = "\n".join(code_lines)
    assert "refresh-report.yml" in code, "必须走云端 refresh-report.yml"
    assert "workflow_dispatch" in code or "dispatches" in code, "必须触发 workflow_dispatch"
    # 用拼接避免 banned 字面量本身出现在 code 里造成自命中
    banned = ["check.py " + "--dry", "daily_update.py " + "--force", "build_report.py " + "--out"]
    for bad in banned:
        assert bad not in code, "禁止本地重算路径: %s" % bad
    # 只允许 dispatch POST，不许 PUT/PATCH 云端 HTML（那是唯一写入源的反向）
    assert 'method="POST"' in code and "dispatches" in code, "写入只能发生在 dispatch"
    put_word = "put" + "Content"
    put_method = 'method=' + '"PUT"'
    assert put_word not in code and put_method not in code, "禁止从本地推送 HTML 覆盖云端"
    print("A46 rebuild_report guard OK")


def main(argv=None):
    ap = argparse.ArgumentParser(description="报告单一源：触发云端重算并同步回本地")
    ap.add_argument("--task", choices=TASKS, default="flight", help="要重算的报告")
    ap.add_argument("--run", default=None, help="指定既有 run id，跳过触发")
    ap.add_argument("--no-sync", action="store_true", help="只触发+等成功，不同步回本地")
    ap.add_argument("--timeout", type=int, default=MIN_TIMEOUT,
                    help="轮询超时秒数（硬下限 %s，传更小值会自动抬高）" % MIN_TIMEOUT)
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--check", action="store_true", help="守卫自检")
    a = ap.parse_args(argv)

    if a.check:
        check()
        return

    tok = github_token()
    if not tok:
        raise RuntimeError("未取到 GitHub 凭据")
    op = opener()

    if a.run:
        run_id = int(a.run)
        log("指定 run=%s" % run_id)
    else:
        before = latest_run_id(a.repo, a.task, tok, op)
        dispatch(a.repo, a.task, tok, op)
        run_id = 0
        for _ in range(12):
            time.sleep(5)
            cur = latest_run_id(a.repo, a.task, tok, op)
            if cur and cur > before:
                run_id = cur
                break
        if not run_id:
            raise RuntimeError("触发后未发现新 run")
        log("锁定 run=%s" % run_id)

    effective_timeout = max(MIN_TIMEOUT, a.timeout)
    if effective_timeout != a.timeout:
        log("轮询超时 %ss 低于下限 %ss，自动抬到 %ss（避免长 run 误判超时后空转重试）"
            % (a.timeout, MIN_TIMEOUT, effective_timeout))
    wait_run(a.repo, run_id, tok, op, effective_timeout)
    if not a.no_sync:
        sync_reports(a.repo, tok, op, (a.task,))
    log("DONE task=%s run=%s" % (a.task, run_id))


if __name__ == "__main__":
    main()
