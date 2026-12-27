#!/usr/bin/env python3
"""常设承诺硬门禁（SCG，精简版 B）。

用户说「下次改动必带 / 严禁再犯」的要求不是普通记忆，而是带触发器与验收证据的条款：
- 推送命中 OPEN 条款的路径：实际运行验收检查，失败/缺证据即拒绝（在任何网络上传之前）。
- 发布：必须包含已实现未发布的强制条款，生成发布清单；发布成功后标记已交付待验证。
- 交接：从台账生成受管区块，不再依赖执行者手写是否遗漏。
- 原始用户消息增量留存 + 关键词预筛；发布前未复核的候选会阻断，独立审计负责语义登记。
- 所有状态只存本机共享目录；台账/收件箱不进公开仓库、不上云。
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
SHARED = PROJECT.parents[1] / "hengxu-shared" / "commitments"
NODE_DEFAULT = Path.home() / ".dsh/dsh-runtimes/dsh-primary-runtime/dependencies/node/bin/node.exe"
JAVA_DEFAULT = Path.home() / ".workbuddy/toolchain/jdk-17.0.21.1+2"
STATUSES = ("OPEN", "IMPLEMENTED_UNRELEASED", "SHIPPED_PENDING_VERIFY", "VERIFIED", "WAIVED_BY_USER", "SUPERSEDED")
CANDIDATE_RX = re.compile(r"下次|以后|每次|必带|严禁|永远|所有对话|所有任务|不能再|别再|不得再|记住|从今以后|今后都")
HANDOFF_BEGIN = "<!-- COMMITMENT_GATE:BEGIN 自动生成，勿手改 -->"
HANDOFF_END = "<!-- COMMITMENT_GATE:END -->"


class CommitmentBlocked(RuntimeError):
    """门禁拒绝；调用方必须非零退出且不得继续网络/发布动作。"""


def base_dir(override=None) -> Path:
    return Path(override or os.environ.get("BUTLER_COMMITMENTS_DIR") or SHARED)


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _atomic_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _append_jsonl(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def load_ledger(d: Path | None = None) -> dict:
    d = base_dir(d)
    p = d / "standing_commitments.json"
    if not p.is_file():
        return {"schema": 1, "updated_at": "", "commitments": []}
    return json.loads(p.read_text(encoding="utf-8"))


def save_ledger(ledger: dict, d: Path | None = None) -> None:
    ledger["updated_at"] = now_iso()
    _atomic_json(base_dir(d) / "standing_commitments.json", ledger)


def append_event(d: Path | None, kind: str, **fields) -> None:
    _append_jsonl(base_dir(d) / "events.jsonl", {"at": now_iso(), "kind": kind, **fields})


def _blocking_open(entry: dict) -> bool:
    return bool(entry.get("blocking")) and entry.get("status") == "OPEN"


def _patterns(entry: dict) -> list[str]:
    return list((entry.get("trigger") or {}).get("paths") or [])


def _keywords(entry: dict) -> list[str]:
    return list((entry.get("trigger") or {}).get("keywords") or [])


def matches_paths(entry: dict, paths: list[str]) -> list[str]:
    hits = []
    for path in paths:
        norm = str(path).replace("\\", "/").lstrip("./")
        for pat in _patterns(entry):
            if fnmatch.fnmatchcase(norm, pat):
                hits.append(norm)
                break
    return hits


def matches_text(entry: dict, text: str) -> bool:
    return any(k and k in (text or "") for k in _keywords(entry))


def _script_python() -> str:
    return sys.executable


def _run_check(check: dict, cwd: Path | None = None) -> tuple[bool, str]:
    """实际运行验收；返回 (通过, 摘要)。不把执行者口头声明当证据。"""
    typ = check.get("type")
    args = list(check.get("args") or [])
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if typ == "pytest":
        cmd = [_script_python(), "-m", "pytest", "-q", *args]
        env["PYTHONPATH"] = str(PROJECT / "backend/src") + os.pathsep + env.get("PYTHONPATH", "")
        run_cwd = PROJECT
    elif typ == "gradle":
        cmd = ([str(PROJECT / "app/gradlew.bat")] if os.name == "nt" else [str(PROJECT / "app/gradlew")]) + args
        if JAVA_DEFAULT.is_dir():
            env.setdefault("JAVA_HOME", str(JAVA_DEFAULT))
            env["PATH"] = str(JAVA_DEFAULT / "bin") + os.pathsep + env.get("PATH", "")
        run_cwd = PROJECT / "app"
    elif typ == "command":
        cmd = [str(x).replace("{python}", _script_python()).replace("{repo}", str(PROJECT)) for x in args]
        run_cwd = cwd or PROJECT
    else:
        return False, "不支持的自动检查类型: %r" % typ
    t0 = time.monotonic()
    try:
        cp = subprocess.run(cmd, cwd=str(run_cwd), env=env, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=int(check.get("timeout_s") or 300))
    except Exception as exc:
        return False, "执行异常: %s" % str(exc)[:200]
    sec = time.monotonic() - t0
    ok = cp.returncode == 0
    tail = ((cp.stdout or "") + "\n" + (cp.stderr or "")).strip().splitlines()[-3:]
    return ok, "%.1fs rc=%d %s" % (sec, cp.returncode, " | ".join(tail)[-420:])


def verify_entry(entry: dict, log=print) -> list[dict]:
    checks = entry.get("checks") or []
    if not checks:
        raise CommitmentBlocked("条款 %s 没有可执行验收检查（拒绝口头声明）" % entry.get("id"))
    results = []
    for i, check in enumerate(checks, 1):
        label = check.get("label") or check.get("type") or ("check-%d" % i)
        log("[commitments] %s 验收 %s ..." % (entry.get("id"), label))
        ok, summary = _run_check(check)
        results.append({"label": label, "ok": ok, "summary": summary})
        log("[commitments] %s %s %s" % (entry.get("id"), "PASS" if ok else "FAIL", summary))
        if not ok:
            raise CommitmentBlocked("条款 %s 验收失败：%s（%s）" % (entry.get("id"), label, summary))
    return results


def _entry_by_id(ledger: dict, cid: str) -> dict:
    for e in ledger.get("commitments", []):
        if e.get("id") == cid:
            return e
    raise CommitmentBlocked("未知条款 %s" % cid)


def _save_with_history(ledger: dict, entry: dict, status: str, note: str, d: Path | None) -> None:
    entry["status"] = status
    entry.setdefault("history", []).append({"at": now_iso(), "status": status, "note": note})
    save_ledger(ledger, d)


_ACTIVE_CHECK_STATUSES = ("OPEN", "IMPLEMENTED_UNRELEASED", "SHIPPED_PENDING_VERIFY", "VERIFIED")


def _push_guard_needs_check(entry: dict) -> bool:
    """常设性：OPEN 必须验收；已实现/已交付/已验证且仍有 checks 的代码条款，命中触发路径也必须复验防回归。"""
    if not entry.get("blocking"):
        return False
    status = entry.get("status")
    if status == "OPEN":
        return True
    return status in _ACTIVE_CHECK_STATUSES and bool(entry.get("checks"))


def enforce_push(paths: list[str], message: str = "", d: Path | None = None, run: bool = True) -> list[str]:
    """原子推送前调用。命中 OPEN 强制条款必须验收；命中仍有自动 checks 的已落地强制条款必须复验防回归。"""
    t0 = time.monotonic()
    d = base_dir(d)
    # 零模型 Token：先刷新真实用户原始消息收件箱；语义复核在发布/收尾前独立审计，普通提交不调用模型。
    capture_inbox(d)
    ledger = load_ledger(d)
    hits = []
    for e in ledger.get("commitments", []):
        if not _push_guard_needs_check(e):
            continue
        m = matches_paths(e, paths)
        # OPEN 也看提交说明关键词（行为型条款可能只有关键词触发器）；已落地条款只在代码触发或带 checks 时复验。
        kw = matches_text(e, message) and (e.get("status") == "OPEN" or bool(e.get("checks")))
        if m or kw:
            hits.append((e, m))
    if not hits:
        append_event(d, "push.scan", paths=list(paths), hits=[], elapsed_ms=round((time.monotonic() - t0) * 1000, 1))
        print("[commitments] 已扫描 %d 条；本次改动无触发的强制条款" % len(ledger.get("commitments", [])))
        return []
    satisfied = []
    for e, matched in hits:
        print("[commitments] BLOCK-CHECK %s %s [%s]" % (e["id"], e.get("title", ""), e.get("status", "")))
        print("[commitments]   命中路径: %s" % (", ".join(matched[:8]) or "提交说明关键词"))
        try:
            results = verify_entry(e, print) if run else []
        except CommitmentBlocked as exc:
            append_event(d, "push.blocked", id=e["id"], paths=matched, reason=str(exc),
                         elapsed_ms=round((time.monotonic() - t0) * 1000, 1))
            if e.get("status") == "OPEN":
                raise CommitmentBlocked(
                    "%s。本次改动命中该条款；必须同次交付实现和可执行验收证据，或由用户明确记录 WAIVED_BY_USER。"
                    % str(exc)) from exc
            raise CommitmentBlocked(
                "%s。本次改动命中已落地强制条款 %s（%s），回归验收未通过，禁止推送；修复回归后重试。"
                % (str(exc), e["id"], e.get("status"))) from exc
        satisfied.append((e["id"], results))
    append_event(d, "push.checks_passed", ids=[x[0] for x in satisfied], paths=list(paths),
                 elapsed_ms=round((time.monotonic() - t0) * 1000, 1))
    # 将结果暂存于内存，真正提交成功后再 record_push；dry-run 不改变状态。
    _PASSED_CACHE[tuple(x[0] for x in satisfied)] = {x[0]: x[1] for x in satisfied}
    return [x[0] for x in satisfied]


_PASSED_CACHE: dict[tuple[str, ...], dict[str, list[dict]]] = {}


def record_push(ids: list[str], commit: str, paths: list[str], message: str = "", d: Path | None = None) -> None:
    if not ids:
        return
    d = base_dir(d)
    ledger = load_ledger(d)
    results = _PASSED_CACHE.pop(tuple(ids), {})
    transitioned = []
    for cid in ids:
        e = _entry_by_id(ledger, cid)
        if e.get("status") != "OPEN":
            # 已落地条款的复验不得把状态回退，也不得用无关提交覆盖原实现/发布证据。
            continue
        e["evidence"] = {
            "commit": commit, "recorded_at": now_iso(), "paths": list(paths), "message": message,
            "checks": results.get(cid, []),
        }
        _save_with_history(ledger, e, "IMPLEMENTED_UNRELEASED", "原子提交 %s 同次通过验收" % commit[:12], d)
        transitioned.append(cid)
    if not transitioned:
        return
    append_event(d, "push.implemented", ids=transitioned, commit=commit)
    sync_handoff(d)


def release_entries(ledger: dict) -> list[dict]:
    return [e for e in ledger.get("commitments", []) if e.get("blocking") and e.get("release_blocking", True)
            and e.get("status") == "IMPLEMENTED_UNRELEASED"]


def _release_reverify_entries(ledger: dict) -> list[dict]:
    """已发布待验/已验证的强制代码条款，每次整包发布都复验，防止通关后回归。"""
    out = []
    for e in ledger.get("commitments", []):
        if not (e.get("blocking") and e.get("release_blocking", True) and e.get("checks")):
            continue
        if e.get("status") in ("SHIPPED_PENDING_VERIFY", "VERIFIED") and e.get("id") not in {x["id"] for x in release_entries(ledger)}:
            out.append(e)
    return out


def release_check(d: Path | None = None, run: bool = True, dry: bool = False) -> list[dict]:
    """发布前：待随版条款必须齐交付证据并逐条复验；已落地有 checks 的常设条款复验防回归，生成受管清单。"""
    t0 = time.monotonic()
    d = base_dir(d)
    manifest_path = d / "pending_release_manifest.json"
    if manifest_path.exists():
        manifest_path.unlink()  # 先使旧清单失效：本轮任一验收/审计失败，都不能留下上一轮的绿色清单。
    ledger = load_ledger(d)
    pending = release_entries(ledger)
    reverify = _release_reverify_entries(ledger)
    pending_ids = {e["id"] for e in pending}
    for e in pending:
        if not (e.get("evidence") or {}).get("commit"):
            raise CommitmentBlocked("条款 %s 缺实现提交，禁止发布" % e["id"])
    for e in pending + reverify:
        ev = e.setdefault("evidence", {})
        if run:
            try:
                results = verify_entry(e, print)
            except CommitmentBlocked as exc:
                append_event(d, "release.blocked", id=e["id"], reason=str(exc), status=e.get("status"))
                raise
            ev["release_checks"] = results
            ev["release_checked_at"] = now_iso()
    # 高危发布前：未复核的承诺候选必须先由独立审计处理。
    cap = capture_inbox(d)
    pending_candidates = unreviewed_candidates(d)
    if pending_candidates:
        append_event(d, "release.blocked_audit", count=len(pending_candidates))
        raise CommitmentBlocked("发布前独立捕获审计未完成：%d 条承诺候选未复核（先运行 audit-brief 并 audit-apply）"
                                % len(pending_candidates))
    cap_summary = {k: cap.get(k) for k in ("ok", "new", "scanned", "failed", "skipped", "error") if k in cap}
    manifest = {
        "generated_at": now_iso(), "dry_run": dry,
        "implemented_unreleased": [{"id": e["id"], "title": e.get("title", ""), "commit": (e.get("evidence") or {}).get("commit"),
                                    "release_checks": (e.get("evidence") or {}).get("release_checks", [])} for e in pending],
        "shipped_pending_verify": [{"id": e["id"], "title": e.get("title", ""), "release": (e.get("evidence") or {}).get("release", "")}
                                   for e in ledger.get("commitments", []) if e.get("status") == "SHIPPED_PENDING_VERIFY"],
        "reverified": [{"id": e["id"], "title": e.get("title", ""), "status": e.get("status"),
                        "release_checks": (e.get("evidence") or {}).get("release_checks", [])} for e in reverify],
        "open_blocking": [{"id": e["id"], "title": e.get("title", "")} for e in ledger.get("commitments", []) if _blocking_open(e)],
        "inbox": cap_summary,
    }
    if pending or reverify:
        save_ledger(ledger, d)  # 保存 release_checks
    _atomic_json(d / "pending_release_manifest.json", manifest)
    append_event(d, "release.checked", ids=[e["id"] for e in pending], reverified=[e["id"] for e in reverify],
                 elapsed_ms=round((time.monotonic() - t0) * 1000, 1))
    print("[commitments] 发布检查通过：待随本版交付 %d 条；已落地复验防回归 %d 条；待真机/实体验证 %d 条；OPEN 强制条款 %d 条（由各自触发器把关）"
          % (len(pending), len(reverify), len(manifest["shipped_pending_verify"]), len(manifest["open_blocking"])))
    for x in manifest["reverified"]:
        print("[commitments]   常设复验防回归 %s %s [%s]" % (x["id"], x["title"], x["status"]))
    for x in manifest["implemented_unreleased"]:
        print("[commitments]   随版交付 %s %s @%s" % (x["id"], x["title"], str(x["commit"])[:12]))
    for x in manifest["shipped_pending_verify"]:
        print("[commitments]   已交付待验证 %s %s (%s)" % (x["id"], x["title"], x["release"]))
    return pending


def record_release(version: str, apk_sha: str = "", d: Path | None = None) -> list[str]:
    d = base_dir(d)
    ledger = load_ledger(d)
    ids = []
    for e in release_entries(ledger):
        e.setdefault("evidence", {}).update({"release": version, "apk_sha256": apk_sha, "shipped_at": now_iso()})
        _save_with_history(ledger, e, "SHIPPED_PENDING_VERIFY", "已随 %s 发布；待实机/真实任务验收" % version, d)
        ids.append(e["id"])
    if ids:
        append_event(d, "release.shipped", version=version, ids=ids)
        sync_handoff(d)
    return ids


def render_manifest_text(ledger: dict) -> str:
    lines = []
    for status, title in (("OPEN", "OPEN 待实现（命中触发器的下一次改动必须同次闭环）"),
                          ("IMPLEMENTED_UNRELEASED", "已实现未发布（下一整包必须携带）"),
                          ("SHIPPED_PENDING_VERIFY", "已发布待实机/真实任务验证"),
                          ("VERIFIED", "已验证闭环")):
        rows = [e for e in ledger.get("commitments", []) if e.get("status") == status]
        if not rows:
            continue
        lines.append("### " + title)
        for e in rows:
            ev = e.get("evidence") or {}
            extra = (" commit=" + str(ev.get("commit", ""))[:12]) if ev.get("commit") else ""
            if ev.get("release"):
                extra += " release=" + str(ev["release"])
            lines.append("- %s %s [%s]%s" % (e["id"], e.get("title", ""), "BLOCKING" if e.get("blocking") else "normal", extra))
    return "\n".join(lines) if lines else "（当前无登记条款）"


def render_handoff_block(d: Path | None = None) -> str:
    ledger = load_ledger(d)
    return "\n".join([
        HANDOFF_BEGIN,
        "### 常设承诺门禁 · 自动状态（%s）" % now_iso(),
        "> 规则：命中 OPEN 条款的改动必须同次实现并通过验收，否则原子推送拒绝；已实现未发布的强制条款必须随下一整包；只有用户明确同意才能记 WAIVED_BY_USER。",
        render_manifest_text(ledger),
        "权威台账：%s；命令：python tools/commitment_gate.py manifest" % (base_dir(d) / "standing_commitments.json"),
        HANDOFF_END,
    ])


def sync_handoff(d: Path | None = None, handoff: Path | None = None) -> Path:
    d = base_dir(d)
    handoff = handoff or (d.parent / "交接单.md")
    block = render_handoff_block(d)
    text = handoff.read_text(encoding="utf-8") if handoff.is_file() else "# 衡序APP · 交接单\n"
    if HANDOFF_BEGIN in text and HANDOFF_END in text:
        a = text.index(HANDOFF_BEGIN)
        b = text.index(HANDOFF_END, a) + len(HANDOFF_END)
        text = text[:a] + block + text[b:]
    else:
        pos = text.find("\n## ", text.find("\n") + 1)
        if pos < 0:
            text = text.rstrip() + "\n\n" + block + "\n"
        else:
            text = text[:pos] + "\n\n" + block + "\n" + text[pos:]
    tmp = handoff.with_suffix(handoff.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, handoff)
    return handoff


# ---------------- raw user-message inbox / independent audit ----------------
def _inbox_key(rec: dict) -> str:
    return "%s:%s" % (rec.get("session", ""), rec.get("seq", ""))


def _load_json(path: Path, default):
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _inbox_records(d: Path) -> list[dict]:
    p = d / "inbox.jsonl"
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def capture_inbox(d: Path | None = None) -> dict:
    """零模型 Token：从 DSH 会话记录提取真实用户文本，增量追加到本机收件箱。"""
    d = base_dir(d)
    d.mkdir(parents=True, exist_ok=True)
    node = Path(os.environ.get("DSH_NODE") or NODE_DEFAULT)
    js = PROJECT / "tools" / "dsh_inbox_capture.cjs"
    if not node.is_file() or not js.is_file():
        return {"ok": False, "new": 0, "error": "Node 或采集脚本不可用（需技术核查，不伪称已捕获）"}
    cp = subprocess.run([str(node), str(js), str(d / "inbox.jsonl"), str(d / "inbox_state.json")],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if cp.returncode != 0:
        return {"ok": False, "new": 0, "error": (cp.stderr or cp.stdout)[-240:]}
    try:
        return json.loads(cp.stdout.strip().splitlines()[-1])
    except Exception:
        return {"ok": False, "new": 0, "error": "采集输出无法解析"}


def unreviewed(d: Path | None = None, candidates_only: bool = True) -> list[dict]:
    d = base_dir(d)
    state = _load_json(d / "audit_state.json", {}).get("messages", {})
    out = []
    for rec in _inbox_records(d):
        key = _inbox_key(rec)
        if key in state:
            continue
        if candidates_only and not CANDIDATE_RX.search(rec.get("text", "")):
            continue
        out.append(rec)
    return out


def unreviewed_candidates(d: Path | None = None) -> list[dict]:
    return unreviewed(d, True)


def apply_audit_result(result: dict, d: Path | None = None) -> dict:
    """应用独立审计结果；只允许登记新条款或标记已复核，不允许豁免既有强制条款。"""
    d = base_dir(d)
    ledger = load_ledger(d)
    state_path = d / "audit_state.json"
    state = _load_json(state_path, {"messages": {}, "batches": []})
    added = []
    for raw in result.get("commitments", []):
        e = normalize_entry(raw, ledger)
        ledger.setdefault("commitments", []).append(e)
        added.append(e["id"])
    save_ledger(ledger, d) if added else None
    linked = 0
    for item in result.get("messages", []):
        key = item.get("key", "")
        decision = item.get("decision")
        if not key or decision not in ("linked", "no_commitment"):
            raise CommitmentBlocked("审计结果消息项需 key 与 decision=linked/no_commitment")
        if decision == "linked" and item.get("id") not in {e["id"] for e in ledger.get("commitments", [])}:
            raise CommitmentBlocked("审计关联到不存在条款: %s" % item.get("id"))
        state["messages"][key] = {"decision": decision, "id": item.get("id"), "at": now_iso()}
        linked += 1
    state.setdefault("batches", []).append({"at": now_iso(), "auditor": result.get("auditor", "fresh-context"),
                                             "added": added, "messages": linked})
    _atomic_json(state_path, state)
    append_event(d, "audit.applied", added=added, messages=linked, auditor=result.get("auditor", ""))
    if added:
        sync_handoff(d)
    return {"added": added, "messages": linked}


def normalize_entry(raw: dict, ledger: dict) -> dict:
    cid = str(raw.get("id") or "").strip()
    if not cid or any(e.get("id") == cid for e in ledger.get("commitments", [])):
        raise CommitmentBlocked("条款 ID 为空或重复: %r" % cid)
    status = raw.get("status", "OPEN")
    if status not in STATUSES:
        raise CommitmentBlocked("非法状态: %s" % status)
    if status == "WAIVED_BY_USER":
        raise CommitmentBlocked("豁免只能由用户明确决定并直接记录原话，审计/Agent 不得写入 WAIVED_BY_USER")
    if status == "VERIFIED" and not (raw.get("evidence") or {}).get("note"):
        raise CommitmentBlocked("VERIFIED 必须有真实证据说明 evidence.note，不得空口标已验证")
    if status == "IMPLEMENTED_UNRELEASED" and not (raw.get("evidence") or {}).get("commit"):
        raise CommitmentBlocked("IMPLEMENTED_UNRELEASED 必须有提交证据 evidence.commit")
    e = {
        "id": cid, "title": raw.get("title", "").strip(), "source_quote": raw.get("source_quote", "").strip(),
        "source_conversation": raw.get("source_conversation", ""), "created_at": now_iso(),
        "blocking": bool(raw.get("blocking", True)), "release_blocking": bool(raw.get("release_blocking", True)),
        "status": status, "trigger": raw.get("trigger") or {}, "acceptance": raw.get("acceptance") or [],
        "checks": raw.get("checks") or [], "evidence": raw.get("evidence") or {}, "history": raw.get("history") or [],
    }
    if not e["title"] or not e["source_quote"] or not e["trigger"]:
        raise CommitmentBlocked("条款必须有 title、用户原话 source_quote、trigger")
    if e["blocking"] and status == "OPEN" and not e["checks"]:
        # 允许先登记为 OPEN，但真正命中推送时仍会被拒；这里只提示不伪造检查。
        pass
    return e


def add_entry(raw: dict, d: Path | None = None) -> dict:
    d = base_dir(d)
    ledger = load_ledger(d)
    e = normalize_entry(raw, ledger)
    ledger.setdefault("commitments", []).append(e)
    save_ledger(ledger, d)
    append_event(d, "ledger.added", id=e["id"], status=e["status"])
    sync_handoff(d)
    return e


def mark_verified(cid: str, note: str, artifact: str = "", d: Path | None = None) -> dict:
    d = base_dir(d)
    ledger = load_ledger(d)
    e = _entry_by_id(ledger, cid)
    if e.get("status") not in ("SHIPPED_PENDING_VERIFY", "IMPLEMENTED_UNRELEASED"):
        raise CommitmentBlocked("仅已实现/已交付待验证条款可标 VERIFIED，当前 %s" % e.get("status"))
    ev = e.setdefault("evidence", {})
    ev["verified_note"] = note
    ev["verified_at"] = now_iso()
    if artifact:
        p = Path(artifact)
        if not p.is_file():
            raise CommitmentBlocked("真实验证证据不存在: %s" % artifact)
        ev["artifact"] = str(p)
        ev["artifact_sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    _save_with_history(ledger, e, "VERIFIED", note, d)
    append_event(d, "ledger.verified", id=cid, note=note)
    sync_handoff(d)
    return e


def task_close_check(text: str, artifact: str = "", d: Path | None = None) -> list[str]:
    """非代码任务收尾：先刷新原始收件箱，再要求承诺候选已复核、相关 OPEN 条款已处理。"""
    d = base_dir(d)
    capture_inbox(d)
    pending_candidates = unreviewed_candidates(d)
    if pending_candidates:
        raise CommitmentBlocked("收尾前独立捕获审计未完成：%d 条承诺候选未复核" % len(pending_candidates))
    ledger = load_ledger(d)
    hits = [e for e in ledger.get("commitments", []) if _blocking_open(e) and matches_text(e, text)]
    if hits:
        raise CommitmentBlocked("任务命中未完成强制条款：%s" % "；".join("%s %s" % (e["id"], e.get("title")) for e in hits))
    append_event(d, "task.closed", text=text[:160], artifact=artifact)
    return []


def metrics_summary(d: Path | None = None) -> dict:
    d = base_dir(d)
    events = []
    p = d / "events.jsonl"
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                events.append(json.loads(line))
            except Exception:
                pass
    scans = [e for e in events if e.get("kind") == "push.scan"]
    out = {"events": len(events), "push_scans": len(scans),
           "avg_scan_ms": round(sum(e.get("elapsed_ms", 0) for e in scans) / len(scans), 2) if scans else 0,
           "push_blocked": sum(e.get("kind") == "push.blocked" for e in events),
           "push_checks_passed": sum(e.get("kind") == "push.checks_passed" for e in events),
           "release_blocked": sum(e.get("kind") in ("release.blocked", "release.blocked_audit") for e in events),
           "releases_recorded": sum(e.get("kind") == "release.shipped" for e in events),
           "audits_applied": sum(e.get("kind") == "audit.applied" for e in events)}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="衡序常设承诺硬门禁（本机共享台账）")
    ap.add_argument("--dir", help="覆盖共享台账目录（测试/演练；默认 BUTLER_COMMITMENTS_DIR 或 hengxu-shared/commitments）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("brief", help="任务开始：列出相关 OPEN 强制条款")
    b.add_argument("--text", default="")
    b.add_argument("--paths", nargs="*", default=[])
    c = sub.add_parser("check-push", help="只演练推送门禁，不上传")
    c.add_argument("--paths", nargs="+", required=True)
    c.add_argument("--message", default="")
    a = sub.add_parser("add", help="从 JSON 文件登记承诺（原话/触发器/验收）")
    a.add_argument("--file", required=True)
    m = sub.add_parser("manifest", help="显示所有条款状态")
    m.add_argument("--json", action="store_true")
    h = sub.add_parser("sync-handoff", help="生成/刷新共享交接单受管区块")
    h.add_argument("--handoff", help="覆盖交接单路径（演练用）")
    v = sub.add_parser("mark-verified", help="记录实机/真实任务验证证据并转 VERIFIED")
    v.add_argument("--id", required=True)
    v.add_argument("--note", required=True)
    v.add_argument("--artifact", default="")
    cap = sub.add_parser("capture", help="增量提取真实用户原始消息到本机收件箱（零模型Token）")
    cap.add_argument("--json", action="store_true")
    au = sub.add_parser("audit-brief", help="输出未复核候选/增量消息给新上下文独立审计")
    au.add_argument("--all", action="store_true", help="输出所有未复核真实用户消息，不只关键词候选")
    au.add_argument("--limit", type=int, default=40)
    aa = sub.add_parser("audit-apply", help="应用独立审计 JSON 结果")
    aa.add_argument("--file", required=True)
    tc = sub.add_parser("task-close", help="非代码任务收尾检查（会先刷新原始收件箱）")
    tc.add_argument("--text", required=True)
    tc.add_argument("--artifact", default="")
    mt = sub.add_parser("metrics", help="本地日志统计（无看板）")
    mt.add_argument("--json", action="store_true")
    rel = sub.add_parser("release-check", help="发布前条款证据/捕获审计检查（只读演练；不发布）")
    rel.add_argument("--run", action="store_true", help="实际运行验收检查")
    args = ap.parse_args(argv)
    d = base_dir(args.dir)
    try:
        if args.cmd == "brief":
            ledger = load_ledger(d)
            rows = [e for e in ledger.get("commitments", []) if _blocking_open(e) and (matches_paths(e, args.paths) or matches_text(e, args.text))]
            if not rows:
                print("[commitments] 已扫描 %d 条；无相关 OPEN 强制条款" % len(ledger.get("commitments", [])))
            for e in rows:
                print("[commitments] OPEN %s %s\n  用户原话：%s\n  验收：%s" % (e["id"], e.get("title", ""), e.get("source_quote", ""),
                      "；".join(a.get("desc", "") for a in e.get("acceptance", [])) or "待定义"))
            return 0
        if args.cmd == "check-push":
            enforce_push(args.paths, args.message, d)
            return 0
        if args.cmd == "add":
            raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
            e = add_entry(raw, d)
            print("[commitments] 已登记 %s [%s]" % (e["id"], e["status"]))
            return 0
        if args.cmd == "manifest":
            ledger = load_ledger(d)
            print(json.dumps(ledger, ensure_ascii=False, indent=2) if args.json else render_manifest_text(ledger))
            return 0
        if args.cmd == "sync-handoff":
            print("[commitments] 已刷新受管交接：%s" % sync_handoff(d, Path(args.handoff) if args.handoff else None))
            return 0
        if args.cmd == "mark-verified":
            e = mark_verified(args.id, args.note, args.artifact, d)
            print("[commitments] %s → VERIFIED：%s" % (e["id"], args.note))
            return 0
        if args.cmd == "capture":
            r = capture_inbox(d)
            print(json.dumps(r, ensure_ascii=False) if args.json else "[commitments] 原始消息增量捕获：%s" % r)
            return 0 if r.get("ok") else 1
        if args.cmd == "audit-brief":
            capture_inbox(d)
            rows = unreviewed(d, candidates_only=not args.all)[-args.limit:]
            print(json.dumps({"instruction": "你是独立捕获审计者：逐条判断真实用户消息是否提出长期/下次必带的强制承诺；只输出JSON messages=[{key,decision:linked/no_commitment,id}]；新承诺放 commitments=[...]，不得豁免既有条款。",
                              "messages": [{"key": _inbox_key(r), "time": r.get("time"), "workspace": r.get("workspace"), "text": r.get("text")} for r in rows],
                              "existing": [{"id": e["id"], "title": e.get("title"), "status": e.get("status")} for e in load_ledger(d).get("commitments", [])]},
                             ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "audit-apply":
            r = apply_audit_result(json.loads(Path(args.file).read_text(encoding="utf-8")), d)
            print("[commitments] 审计结果已应用：%s" % r)
            return 0
        if args.cmd == "task-close":
            task_close_check(args.text, args.artifact, d)
            print("[commitments] 收尾检查通过")
            return 0
        if args.cmd == "metrics":
            m = metrics_summary(d)
            print(json.dumps(m, ensure_ascii=False, indent=2) if args.json else " | ".join("%s=%s" % kv for kv in m.items()))
            return 0
        if args.cmd == "release-check":
            release_check(d, run=args.run, dry=True)
            return 0
        return 2
    except CommitmentBlocked as exc:
        print("[commitments] BLOCKED: %s" % exc, file=sys.stderr)
        return 3
    except Exception as exc:
        print("[commitments] FAIL: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
