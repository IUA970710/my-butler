#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码健康哨兵：把这个项目"悄悄恶化"的指标变成每次收尾都能看到的数字。

指标（2026-11-30 固化，用户要求"防止代码持续恶化但我这边无感知"）：
  1. 测试文件 / 守卫文件 / 断言总数 / 静态文本断言数（伪装成行为测试的源码字符串断言）
  2. 巨型文件（>800 行）数量与清单
  3. 重复配置信号：版本号声明处数、cron 双写处数、通知写入实现处数
  4. CI 构建有效率（--cloud）：当天 build-apk.yml run 中真正产出新版本号的占比

静态断言的判定用 AST（不是正则猜）：assert 节点里含 `x in y` 且 y 是源码文本类变量
（src / SRC / TASKS / WF / yml / text / kt / body / content ...）或 x 是字面量字符串。
这类断言不测行为，只测源码长什么样——改一行代码就可能踩到，且可能在格式变化时误报。

用法：
  python tools/code_health.py                 # 本地指标 + 与基线对比
  python tools/code_health.py --cloud         # 追加云端 CI 有效率
  python tools/code_health.py --update-baseline  # 把当前值写为新基线（整改完成后做一次）

输出 JSON（--json）便于守卫/收尾脚本消费。
"""
from __future__ import annotations

import argparse
import ast
import json
import pathlib
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
TESTS = ROOT / "backend" / "tests"
BASELINE = ROOT / "tools" / ".code_health_baseline.json"
CST = timezone(timedelta(hours=8))
TEXT_NAMES = {
    "src", "SRC", "source", "text", "s", "yml", "yaml", "TASKS", "WF",
    "kt", "body", "content", "html", "code", "raw", "script", "cmd",
}
GIANT_LINES = 800
# A93（2026-12-01 收尾拍板）：静态文本断言占比软阈值。只告警不硬失败——
# 硬阈值会逼人删掉合法断言来达标，反而降低守卫覆盖。静态断言合法，问题在伪装成行为测试。
STATIC_RATIO_LIMIT = 0.38


def _iter_py_files():
    for p in TESTS.glob("*.py"):
        yield p


def _is_static(node: ast.AST) -> bool:
    """判断一个 assert 是否"测源码文本"而非行为。

    关键：membership 断言 `x in y` 里，**y（容器）** 才是被搜索的源码文本，
    x 只是搜索词。误把 x 当容器会把 `"foo" in real_list` 这种行为断言也算进来
    （实测会虚高到 898，正确值 513）。
    """
    if not isinstance(node, ast.Compare):
        return False
    if not any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
        return False
    container = node.comparators[0]
    if isinstance(container, ast.Name) and container.id in TEXT_NAMES:
        return True
    # 切片取源码片段：src[i_call-200:i_call] 之类
    if isinstance(container, ast.Subscript) and isinstance(container.value, ast.Name) \
            and container.value.id in TEXT_NAMES:
        return True
    return False


def scan_tests():
    files = 0
    guards = 0
    assertions = 0
    static = 0
    per_file = Counter()
    for p in _iter_py_files():
        files += 1
        if "guard" in p.name:
            guards += 1
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                assertions += 1
                if _is_static(node.test):
                    static += 1
                    per_file[p.name] += 1
    return {
        "test_files": files,
        "guard_files": guards,
        "assertions": assertions,
        "static_assertions": static,
        "static_ratio": round(static / assertions, 4) if assertions else 0.0,
        "static_top_files": per_file.most_common(8),
    }


def scan_giants():
    out = []
    for base in (ROOT / "backend", ROOT / "app"):
        for p in base.rglob("*"):
            if p.suffix not in (".py", ".kt", ".kts"):
                continue
            if "__pycache__" in p.parts or "build" in p.parts:
                continue
            try:
                n = len(p.read_text(encoding="utf-8").splitlines())
            except (UnicodeDecodeError, OSError):
                continue
            if n > GIANT_LINES:
                out.append({"path": str(p.relative_to(ROOT)).replace("\\", "/"), "lines": n})
    out.sort(key=lambda x: -x["lines"])
    return {"threshold": GIANT_LINES, "count": len(out), "files": out}


def cron_to_minutes(cron: str) -> int | None:
    """把 `m h * * *` 转成当天分钟数；不支持的表达式返回 None（不误判）。"""
    m = re.fullmatch(r"(\d{1,2})\s+(\d{1,2})\s+\*\s+\*\s+\*", cron.strip())
    if not m:
        return None
    minute, hour = int(m.group(1)), int(m.group(2))
    if minute > 59 or hour > 23:
        return None
    return hour * 60 + minute


def expected_workflow_crons(task_crons: set[str]) -> set[str]:
    """任务 cron(CST) → 应有的 workflow cron(UTC)。
    workflow 提前 60 分钟触发（--lead 60），UTC 比 CST 慢 8 小时 → 减 9 小时。
    """
    out = set()
    for cron in task_crons:
        mins = cron_to_minutes(cron)
        if mins is None:
            continue
        utc = (mins - 60 - 8 * 60) % 1440
        # cron 格式：第1字段=分钟，第2字段=小时；与 workflow 原样写法一致（不补零）
        out.add("%d %d * * *" % (utc % 60, utc // 60))
    return out


def scan_config_duplication():
    version_hits = []
    for rel in ("app/app/build.gradle.kts", "backend/data/app_update.json",
                ".github/workflows/build-apk.yml", "tools/ci_build.py"):
        p = ROOT / rel
        if p.exists():
            txt = p.read_text(encoding="utf-8", errors="replace")
            if re.search(r"versionCode|version_name|versionName", txt):
                version_hits.append(rel)
    tasks = json.loads((ROOT / "backend" / "config" / "tasks.json").read_text(encoding="utf-8"))
    task_crons = {t.get("cron") for t in tasks.get("tasks", []) if t.get("enabled")}
    wf = (ROOT / ".github" / "workflows" / "scheduled.yml").read_text(encoding="utf-8")
    wf_crons = set(re.findall(r"cron:\s*'([^']+)'", wf))
    expected = expected_workflow_crons(task_crons)
    notice_writers = []
    for base in (ROOT / "backend", ROOT / "tools", ROOT / "automation-2026-11-24-18-32-38"):
        if not base.exists():
            continue
        for p in base.rglob("*.py"):
            if "__pycache__" in p.parts:
                continue
            rel = str(p.relative_to(ROOT)).replace("\\", "/")
            # 只读工具与测试不算"写入实现"（它们提到 notices.json 是为了读/断言）
            if rel in ("tools/cloud_read.py", "tools/code_health.py") or "tests/" in rel:
                continue
            txt = p.read_text(encoding="utf-8", errors="replace")
            if "notices.json" in txt and ("json.dump" in txt or "put" in txt.lower()):
                notice_writers.append(rel)
    return {
        "version_decl_places": version_hits,
        "task_crons": sorted(task_crons),
        "workflow_crons": sorted(wf_crons),
        "expected_workflow_crons": sorted(expected),
        # 按 UTC 换算后比对；原始 CST/UTC 直接比会误报 5 条（已修）
        "cron_missing_in_workflow": sorted(expected - wf_crons),
        "cron_extra_in_workflow": sorted(wf_crons - expected),
        "notice_writer_files": sorted(set(notice_writers)),
    }


def scan_ci_cloud():
    """当天构建有效率：run 成功后 15 分钟内 app_update.json 有新提交才算有效。"""
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        import cloud_read
        runs = cloud_read.runs("build-apk.yml", 60)
    except Exception as e:
        return {"error": "%s: %s" % (type(e).__name__, str(e)[:120])}
    today = datetime.now(CST).date()
    today_runs = []
    for r in runs:
        try:
            t = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).astimezone(CST)
        except Exception:
            continue
        if t.date() == today:
            today_runs.append(r)
    try:
        commits = cloud_read._get(
            "/repos/%s/commits" % cloud_read.REPO,
            {"path": "backend/data/app_update.json", "per_page": 30},
        )
        bump_times = []
        for c in commits:
            try:
                bump_times.append(datetime.fromisoformat(
                    c["commit"]["committer"]["date"].replace("Z", "+00:00")).astimezone(CST))
            except Exception:
                pass
    except Exception:
        bump_times = []
    effective = 0
    for r in today_runs:
        if r.get("conclusion") != "success":
            continue
        try:
            done = datetime.fromisoformat(r["updated_at"].replace("Z", "+00:00")).astimezone(CST)
        except Exception:
            continue
        if any(0 <= (b - done).total_seconds() <= 900 for b in bump_times):
            effective += 1
    return {
        "date": today.isoformat(),
        "runs": len(today_runs),
        "success": sum(1 for r in today_runs if r.get("conclusion") == "success"),
        "failed": sum(1 for r in today_runs if r.get("conclusion") != "success"),
        "effective": effective,
        "effective_rate": round(effective / len(today_runs), 4) if today_runs else None,
        "method": "success 且完成后15分钟内 app_update.json 有新提交",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="衡序代码健康哨兵")
    ap.add_argument("--cloud", action="store_true", help="追加当日 CI 构建有效率（联网只读）")
    ap.add_argument("--json", action="store_true", help="仅输出 JSON")
    ap.add_argument("--update-baseline", action="store_true", help="把当前指标写为新基线")
    args = ap.parse_args(argv)

    data = {
        "measured_at": datetime.now(CST).isoformat(timespec="seconds"),
        "tests": scan_tests(),
        "giants": scan_giants(),
        "config": scan_config_duplication(),
    }
    if args.cloud:
        data["ci"] = scan_ci_cloud()

    baseline = {}
    if BASELINE.exists():
        try:
            baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
        except Exception:
            baseline = {}
    delta = {}
    for key in ("tests", "giants"):
        if key in baseline:
            delta[key] = {
                k: data[key].get(k, 0) - baseline[key].get(k, 0)
                for k in ("test_files", "guard_files", "assertions", "static_assertions", "count")
                if isinstance(data[key].get(k), (int, float)) and isinstance(baseline[key].get(k), (int, float))
            }
    data["delta_vs_baseline"] = delta
    data["static_ratio_limit"] = STATIC_RATIO_LIMIT
    data["static_ratio_warning"] = data["tests"].get("static_ratio", 0.0) > STATIC_RATIO_LIMIT

    if args.update_baseline:
        BASELINE.write_text(json.dumps({k: data[k] for k in ("tests", "giants", "config")},
                                       ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        t = data["tests"]
        g = data["giants"]
        print("代码健康哨兵 %s" % data["measured_at"])
        print("  守卫 %d/%d 文件 | 断言 %d | 静态文本断言 %d (%.1f%%)" %
              (t["guard_files"], t["test_files"], t["assertions"],
               t["static_assertions"], t["static_ratio"] * 100))
        if data.get("static_ratio_warning"):
            print("  WARN 静态文本断言占比 %.1f%% 超过软阈值 %.0f%% —— 新守卫优先写行为断言（A93，只告警不硬失败）" %
                  (t["static_ratio"] * 100, STATIC_RATIO_LIMIT * 100))
        print("  巨型文件 >%d 行: %d 个 (%s)" %
              (GIANT_LINES, g["count"], ", ".join("%s %d行" % (x["path"], x["lines"]) for x in g["files"][:4])))
        c = data["config"]
        print("  版本号声明处: %d | cron 缺口: %d | 多余 cron: %d | 通知写入文件: %d" %
              (len(c["version_decl_places"]), len(c["cron_missing_in_workflow"]),
               len(c["cron_extra_in_workflow"]), len(c["notice_writer_files"])))
        if "ci" in data:
            ci = data["ci"]
            if "error" in ci:
                print("  CI 有效率: 读取失败 %s" % ci["error"])
            else:
                print("  CI 今日构建 %d 次，成功 %d，有效 %d，有效率 %s" %
                      (ci["runs"], ci["success"], ci["effective"],
                       "%.0f%%" % (ci["effective_rate"] * 100) if ci["effective_rate"] is not None else "n/a"))
        if delta:
            print("  与基线差异: %s" % json.dumps(delta, ensure_ascii=False))
        print("  静态检查合法，问题在伪装成行为测试；关注趋势而非绝对值。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
