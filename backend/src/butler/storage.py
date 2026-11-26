"""存储层：本地 JSON 与 GitHub JSON 双后端，接口一致。

本地模式：数据写到 DATA_DIR，APP 通过轮询 API 读取。
GitHub 模式：数据提交到私有仓库，APP 通过 GitHub API 读取。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Protocol

from .models import Notice, RunResult
from .observability import info, warn

MAX_NOTICES = 500


def _read_json(path: Path, default: Any) -> Any:
    """读 JSON；缺文件或坏数据按 default 兜底（历史文件容错）。"""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, data: Any, *, indent: int | None = None) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=indent), encoding="utf-8")


class Storage(Protocol):
    def write_result(self, result: RunResult) -> None: ...
    def read_results(self, task_id: str | None = None, limit: int = 50) -> list[RunResult]: ...
    def append_notice(self, notice: Notice) -> None: ...
    def read_notices(self, since: str | None = None, limit: int = 100) -> list[Notice]: ...
    def mark_consumed(self, notice_ids: list[str]) -> None: ...


class LocalStorage:
    def __init__(self, data_dir: str | Path | None = None):
        self.root = Path(data_dir or os.environ.get("DATA_DIR", "./data")).resolve()
        self.runs_dir = self.root / "runs"
        self.notices_file = self.root / "notifications" / "notices.json"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.notices_file.parent.mkdir(parents=True, exist_ok=True)
        if not self.notices_file.exists():
            _write_json(self.notices_file, [])

    def _result_path(self, task_id: str) -> Path:
        return self.runs_dir / f"{task_id}.jsonl"

    def write_result(self, result: RunResult) -> None:
        with self._result_path(result.task_id).open("a", encoding="utf-8") as f:
            f.write(json.dumps(result.to_dict(), ensure_ascii=False) + "\n")
        info("result_written", task_id=result.task_id, decision_id=result.decision_id, status=result.status)

    def read_results(self, task_id: str | None = None, limit: int = 50) -> list[RunResult]:
        files = [self._result_path(task_id)] if task_id else sorted(self.runs_dir.glob("*.jsonl"))
        rows: list[RunResult] = []
        for p in files:
            if not p.exists():
                continue
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rows.append(RunResult.from_dict(json.loads(line)))
        rows.sort(key=lambda r: r.started_at, reverse=True)
        return rows[:limit]

    def append_notice(self, notice: Notice) -> None:
        notices = self._read_notices_raw()
        notices.append(notice.to_dict())
        notices = notices[-MAX_NOTICES:]
        _write_json(self.notices_file, notices, indent=2)
        info("notice_written", notice_id=notice.id, task_id=notice.task_id, level=notice.level)

    def _read_notices_raw(self) -> list[dict[str, Any]]:
        return _read_json(self.notices_file, [])

    def read_notices(self, since: str | None = None, limit: int = 100) -> list[Notice]:
        rows = [Notice.from_dict(d) for d in self._read_notices_raw()]
        if since:
            rows = [n for n in rows if n.created_at > since and not n.consumed]
        return rows[-limit:]

    def mark_consumed(self, notice_ids: list[str]) -> None:
        ids = set(notice_ids)
        rows = self._read_notices_raw()
        for row in rows:
            if row.get("id") in ids:
                row["consumed"] = True
        _write_json(self.notices_file, rows, indent=2)


class GitHubStorage(LocalStorage):
    """先本地落盘，再由 CI 提交到仓库；APP 侧通过 GitHub API 读取。

    这样即使 GitHub API 限流，本地也有完整记录，不丢数据。
    """

    def __init__(self, data_dir: str | Path | None = None):
        super().__init__(data_dir)
        self.repo = os.environ.get("GITHUB_REPO", "")
        self.branch = os.environ.get("GITHUB_BRANCH", "main")
        self.token = os.environ.get("GITHUB_TOKEN", "")
        if not self.repo and not os.environ.get("GITHUB_ACTIONS"):
            warn("github_storage_missing_repo", hint="set GITHUB_REPO or run in Actions")

    def push(self) -> bool:
        """由 workflow 调用 git commit/push，这里只做预检。"""
        if not self.repo:
            warn("github_push_skipped", reason="no repo configured")
            return False
        info("github_push_ready", repo=self.repo, branch=self.branch, data_dir=str(self.root))
        return True


def get_storage() -> Storage:
    backend = os.environ.get("STORAGE_BACKEND", "local").lower()
    if backend == "github":
        return GitHubStorage()
    return LocalStorage()
