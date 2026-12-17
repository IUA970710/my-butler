#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CI 一条龙：触发构建 → 轮询到完成 → 下载 APK → 校验。

替代 2026-11-28 反复手写的 /tmp/dispatch_ci.py + poll_ci.py + fetch_apk.py --run。

用法：
  python tools/ci_build.py                       # 触发 master 构建，等成功，下载 APK
  python tools/ci_build.py --run 46141221339     # 指定 run（跳过触发，直接轮询+下载）
  python tools/ci_build.py --no-fetch            # 只触发+轮询，不下载
  python tools/ci_build.py --timeout 600         # 自定义轮询超时

设计：
  - 触发前后对比 run id，锁定「这次」的 run，不会误取历史构建；
  - 轮询间隔 15s、超时 900s，success 才下载，失败立即退出；
  - 下载复用 fetch_apk.py（8 段并发 + zip/dex 校验 + 自动备份）；
  - 显式禁用系统代理（本地 502 代理历史踩坑），token 走 git credential 不落盘。
"""
import argparse
import json
import sys
import time
import urllib.request

from _common import GITHUB_API, DEFAULT_REPO, github_token, gh_headers, make_logger

log = make_logger("ci_build")
WORKFLOW = "build-apk.yml"
BRANCH = "master"


def opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api_get(url, tok, op, timeout=20):
    req = urllib.request.Request(url, headers=gh_headers(tok, "haodong-ci-build"))
    with op.open(req, timeout=timeout) as resp:
        return json.load(resp)


def latest_run_id(repo, tok, op):
    """只看 build-apk.yml 自己的 run，避免锁到 refresh-report 等定时工作流。

    独立审查阻塞项（2026-11-28）：原用 /actions/runs 返回全部 6 个工作流，
    refresh-report 有 4 条 cron，触发窗口内极易排在首位导致锁错 run。
    """
    d = api_get("%s/repos/%s/actions/workflows/%s/runs?per_page=5"
                % (GITHUB_API, repo, WORKFLOW), tok, op)
    runs = d.get("workflow_runs") or []
    return runs[0]["id"] if runs else 0


def dispatch(repo, tok, op):
    body = json.dumps({"ref": BRANCH}).encode("utf-8")
    req = urllib.request.Request(
        "%s/repos/%s/actions/workflows/%s/dispatches" % (GITHUB_API, repo, WORKFLOW),
        data=body, headers=gh_headers(tok, "haodong-ci-build"), method="POST")
    with op.open(req, timeout=20) as resp:
        log("dispatch status=%s ref=%s" % (resp.status, BRANCH))


def wait_run(repo, run_id, tok, op, timeout_s, interval_s=15):
    deadline = time.time() + timeout_s
    ticks = 0
    while time.time() < deadline:
        d = api_get("%s/repos/%s/actions/runs/%s" % (GITHUB_API, repo, run_id), tok, op)
        st, cc = d.get("status"), d.get("conclusion")
        log("[%d] status=%s conclusion=%s" % (ticks, st, cc))
        if st == "completed":
            if cc != "success":
                raise RuntimeError("run=%s 结论=%s（非 success）" % (run_id, cc))
            log("run=%s success head=%s" % (run_id, d.get("head_sha", "")[:8]))
            return d
        ticks += 1
        time.sleep(interval_s)
    raise TimeoutError("run=%s 轮询超过 %ss 未完成" % (run_id, timeout_s))


def assert_version_bump(allow_rebuild: bool = False) -> dict:
    """触发构建前的硬前置：版本号必须真的递增，否则只会重打旧包。

    2026-11-30 事故：连跑 3 次 CI 都 success，但 versionCode 没升，
    用户手机收不到更新，白等 20 分钟。CI success ≠ 发布新版本（A68）。
    """
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    gradle = (root / "app/app/build.gradle.kts").read_text(encoding="utf-8")
    m = re.search(r"versionCode\s*=\s*(\d+)", gradle)
    if not m:
        raise RuntimeError("build.gradle.kts 找不到 versionCode")
    local = int(m.group(1))

    cloud = None
    try:
        import cloud_read
        cloud = int(cloud_read.read_json("backend/data/app_update.json")["versionCode"])
    except Exception as e:
        log("云端版本号读取失败（%s），降级用本地 manifest 比对" % str(e)[:100])
        try:
            cloud = int(json.loads((root / "backend/data/app_update.json").read_text(
                encoding="utf-8"))["versionCode"])
        except Exception:
            cloud = None

    result = {"local": local, "cloud": cloud, "will_bump": cloud is None or local > cloud}
    if not result["will_bump"] and not allow_rebuild:
        raise RuntimeError(
            "版本号未递增（本地=%d，云端=%d）：触发构建只会重打旧包，用户收不到更新。"
            "先改 build.gradle.kts 的 versionCode/versionName；确需重打同版本请加 --allow-rebuild。"
            % (local, cloud)
        )
    if not result["will_bump"]:
        log("警告：--allow-rebuild 已指定，将重打 v%d（用户不会收到新版本）" % local)
    else:
        log("版本号前置通过：local %d > cloud %s，本次会产出新版本" % (local, cloud))
    return result


def assert_cloud_config_intact() -> dict:
    """触发构建前的第二道前置：云端 tasks.json 工程字段必须与本地权威版一致。

    A58 同类事故曾让 CI 红灯（APP 同步写坏云端配置）；事后才发现。
    现在前置拦截：配置坏了根本不触发构建，省一次 5 分钟无效 CI。
    """
    import check_cloud_tasks as cct

    local = json.loads(cct.LOCAL.read_text(encoding="utf-8"))
    try:
        import cloud_read
        cloud = cloud_read.read_json(cct.TASKS_REL)
    except Exception as e:
        raise RuntimeError("云端 tasks.json 读取失败（不许当成一致）: %s" % str(e)[:160])
    problems = cct.check(local, cloud)
    if problems:
        raise RuntimeError(
            "云端配置与本地权威版有 %d 处实质差异：%s\n"
            "→ 先把本地权威版推上云，再触发构建。" % (len(problems), "; ".join(problems[:5]))
        )
    log("云端配置前置通过：%d 个任务，工程字段完整" % len(local.get("tasks", [])))
    return {"tasks": len(local.get("tasks", [])), "problems": 0}


def assert_local_cloud_synced():
    """第三道前置：本地关键文件必须已推云端（A137 漏推根治）。

    不再靠出包前人肉比对守卫/字体文件——preflight_cloud_sync.py 读同步台账，
    本地改了没推直接拦截，省一次 5 分钟无效 CI。
    """
    import preflight_cloud_sync
    preflight_cloud_sync.main([])


def sync_manifest_baseline():
    """出包前自动读回云端清单作为本地基线（v61/v63 陈旧副本坑根治）。

    云端 app_update.json 是"已发布版本"唯一权威；本地陈旧副本不再被手改使用。
    --check 模式只核对，版本递增断言仍会用云端真实值。
    """
    import sync_manifest
    rc = sync_manifest.main(["--check"])
    if rc != 0:
        raise RuntimeError("本地清单与云端不一致，先运行 python tools/sync_manifest.py 读回基线")
    log("清单基线前置通过：本地==云端")


def main(argv=None):
    ap = argparse.ArgumentParser(description="CI 一条龙：触发→轮询→下载→校验")
    ap.add_argument("--run", default=None, help="指定 run id，跳过触发")
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--no-fetch", action="store_true", help="只触发+轮询，不下载 APK")
    ap.add_argument("--timeout", type=int, default=900, help="轮询超时秒数，默认 900")
    ap.add_argument("--allow-rebuild", action="store_true",
                    help="允许重打同版本（默认禁止，防止构建 success 但用户收不到更新）")
    a = ap.parse_args(argv)

    if not a.run:
        # 前置 -1（2026-12-09）：本地 CI 预检——用 CI 同款 env 跑静态门禁 + 关键守卫，
        # 拦住「本地有包故假绿 / PYTHONPATH 相对 / GH_TOKEN 未注入」这类自伤红。
        # 失败直接退出，不白耗一次 6 分钟云端构建。
        import preflight_ci
        if preflight_ci.main([]) != 0:
            raise RuntimeError("本地预检未过，先修再触发 CI")
        assert_local_cloud_synced()   # 前置0：本地改动必须已推云端
        sync_manifest_baseline()      # 前置0.5：本地清单==云端基线
        assert_version_bump(a.allow_rebuild)
        assert_cloud_config_intact()

    tok = github_token()
    if not tok:
        raise RuntimeError("未取到 GitHub 凭据（git credential fill 为空）")
    op = opener()

    if a.run:
        run_id = int(a.run)
        log("指定 run=%s，跳过触发" % run_id)
    else:
        before = latest_run_id(a.repo, tok, op)
        dispatch(a.repo, tok, op)
        run_id = 0
        for _ in range(12):  # 触发后最多等 60s 让新 run 出现
            time.sleep(5)
            cur = latest_run_id(a.repo, tok, op)
            if cur and cur > before:
                run_id = cur
                break
        if not run_id:
            raise RuntimeError("触发后未发现新 run（id 未增长）")
        log("锁定本次 run=%s（触发前最新=%s）" % (run_id, before))

    wait_run(a.repo, run_id, tok, op, a.timeout)

    if a.no_fetch:
        log("no-fetch：未下载 APK")
        return 0

    import fetch_apk  # 复用已验证的 8 段并发下载 + 结构校验
    fetch_apk.main(["--run", str(run_id), "--repo", a.repo])
    log("APK 已下载校验；下一步 publish_gitee.py → verify_release.py")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log("FAIL: %s" % e)
        sys.exit(1)
