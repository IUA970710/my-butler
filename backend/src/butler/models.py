"""数据模型：任务定义、执行记录、通知事件。"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

# 统一来源：既有 `from .models import CST/iso/now_cst` 的调用方无需改动
from .model_base import DictModel
from .timeutil import CST, iso, now_cst  # noqa: F401  (re-export)


def new_decision_id() -> str:
    """决策ID：一次调度 -> 执行 -> 通知 的唯一追踪键。"""
    return f"{now_cst().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"


@dataclass
class TaskSpec(DictModel):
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
        """任务定义特有的合并语义：先套 defaults，再按 raw 覆盖。"""
        merged = {**defaults}
        merged.update(raw)
        return cls(**{k: v for k, v in merged.items() if k in cls._fields()})


@dataclass
class RunResult(DictModel):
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


@dataclass
class Notice(DictModel):
    """供 APP 轮询的通知事件。"""
    id: str
    decision_id: str
    task_id: str
    title: str
    body: str
    level: str  # info | warn | error
    created_at: str
    consumed: bool = False
