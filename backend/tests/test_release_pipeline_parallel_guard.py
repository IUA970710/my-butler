# -*- coding: utf-8 -*-
"""A362 发布流水线提速守卫（2026-12-28 用户要求不破功能把出包耗时压到最低）。

实测基线：真实成功发布225s左右，其中 上传GitHub≈12s→上传Gitee≈15s→原子推送≈16s→
Gitee实下载≈23s→云端实读 全部串行；失败时窗口漂移还要再实下载一次25s。
成熟方案：互不依赖的独立任务并行（GitHub/Gitee上传）、流水线重叠（资产实下载 || 原子推送，
云端源码实读 || 下载）、昂贵校验前的分段fail-fast。本守卫真跑发布编排（假子进程+假时钟延迟）
与verify_release各模式，证明并行/不降门禁/失败收尾/不因提速跳过校验。
"""
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import release_local as r
import verify_release as v
import handoff


class FakeTimer:
    """替代真实子进程：每个标签有可控网络延迟/失败，记录精确起止以验证真实重叠。"""
    def __init__(self, delays=None, fail=()):
        self.delays = delays or {}
        self.fail = set(fail)
        self.calls = {}
        self.lock = threading.Lock()
        self.active = 0
        self.max_active = 0

    def run(self, label, cmd, cwd=None, env=None, retries=0, backoff=12.0):
        t0 = time.perf_counter()
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(self.delays.get(label, 0.01))
        rc = 1 if label in self.fail else 0
        t1 = time.perf_counter()
        with self.lock:
            self.active -= 1
            self.calls.setdefault(label, []).append({"start": t0, "end": t1, "cmd": list(cmd),
                                                     "env": env, "retries": retries, "rc": rc})
        return rc


def _publish_fixture(tmp_path, monkeypatch, fail=(), delays=None):
    root = tmp_path / "repo"
    mpath = root / "backend/data/app_update.json"
    mpath.parent.mkdir(parents=True)
    original = json.dumps({"versionCode": 998, "versionName": "9.9.8", "sha256": "old", "size": 1,
                           "notes": "old"}, ensure_ascii=False, indent=2) + "\n"
    mpath.write_text(original, encoding="utf-8")
    apk = tmp_path / "app-release.apk"
    apk.write_bytes(b"A362-real-bytes-for-pipeline-test")
    sha = hashlib.sha256(apk.read_bytes()).hexdigest()
    monkeypatch.setattr(r, "ROOT", root)
    monkeypatch.setattr(r, "DELIVER_DIR", tmp_path / "deliver")
    monkeypatch.setattr(r, "read_version", lambda: (999, "9.9.9"))
    monkeypatch.setattr(r, "read_manifest", lambda: json.loads(mpath.read_text(encoding="utf-8")))
    monkeypatch.setattr(r, "github_token", lambda: "fake-gh-token")
    monkeypatch.setattr(r, "gitee_token", lambda: "fake-gitee-token")
    events = []
    monkeypatch.setattr(r, "verify_apk", lambda a, m: events.append(("verify_apk", time.perf_counter())))
    monkeypatch.setattr(r, "record_release", lambda ver, s: events.append(("record", ver, s)) or ["SC-FAKE"])
    monkeypatch.setattr(r, "dispatch_cloud_audit", lambda: events.append(("audit", time.perf_counter())) or 0)
    timer = FakeTimer(delays or {"上传 GitHub asset": 0.24, "补推 Gitee": 0.30,
                                 "双源资产核验（与推送并行）": 0.38, "原子推送": 0.24, "云端源码门禁": 0.10}, fail)
    return root, mpath, original, apk, sha, timer, events


def test_timer_rows_are_thread_safe_and_measure_real_overlap(monkeypatch):
    monkeypatch.setattr(r.subprocess, "run", lambda *a, **k: time.sleep(0.14) or SimpleNamespace(returncode=0))
    timer = r.Timer()
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        got = list(pool.map(lambda x: timer.run(x, ["fake"]), ["A", "B"]))
    wall = time.perf_counter() - t0
    assert got == [0, 0]
    assert len(timer.rows) == 2 and {x[0] for x in timer.rows} == {"A", "B"}
    assert sum(x[1] for x in timer.rows) >= 0.27
    assert wall < sum(x[1] for x in timer.rows) * 0.85, "线程安全计时不得把并行时间相加"


def test_timer_retry_contract_does_not_rerun_success_and_still_retries_failure(monkeypatch):
    """A362真实发布抓到的回归：加rows线程锁时不得改变Timer.run原有提前返回/失败退避语义。"""
    calls = []
    outcomes = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd[0])
        return SimpleNamespace(returncode=outcomes.pop(0))

    monkeypatch.setattr(r.subprocess, "run", fake_run)
    timer = r.Timer()
    outcomes.extend([0])
    assert timer.run("first-success", ["stage"], retries=1, backoff=0.02) == 0
    assert calls == ["stage"], "成功必须立刻返回，不能因重试参数/线程锁再跑第二次"
    assert len(timer.rows) == 1
    calls.clear()
    outcomes.extend([1, 0])
    t0 = time.perf_counter()
    assert timer.run("fail-then-ok", ["retry-stage"], retries=2, backoff=0.035) == 0
    dt = time.perf_counter() - t0
    assert calls == ["retry-stage", "retry-stage"], "只有非零退出才允许下一轮"
    assert dt >= 0.03
    assert [label for label, _ in timer.rows] == ["first-success", "fail-then-ok", "fail-then-ok"]
    calls.clear()
    outcomes.extend([7, 8, 9])
    assert timer.run("always-fail", ["bad-stage"], retries=2, backoff=0.01) == 9
    assert len(calls) == 3, "用尽既有重试次数后返回最后rc，不能少跑或无限重试"


def test_success_uploads_parallel_and_verify_overlaps_push_without_skipping_gates(tmp_path, monkeypatch):
    root, mpath, original, apk, sha, timer, events = _publish_fixture(tmp_path, monkeypatch)
    t0 = time.perf_counter()
    rc = r.publish_and_deliver(timer, apk, "A362 note", False, [])
    wall = time.perf_counter() - t0
    assert rc == 0
    labels = ["上传 GitHub asset", "补推 Gitee", "原子推送", "双源资产核验（与推送并行）", "云端源码门禁"]
    assert all(len(timer.calls.get(k, [])) == 1 for k in labels), timer.calls.keys()
    one = {k: timer.calls[k][0] for k in labels}
    # 两个独立上传必须真实重叠（旧串行需0.24+0.30秒）。
    assert one["上传 GitHub asset"]["start"] < one["补推 Gitee"]["end"] and one["补推 Gitee"]["start"] < one["上传 GitHub asset"]["end"]
    uploads_end = max(one["上传 GitHub asset"]["end"], one["补推 Gitee"]["end"])
    assert one["双源资产核验（与推送并行）"]["start"] >= uploads_end - 0.003, "先等两源都上传成功再启动核验/推送"
    asset, push, cloud = one["双源资产核验（与推送并行）"], one["原子推送"], one["云端源码门禁"]
    assert asset["start"] < push["end"] and push["start"] < asset["end"], "资产实下载必须与原子推送重叠"
    assert cloud["start"] >= push["end"] - 0.003, "云端实读必须在清单推送后进行"
    assert cloud["start"] < asset["end"], "推送后立即云端实读，同时下载仍在后台继续"
    assert timer.max_active >= 2
    sum_delay = 0.24 + 0.30 + 0.38 + 0.24 + 0.10
    assert wall < sum_delay * 0.80, "流水线理论max=%.2fs，旧串行=%.2fs，实测%.3fs" % (0.30 + 0.38, sum_delay, wall)
    # 门禁不做减法：最终 verify_apk/record/audit 必须在两个核验都完成后。
    assert [e[0] for e in events] == ["verify_apk", "record", "audit"]
    assert events[0][1] >= max(asset["end"], cloud["end"]) - 0.003
    assert events[1] == ("record", "v999/9.9.9", sha)
    # 真实可运行的命令契约：默认强制云端实读，绝不走 --skip-cloud-gate。
    def cmd(label):
        return " ".join(str(x) for x in one[label]["cmd"])
    assert "verify_release.py" in cmd("双源资产核验（与推送并行）") and "--assets-only" in cmd("双源资产核验（与推送并行）")
    assert "verify_release.py" in cmd("云端源码门禁") and "--cloud-only" in cmd("云端源码门禁")
    for k in labels:
        c = cmd(k)
        assert "--skip-cloud-gate" not in c
        assert sha in c or k in ("上传 GitHub asset", "补推 Gitee", "原子推送")
    assert "--sha256 " + sha in cmd("双源资产核验（与推送并行）") and "--sha256 " + sha in cmd("云端源码门禁")
    assert "release(v999): A362 note" in cmd("原子推送") and "--skip-ci" in cmd("原子推送")
    # 每个核验只允许一次真实下载/一次真实云端实读；既有单次退避重试参数保留。
    assert asset["retries"] == 1 and cloud["retries"] == 1
    assert one["补推 Gitee"]["env"] == {"GITEE_TOKEN": "fake-gitee-token"}
    assert "fake-gitee-token" not in cmd("补推 Gitee")
    # 清单回填、正式交付字节和承诺记录，功能不缩减。
    m = json.loads(mpath.read_text(encoding="utf-8"))
    assert (m["versionCode"], m["versionName"], m["sha256"], m["size"]) == (999, "9.9.9", sha, len(apk.read_bytes()))
    out = tmp_path / "deliver" / "衡序_v999_9.9.9.apk"
    assert out.read_bytes() == apk.read_bytes()


@pytest.mark.parametrize("bad,need_push,need_cloud,restored", [
    ("上传 GitHub asset", False, False, True),
    ("补推 Gitee", False, False, True),
    ("原子推送", True, False, True),
    ("双源资产核验（与推送并行）", True, True, False),
    ("云端源码门禁", True, True, False),
])
def test_any_upload_push_or_gate_failure_blocks_delivery_and_cleans_appropriately(tmp_path, monkeypatch, bad, need_push, need_cloud, restored):
    root, mpath, original, apk, sha, timer, events = _publish_fixture(tmp_path, monkeypatch, fail=[bad])
    rc = r.publish_and_deliver(timer, apk, "fail injection", False, [])
    assert rc == 1
    assert not any(e[0] in ("verify_apk", "record", "audit") for e in events), "核验失败不得交付/记账/审计成功"
    assert not (tmp_path / "deliver" / "衡序_v999_9.9.9.apk").exists()
    assert ("原子推送" in timer.calls) == need_push
    assert ("云端源码门禁" in timer.calls) == need_cloud
    assert ("双源资产核验（与推送并行）" in timer.calls) == (bad not in ("上传 GitHub asset", "补推 Gitee"))
    now = mpath.read_text(encoding="utf-8")
    if restored:
        assert now == original, "资产/推送失败必须恢复旧清单，不能指向半成品"
    else:
        assert json.loads(now)["versionCode"] == 999, "推送已成功后的核验失败保留已发布清单，仿原语义"
    # 并行失败：另一独立上传也等待结束，不遗留后台子进程。
    if bad in ("上传 GitHub asset", "补推 Gitee"):
        assert {"上传 GitHub asset", "补推 Gitee"} <= set(timer.calls)


def _verify_fixture(monkeypatch, good_assets=True, cloud_ok=True):
    data = b"artifact-A362"
    size = len(data)
    sha = hashlib.sha256(data).hexdigest()
    got = {"download": 0, "cloud": 0, "gh": 0, "api": 0}
    monkeypatch.setattr(v, "github_token", lambda: "fake")
    monkeypatch.setattr(v, "gitee_token", lambda: "fake")

    def gh_get(path, tok, op):
        got["gh"] += 1
        assert path.endswith("/releases/latest")
        return {"tag_name": "latest", "assets": [{"name": v.APK_ASSET_NAME, "size": size,
                "digest": ("sha256:" + sha) if good_assets else "sha256:" + "0" * 64}]}

    def api(method, path, tok):
        got["api"] += 1
        if path.endswith("/releases/tags/v261"):
            return 200, {"id": 7, "tag_name": "v261"}
        assert path.endswith("/releases/7/assets")
        return 200, [{"name": v.APK_ASSET_NAME, "browser_download_url": "https://invalid.test/apk"}]

    def download(url, timeout=180):
        got["download"] += 1
        return (size, sha if good_assets else "0" * 64, 0.01)

    report = {"ok": cloud_ok, "empty": False, "same": ["a"], "source_diff": [] if cloud_ok else [("notices.json", "drift")], "artifact_drift": []}

    def cloud_report():
        got["cloud"] += 1
        return report

    monkeypatch.setattr(v, "gh_get", gh_get)
    monkeypatch.setattr(v, "api", api)
    monkeypatch.setattr(v, "download_sha256", download)
    monkeypatch.setattr(handoff, "cloud_report", cloud_report)
    args = ["--version-code", "261", "--sha256", sha, "--size", str(size), "--apk", str(ROOT / "unused.apk")]
    return args, got


@pytest.mark.parametrize("flags,assets,cloud,downloads,cloud_calls,rc", [
    ([], True, True, 1, 1, 0),                         # 默认完整门禁与原行为等价
    (["--assets-only"], True, True, 1, 0, 0),          # 发布器第一段：真下载
    (["--cloud-only"], True, True, 0, 1, 0),           # 发布器第二段：真云端实读，不重复下载
    ([], False, True, 1, 1, 2),                       # 双源分叉仍红
    (["--assets-only"], False, True, 1, 0, 2),
    (["--cloud-only"], True, False, 0, 1, 2),          # 窗口漂移 -> 只跑云端段即红，绝不下载
    (["--skip-cloud-gate"], True, True, 1, 0, 0),      # A51 显式诊断开关仍只跳过云端段
])
def test_verify_release_split_modes_keep_full_gate(monkeypatch, flags, assets, cloud, downloads, cloud_calls, rc):
    args, got = _verify_fixture(monkeypatch, good_assets=assets, cloud_ok=cloud)
    assert v.main(args + flags) == rc
    assert got["download"] == downloads
    assert got["cloud"] == cloud_calls
    if flags == ["--cloud-only"]:
        assert got["gh"] == 0 and got["api"] == 0, "云端段失败快返不得做昂贵Gitee下载/双源API"


def test_release_uses_both_segments_and_never_diagnostic_bypass():
    src = (TOOLS / "release_local.py").read_text(encoding="utf-8")
    pub = src[src.index("def publish_and_deliver"):src.index("def main(argv=None)")]
    assert '"--assets-only"' in pub and '"--cloud-only"' in pub
    code_only = "\n".join(line.split("#", 1)[0] for line in pub.splitlines())
    assert "--skip-cloud-gate" not in code_only, "生产发布禁止走诊断跳过开关（仅说明注释可提及旧参数）"
    assert "asset_rc or cloud_rc" in pub and "if push_rc:" in pub
    assert "ThreadPoolExecutor(max_workers=2" in pub and "ThreadPoolExecutor(max_workers=1" in pub
    # 故障注入：去掉云端段必须被识别；不能只锁并行却漏掉实读门禁。
    broken = pub.replace(' + ["--cloud-only"]', "")
    assert broken != pub and ' + ["--cloud-only"]' not in broken
    # 原默认完整核验代码仍真调用同一个 cloud_gate，且显式 diagnostic 开关不用于生产。
    vv = (TOOLS / "verify_release.py").read_text(encoding="utf-8")
    assert "if not a.skip_cloud_gate and not a.assets_only:" in vv
    assert "cloud_ok = cloud_gate(log)" in vv and "ok = ok and cloud_ok" in vv
    assert "if a.cloud_only:" in vv and "return 0 if cloud_gate(log) else 2" in vv
