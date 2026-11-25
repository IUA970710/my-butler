"""数据模型：任务定义、执行记录、通知事件。"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone, timedelta
from typing import Any

CST = timezone(timedelta(hours=8))


def now_cst() -> datetime:
    return datetime.now(CST)


def new_decision_id() -> str:
    """决策ID：一次调度 -> 执行 -> 通知 的唯一追踪键。"""
    return f"{now_cst().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


@dataclass
class TaskSpec:
    id: str
    name: str
    enabled: bool
    cron: str
    kind: str = "script"
    command: list[str] = field(default_factory=list)
    cwd: str | None = None
    expect: list[str] = field(default_factory=list)
    timeout_sec: int = 600
    retry: int = 1
    retry_delay_sec: int = 20
    grace_min: int = 150
    notify: bool = True
    notify_level: str = "all"
    notify_title: str = ""
    tags: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any], defaults: dict[str, Any]) -> "TaskSpec":
        merged = {**defaults}
        merged.update(raw)
        allowed = {f for f in cls.__dataclass_fields__ if f != "from_dict"}
        return cls(**{k: v for k, v in merged.items() if k in allowed})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunResult:
    task_id: str
    decision_id: str
    status: str  # ok | fail | skipped | running
    started_at: str
    finished_at: str = ""
    duration_sec: float = 0.0
    exit_code: int | None = None
    expect_ok: bool | None = None
    stdout_tail: str = ""
    stderr_tail: str = ""
    error: str = ""
    attempt: int = 1
    missed: bool = False
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "RunResult":
        allowed = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in raw.items() if k in allowed})


@dataclass
class Notice:
    """供 APP 轮询的通知事件。"""
    id: str
    decision_id: str
    task_id: str
    title: str
    body: str
    level: str  # info | warn | error
    created_at: str
    consumed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Notice":
        allowed = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in raw.items() if k in allowed})
