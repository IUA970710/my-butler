"""常设承诺硬门禁故障注入：漏证据、失败检查、错误放行、发布漏带、未复核候选都必须被拦住。"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import commitment_gate as cg

PASS_PYTEST = {"type": "pytest", "label": "守卫通过夹具", "args": [
    "backend/tests/test_autobook_guard.py::test_structured_meal_portions_keep_counts_grams_separate_from_display_and_finance",
    "-p", "no:cacheprovider", "--basetemp=.pytest_tmp",
]}


def make_entry(cid="SC-TEST-001", status="OPEN", checks=None, paths=None, keywords=None, **kw):
    e = {
        "id": cid, "title": "测试常设承诺", "source_quote": "用户原话：下次改动必带测试条款",
        "blocking": True, "release_blocking": True, "status": status,
        "trigger": {"paths": paths if paths is not None else ["app/app/src/main/java/com/example/butler/autobook/**"],
                    "keywords": keywords or ["营养结构化"]},
        "acceptance": [{"id": "a1", "desc": "可执行验收通过"}],
        "checks": [PASS_PYTEST] if checks is None else checks,
        "evidence": kw.get("evidence", {}),
    }
    return e


@pytest.fixture
def env(tmp_path, monkeypatch):
    d = tmp_path / "commitments"
    sessions = tmp_path / "empty_sessions"
    sessions.mkdir()
    monkeypatch.setenv("BUTLER_COMMITMENTS_DIR", str(d))
    monkeypatch.setenv("DSH_SESSIONS_DIR", str(sessions))
    cg.save_ledger({"schema": 1, "updated_at": "", "commitments": []}, d)
    return d


def test_open_without_evidence_blocks_triggered_push_and_passes_only_with_real_check(env):
    d = env
    cg.save_ledger({"schema": 1, "commitments": [make_entry(checks=[])]}, d)
    target = ["app/app/src/main/java/com/example/butler/autobook/AutoBookRules.kt"]
    with pytest.raises(cg.CommitmentBlocked, match="没有可执行验收检查"):
        cg.enforce_push(target, "fix: test", d)
    ledger = cg.load_ledger(d)
    assert ledger["commitments"][0]["status"] == "OPEN" and not ledger["commitments"][0].get("evidence")

    # 不相关路径不触发，不浪费验收时间。
    assert cg.enforce_push(["tools/handoff.py"], "", d) == []
    # 有真实通过的守卫也不等于已自动完成：必须由推送成功记录证据。
    ledger["commitments"][0]["checks"] = [PASS_PYTEST]
    cg.save_ledger(ledger, d)
    ids = cg.enforce_push(target, "fix: carry promise", d)
    assert ids == ["SC-TEST-001"]
    assert cg.load_ledger(d)["commitments"][0]["status"] == "OPEN", "dry-run/仅验收不得伪造已提交"
    cg.record_push(ids, "abc123def4567890", target, "fix: carry promise", d)
    saved = cg.load_ledger(d)["commitments"][0]
    assert saved["status"] == "IMPLEMENTED_UNRELEASED"
    assert saved["evidence"]["commit"].startswith("abc123")
    assert saved["evidence"]["checks"][0]["ok"] is True
    # 已实现不强转状态/覆盖提交证据，但仍是常设条款：后续命中同一触发路径必须复验防回归。
    ids2 = cg.enforce_push(target, "next autobook fix touching the same path", d)
    assert ids2 == ["SC-TEST-001"]
    cg.record_push(ids2, "othercommit9999", target, "next autobook fix", d)
    kept = cg.load_ledger(d)["commitments"][0]
    assert kept["status"] == "IMPLEMENTED_UNRELEASED" and kept["evidence"]["commit"].startswith("abc123")
    # 完全无关的路径不触发。
    assert cg.enforce_push(["tools/handoff.py"], "", d) == []


def test_verified_commitment_remains_a_guard_on_push_and_release(env):
    d = env
    target = ["app/app/src/main/java/com/example/butler/autobook/AutoBookRules.kt"]
    ok = {"type": "command", "label": "常设回归夹具", "args": ["{python}", "-c", "print('ok')"]}
    good = make_entry(cid="SC-STANDING", status="VERIFIED", checks=[ok], evidence={"note": "真实证据已核对"})
    cg.save_ledger({"schema": 1, "commitments": [good]}, d)
    assert cg.enforce_push(target, "normal guard-path change", d) == ["SC-STANDING"]
    cg.record_push(["SC-STANDING"], "unrelated123", target, "normal change", d)
    saved = cg.load_ledger(d)["commitments"][0]
    assert saved["status"] == "VERIFIED" and saved["evidence"]["note"] == "真实证据已核对" and "commit" not in saved["evidence"]
    cg.release_check(d, run=True, dry=True)
    m = json.loads((d / "pending_release_manifest.json").read_text(encoding="utf-8"))
    assert [x["id"] for x in m["reverified"]] == ["SC-STANDING"] and m["reverified"][0]["release_checks"][0]["ok"] is True
    assert m["implemented_unreleased"] == []
    # 后续改动引入回归：即使条款早已 VERIFIED，推送/发布都要重新实跑并拒绝，且旧清单失效。
    bad = {"type": "command", "label": "模拟回归失败", "args": ["{python}", "-c", "raise SystemExit(8)"]}
    saved = cg.load_ledger(d)["commitments"][0]; saved["checks"] = [bad]
    cg.save_ledger({"schema": 1, "commitments": [saved]}, d)
    with pytest.raises(cg.CommitmentBlocked, match="回归验收未通过"):
        cg.enforce_push(target, "regressing change", d)
    with pytest.raises(cg.CommitmentBlocked, match="验收失败"):
        cg.release_check(d, run=True, dry=True)
    assert not (d / "pending_release_manifest.json").exists()
    still = cg.load_ledger(d)["commitments"][0]
    assert still["status"] == "VERIFIED" and still["evidence"]["note"] == "真实证据已核对"


def test_failing_or_malformed_check_blocks_and_leaves_no_green_evidence(env):
    d = env
    fail = {"type": "command", "label": "故意失败", "args": ["{python}", "-c", "raise SystemExit(7)"]}
    cg.save_ledger({"schema": 1, "commitments": [make_entry(checks=[fail])]}, d)
    with pytest.raises(cg.CommitmentBlocked, match="验收失败"):
        cg.enforce_push(["app/app/src/main/java/com/example/butler/autobook/AutoBookRules.kt"], "", d)
    e = cg.load_ledger(d)["commitments"][0]
    assert e["status"] == "OPEN" and not e.get("evidence")
    bad = make_entry(cid="SC-BAD", checks=[{"type": "telepathy", "args": []}])
    cg.save_ledger({"schema": 1, "commitments": [bad]}, d)
    with pytest.raises(cg.CommitmentBlocked, match="不支持的自动检查类型"):
        cg.enforce_push(["app/app/src/main/java/com/example/butler/autobook/AutoBookRules.kt"], "", d)


def test_release_requires_pending_commitments_to_ship_and_marks_pending_verify(env):
    d = env
    ok = {"type": "command", "label": "发布可复验夹具", "args": ["{python}", "-c", "print('ok')"]}
    shipped = make_entry(cid="SC-OLD", status="SHIPPED_PENDING_VERIFY", checks=[ok])
    pending = make_entry(cid="SC-PENDING", status="IMPLEMENTED_UNRELEASED", checks=[ok],
                         evidence={"commit": "ff172724397b2c7ef295824e164650e301cb5c80"})
    open_e = make_entry(cid="SC-FUTURE", status="OPEN", checks=[ok])
    cg.save_ledger({"schema": 1, "commitments": [shipped, pending, open_e]}, d)
    got = cg.release_check(d, run=True, dry=True)
    assert [e["id"] for e in got] == ["SC-PENDING"]
    m = json.loads((d / "pending_release_manifest.json").read_text(encoding="utf-8"))
    assert [x["id"] for x in m["implemented_unreleased"]] == ["SC-PENDING"]
    assert [x["id"] for x in m["shipped_pending_verify"]] == ["SC-OLD"]
    assert [x["id"] for x in m["open_blocking"]] == ["SC-FUTURE"]
    assert m["implemented_unreleased"][0]["release_checks"][0]["ok"] is True
    ids = cg.record_release("v999/9.9.9", "deadbeef", d)
    assert ids == ["SC-PENDING"]
    ledger = cg.load_ledger(d)
    assert next(e for e in ledger["commitments"] if e["id"] == "SC-PENDING")["status"] == "SHIPPED_PENDING_VERIFY"
    cg.mark_verified("SC-PENDING", "真实任务证据已核对", d=d)
    verified = cg.load_ledger(d)
    assert next(e for e in verified["commitments"] if e["id"] == "SC-PENDING")["status"] == "VERIFIED"
    # 发布失败/证据不可运行：在写清单之前就拒绝，不能放行。
    broken = make_entry(cid="SC-BROKEN", status="IMPLEMENTED_UNRELEASED",
                        checks=[{"type": "command", "args": ["{python}", "-c", "raise SystemExit(9)"]}],
                        evidence={"commit": "abc"})
    cg.save_ledger({"schema": 1, "commitments": [broken]}, d)
    with pytest.raises(cg.CommitmentBlocked, match="验收失败"):
        cg.release_check(d, run=True, dry=True)


def test_unreviewed_commitment_candidate_blocks_release_and_task_close_then_auditor_can_link(env):
    d = env
    d.mkdir(parents=True, exist_ok=True)
    (d / "inbox.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"session": "s1", "seq": 10, "time": 1, "workspace": "w", "text": "这个按钮改成蓝色"},
        {"session": "s1", "seq": 11, "time": 2, "workspace": "w", "text": "下次自动记账改动必须带上营养结构化，严禁再漏"},
    ]) + "\n", encoding="utf-8")
    assert [r["seq"] for r in cg.unreviewed_candidates(d)] == [11]
    with pytest.raises(cg.CommitmentBlocked, match="独立捕获审计未完成"):
        cg.release_check(d, run=False, dry=True)
    with pytest.raises(cg.CommitmentBlocked, match="独立捕获审计未完成"):
        cg.task_close_check("完成营养结构化任务", d=d)
    new = make_entry(cid="SC-20261227-T", status="OPEN", checks=[], keywords=["营养结构化"])
    result = {"auditor": "fresh-context-test", "messages": [{"key": "s1:11", "decision": "linked", "id": "SC-20261227-T"}],
              "commitments": [new]}
    out = cg.apply_audit_result(result, d)
    assert out["added"] == ["SC-20261227-T"] and out["messages"] == 1
    assert cg.unreviewed_candidates(d) == []
    # 候选已复核，但任务正文命中尚未完成的强制条款，收尾仍拒绝。
    with pytest.raises(cg.CommitmentBlocked, match="命中未完成强制条款"):
        cg.task_close_check("完成营养结构化任务", d=d)
    cg.task_close_check("只改天气展示样式", d=d)
    # 审计不得借应用结果自行豁免已有强制条款。
    with pytest.raises(cg.CommitmentBlocked, match="不存在条款"):
        cg.apply_audit_result({"messages": [{"key": "s1:11", "decision": "linked", "id": "NO-SUCH"}]}, d)


def test_generated_handoff_and_metrics_are_deterministic(env):
    d = env
    cg.save_ledger({"schema": 1, "commitments": [make_entry(checks=[]), make_entry(cid="SC-DONE", status="VERIFIED")]}, d)
    handoff = d.parent / "交接单.md"
    handoff.write_text("# 衡序APP · 交接单\n\n> 说明\n\n## 待接手：衡序APP开发\n\n手写内容\n", encoding="utf-8")
    cg.sync_handoff(d, handoff)
    text = handoff.read_text(encoding="utf-8")
    assert text.count(cg.HANDOFF_BEGIN) == 1 and "SC-TEST-001 测试常设承诺 [BLOCKING]" in text
    assert "SC-DONE 测试常设承诺 [BLOCKING]" in text and "手写内容" in text
    # 再刷新是替换受管区块，不重复堆叠。
    cg.sync_handoff(d, handoff)
    assert handoff.read_text(encoding="utf-8").count(cg.HANDOFF_BEGIN) == 1
    m = cg.metrics_summary(d)
    assert m["push_scans"] == 0 and m["events"] == 0
    cg.append_event(d, "push.scan", elapsed_ms=2.5, paths=[], hits=[])
    cg.append_event(d, "push.blocked", id="SC-TEST-001")
    m = cg.metrics_summary(d)
    assert m["avg_scan_ms"] == 2.5 and m["push_blocked"] == 1


def test_atomic_push_calls_gate_before_credentials_or_network(env):
    d = env
    cg.save_ledger({"schema": 1, "commitments": [make_entry(checks=[])]}, d)
    import git_atomic_push as gap
    target = "app/app/src/main/java/com/example/butler/autobook/AutoBookRules.kt"
    with pytest.raises(cg.CommitmentBlocked):
        gap.push("example/repo", "master", "must block", [target], None, dry_run=False)
    assert cg.load_ledger(d)["commitments"][0]["status"] == "OPEN"
    # 命中但验收通过：dry-run 不记录已提交、不发网络请求。
    ledger = cg.load_ledger(d)
    ledger["commitments"][0]["checks"] = [PASS_PYTEST]
    cg.save_ledger(ledger, d)
    gap.push("example/repo", "master", "dry-run evidence", [target], None, dry_run=True)
    assert cg.load_ledger(d)["commitments"][0]["status"] == "OPEN"


def test_real_dsh_incremental_capture_only_takes_user_text(env, tmp_path, monkeypatch):
    node = cg.NODE_DEFAULT
    if not node.is_file():
        pytest.skip("当前环境无 DSH Node/zstd")
    sessions = tmp_path / "sessions" / "workspace-demo"
    (sessions / "session-test").mkdir(parents=True)
    raw = "\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"type": "session", "id": "s", "cwd": "demo-workspace"},
        {"type": "user/message", "seq": 1, "time": 100, "data": {"source": {"kind": "user"}, "content": [{"type": "text", "text": "下次改动必须带上测试"}]}},
        {"type": "user/message", "seq": 2, "time": 101, "data": {"source": {"kind": "runtime-context"}, "content": [{"type": "text", "text": "系统上下文不应采集"}]}},
        {"type": "user/message", "seq": 3, "time": 102, "data": {"source": {"kind": "user"}, "content": [{"type": "text", "text": "普通问题"}]}},
    ])
    js = "const fs=require('fs'),z=require('zlib');fs.writeFileSync(process.argv[1],z.zstdCompressSync(Buffer.from(process.argv[2],'utf8')));"
    out = sessions / "session-test" / "session.v4.jsonl.zstd"
    subprocess.run([str(node), "-e", js, str(out), raw], check=True)
    # 用户明确排除的纯日常问答工作区（含 Windows 反斜杠写法）：即使有“下次”候选也不得采集。
    daily_dir = tmp_path / "sessions" / "workspace-daily" / "session-daily"
    daily_dir.mkdir(parents=True)
    daily_raw = "\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"type": "session", "id": "daily", "cwd": "C:\\日常问答"},
        {"type": "user/message", "seq": 1, "time": 100, "data": {"source": {"kind": "user"}, "content": [{"type": "text", "text": "下次聊天不要再提这件事"}]}},
    ])
    subprocess.run([str(node), "-e", js, str(daily_dir / "session.v4.jsonl.zstd"), daily_raw], check=True)
    monkeypatch.setenv("DSH_SESSIONS_DIR", str(tmp_path / "sessions"))
    d = env
    r = cg.capture_inbox(d)
    assert r["ok"] and r["new"] == 2 and r["skipped"] == 1
    recs = cg._inbox_records(d)
    assert [x["seq"] for x in recs] == [1, 3] and all("系统上下文" not in x["text"] for x in recs)
    assert all("不要再提" not in x["text"] for x in recs)
    assert [x["seq"] for x in cg.unreviewed_candidates(d)] == [1]
    state_file = d / "inbox_state.json"
    assert "session-daily" not in json.loads(state_file.read_text(encoding="utf-8")), "排除区不留水位/会话引用"
    assert cg.capture_inbox(d)["new"] == 0 and cg.capture_inbox(d)["skipped"] == 1
    assert "session-daily" not in json.loads(state_file.read_text(encoding="utf-8"))
    # 未来在排除区新建的任意会话 ID（工作区前缀匹配）同样不采集、不留状态。
    future = tmp_path / "sessions" / "workspace-daily-new" / "brand-new-session-id"
    future.mkdir(parents=True)
    future_raw = "\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"type": "session", "id": "future", "cwd": "C:/日常问答/子目录"},
        {"type": "user/message", "seq": 1, "time": 200, "data": {"source": {"kind": "user"}, "content": [{"type": "text", "text": "以后每次都提醒我，这是新日常会话"}]}},
    ])
    subprocess.run([str(node), "-e", js, str(future / "session.v4.jsonl.zstd"), future_raw], check=True)
    rr = cg.capture_inbox(d)
    assert rr["ok"] and rr["new"] == 0 and rr["skipped"] == 2
    assert "brand-new-session-id" not in json.loads(state_file.read_text(encoding="utf-8"))
    assert all("新日常会话" not in x["text"] for x in cg._inbox_records(d))
