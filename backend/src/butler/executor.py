"""执行器：Dumb Executor，只管跑命令、判定结果、重试，不做业务判断。"""
from __future__ import annotations

import subprocess
import time
from datetime import datetime
from pathlib import Path

from .models import Notice, RunResult, TaskSpec, iso, new_decision_id, now_cst
from .observability import info, warn, error
from .storage import Storage

TAIL_LINES = 40


def _tail(text: str) -> str:
    lines = text.splitlines()
    return "\n".join(lines[-TAIL_LINES:])


def _expect_ok(spec: TaskSpec, stdout: str) -> bool:
    if not spec.expect:
        return True
    return any(token in stdout for token in spec.expect)


def _marker(stdout_tail: str, key: str) -> str:
    """A121：读取脚本 opt-in 的 NOTICE_TITLE=/NOTICE_BODY= 标记（取最后一条）。

    脚本自己最清楚报告里的真实数据日期；执行器只认这两个前缀，没有标记的任务
    完全沿用原有默认标题/正文，避免影响其余任务。
    """
    for line in reversed((stdout_tail or "").splitlines()):
        line = line.strip()
        if line.startswith(key):
            return line[len(key):].strip()
    return ""


def _make_notice(spec: TaskSpec, result: RunResult) -> Notice:
    if result.status == "ok":
        level = "info"
        body = f"{spec.name} 执行成功（耗时 {result.duration_sec:.1f}s）"
        if result.missed:
            body += "（补跑）"
    else:
        level = "error"
        body = f"{spec.name} 执行失败：{result.error or 'exit=' + str(result.exit_code)}"
    # A121：成功时允许脚本用标记覆盖标题/正文（失败通知不允许覆盖，保留原告警语义）。
    title = spec.notify_title or spec.name
    if result.status == "ok":
        title = _marker(result.stdout_tail, "NOTICE_TITLE=") or title
        body = _marker(result.stdout_tail, "NOTICE_BODY=") or body
    return Notice(
        id=f"{result.decision_id}-{result.task_id}",
        decision_id=result.decision_id,
        task_id=spec.id,
        title=title[:60],
        body=body[:400],
        level=level,
        created_at=iso(now_cst()),
    )


def execute(spec: TaskSpec, storage: Storage, decision_id: str | None = None,
            missed: bool = False, dry_run: bool = False,
            now: datetime | None = None) -> RunResult:
    """执行命令，带重试。返回结果并落盘。now 用于调度器传入统一时间点。"""
    did = decision_id or new_decision_id()
    started = now or now_cst()
    info("execute_start", task_id=spec.id, decision_id=did, command=spec.command, dry_run=dry_run)

    if dry_run:
        result = RunResult(
            task_id=spec.id, decision_id=did, status="skipped",
            started_at=iso(started), note="dry_run", missed=missed,
        )
        storage.write_result(result)
        return result

    last_stdout = ""
    last_stderr = ""
    exit_code = -1
    attempt = 0
    max_attempt = spec.retry + 1
    expect_ok = False
    started_ts = time.time()

    while attempt < max_attempt:
        attempt += 1
        try:
            proc = subprocess.run(
                spec.command,
                cwd=spec.cwd,
                capture_output=True,
                text=True,
                timeout=spec.timeout_sec,
                encoding="utf-8",
                errors="replace",
            )
            last_stdout = proc.stdout or ""
            last_stderr = proc.stderr or ""
            exit_code = proc.returncode
            expect_ok = _expect_ok(spec, last_stdout)
            if exit_code == 0 and expect_ok:
                break
            warn("execute_attempt_failed", task_id=spec.id, decision_id=did,
                 attempt=attempt, exit_code=exit_code, expect_ok=expect_ok)
        except subprocess.TimeoutExpired as exc:
            last_stdout = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            last_stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            exit_code = -2
            expect_ok = False
            warn("execute_timeout", task_id=spec.id, decision_id=did, timeout_sec=spec.timeout_sec)
        except OSError as exc:
            last_stderr = str(exc)
            exit_code = -3
            expect_ok = False
            error("execute_os_error", task_id=spec.id, decision_id=did, error=str(exc))

        if attempt < max_attempt and spec.retry_delay_sec > 0:
            time.sleep(spec.retry_delay_sec)

    finished = now_cst()
    success = exit_code == 0 and expect_ok
    result = RunResult(
        task_id=spec.id,
        decision_id=did,
        status="ok" if success else "fail",
        started_at=iso(started),
        finished_at=iso(finished),
        duration_sec=round(time.time() - started_ts, 2),
        exit_code=exit_code,
        expect_ok=expect_ok,
        stdout_tail=_tail(last_stdout),
        stderr_tail=_tail(last_stderr),
        error="" if success else (f"exit={exit_code}, expect_ok={expect_ok}, stderr={_tail(last_stderr)[:200]}"),
        attempt=attempt,
        missed=missed,
    )
    storage.write_result(result)

    if spec.notify and (spec.notify_level == "all" or (spec.notify_level == "fail" and not success)):
        storage.append_notice(_make_notice(spec, result))

    info("execute_done", task_id=spec.id, decision_id=did, status=result.status,
         duration_sec=result.duration_sec, attempt=attempt)
    return result
