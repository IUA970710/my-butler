# -*- coding: utf-8 -*-
"""修 A 不得破坏 B：跨功能回归矩阵（单一登记处，工具与守卫共用）。

改一处共享模块会同时影响多个用户能力；这里把共享消费者显式登记为回归矩阵。
  * select_for_files(files)：按改动文件选出所有受影响能力的守卫（宁多勿漏）。
  * run_guard_files(files)：真实子进程运行 pytest，任一红即返回非零。
  * commit 时 test_cross_feature_regression_guard.py 强制跑全矩阵；release 的完整预检再跑全量守卫。
新增共享模块/消费者时在对应能力 guards 中登记验收；删除守卫须走用户红线，不允许改矩阵逃避。
"""
from __future__ import print_function
import argparse, fnmatch, json, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "backend" / "tests"
MATRIX = [
    {"id": "report_refresh_readback", "capability": "机票强抓完成→云端新报告真正上屏（A95/A271/A356）",
     "triggers": ["app/app/src/main/java/com/example/butler/data/GitHubApi.kt", "app/app/src/main/java/com/example/butler/data/CloudData.kt", "app/app/src/main/java/com/example/butler/data/ReportRefresh.kt", "backend/scripts/rebuild/flight/**", ".github/workflows/refresh-report.yml"],
     "guards": ["test_flight_refresh_latency_guard.py", "test_report_refresh_guard.py", "test_report_cache_freshness_guard.py", "test_flight_force_refresh_guard.py"]},
    {"id": "notification_isolated", "capability": "云端通知正常送达且不被报告拉取/本地存储改动拖垮（A358早探针增量/原直投与重试兜底/轮询合并）",
     "triggers": ["app/app/src/main/java/com/example/butler/data/GitHubApi.kt", "app/app/src/main/java/com/example/butler/data/CloudData.kt", "app/app/src/main/java/com/example/butler/data/LocalNoticeStore.kt", "app/app/src/main/java/com/example/butler/**/*Notice*", "app/app/src/main/java/com/example/butler/notify/**"],
     "guards": ["test_notification_speed_coalescing_guard.py", "test_notification_regression_guard.py", "test_notification_delivery_timeliness_guard.py", "test_notification_timeliness_contract_guard.py", "test_cloud_notification_independence_guard.py"]},
    {"id": "flight_truth_and_resilience", "capability": "机票只留直飞/经停、候选真票价精查、官网失败可见且兜底不洗白",
     "triggers": ["backend/scripts/rebuild/flight/sources/flightlist.py", "backend/scripts/rebuild/flight/sources/*.py", "backend/scripts/rebuild/flight/check.py", "backend/scripts/rebuild/flight/config*.json"],
     "guards": ["test_flight_refresh_latency_guard.py", "test_flightlist_verify_guard.py", "test_flight_channel_resilience_guard.py"]},
    {"id": "main_ui_responsiveness", "capability": "主线程不阻塞、下拉/手势与刷新体验不回退",
     "triggers": ["app/app/src/main/java/com/example/butler/MainActivity.kt", "app/app/src/main/java/com/example/butler/ui/**", "app/app/src/main/java/com/example/butler/**/*Gesture*"],
     "guards": ["test_main_thread_blocking_guard.py", "test_gesture_module_guard.py", "test_no_delay_and_gesture_consistency_guard.py", "test_pull_to_refresh_guard.py"]},
    {"id": "data_and_finance_integrity", "capability": "云端任务保存/读取不丢不覆盖、原子推送与自动记账既有能力不回退",
     "triggers": ["app/app/src/main/java/com/example/butler/data/CloudTask*.kt", "app/app/src/main/java/com/example/butler/**/*AutoBook*", "app/app/src/main/java/com/example/butler/**/*AutoBook*/*", "tools/git_atomic_push.py", "tools/cloud*"],
     "guards": ["test_cloud_task_save_guard.py", "test_cloud_read_and_task_integrity_guard.py", "test_autobook_guard.py", "test_atomic_push_cloud_drift_guard.py", "test_p1_finance_guard.py"]},
]

def norm(p):
    return str(p).replace("\\", "/").lstrip("./")

def select_for_files(files):
    """受影响能力取并集；未知/共享文件宁可命中更多守卫，绝不靠文件后缀猜安全性。"""
    changed = [norm(f) for f in files or []]
    out = []
    for e in MATRIX:
        if any(fnmatch.fnmatch(f, pat) for f in changed for pat in e["triggers"]):
            out.append(e)
    return out

def run_guard_files(files, timeout=240):
    """真实跑指定守卫文件；报告完整 stdout/stderr 由调用方决定是否精简。"""
    cmd = [sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider"] + [str(f) for f in files]
    env = os.environ.copy()
    # 门禁/IDE/人工直接运行都找到同一个 backend 包与本地共享桩；不依赖调用者刚好配过环境。
    py_paths = [str(ROOT / "backend" / "src")] + [x for x in env.get("PYTHONPATH", "").split(os.pathsep) if x]
    env["PYTHONPATH"] = os.pathsep.join(py_paths)
    env["PYTHONUTF8"] = "1"
    shared = ROOT / "backend" / "scripts" / "shared"
    if shared.is_dir():
        env["WB_SHARED"] = str(shared)
    p = subprocess.run(cmd, cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    return p.returncode, p.stdout.decode("utf-8", "replace")

def run_matrix(entries=None):
    """全矩阵去重后一次运行；缺文件也必须红（不能静默少跑一条 B 能力）。"""
    names = []
    for e in (entries if entries is not None else MATRIX):
        for g in e["guards"]:
            p = TESTS / g
            if not p.is_file():
                return 2, "GUARD-MISSING %s :: %s" % (e["id"], p)
            if str(p) not in names:
                names.append(str(p))
    if not names:
        return 2, "EMPTY-REGRESSION-MATRIX"
    return run_guard_files(names)

def main(argv=None):
    ap = argparse.ArgumentParser(description="修A不得破坏B 跨功能回归矩阵")
    ap.add_argument("--files", nargs="*", default=None, help="按改动文件选受影响能力")
    ap.add_argument("--run", action="store_true", help="真实运行选中的守卫")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    entries = select_for_files(a.files) if a.files is not None else list(MATRIX)
    if a.json:
        print(json.dumps({"entries": [e["id"] for e in entries], "guards": sorted({g for e in entries for g in e["guards"]})}, ensure_ascii=False))
    else:
        print("受影响能力: " + (", ".join(e["id"] for e in entries) or "（无登记命中；共享模块请在矩阵补登记）"))
    if a.run:
        rc, out = run_matrix(entries)
        print(out[-2500:])
        return rc
    return 0

if __name__ == "__main__":
    sys.exit(main())
