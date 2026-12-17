"""任务注册表：单一事实来源，新增任务只需加配置。"""
from __future__ import annotations

from typing import Any

from .config import load_tasks_config
from .models import TaskSpec
from .observability import warn


class Registry:
    def __init__(self, raw: dict[str, Any] | None = None):
        data = raw if raw is not None else load_tasks_config()
        self.defaults: dict[str, Any] = data.get("defaults", {})
        self.version = data.get("version", 1)
        self._tasks: dict[str, TaskSpec] = {}
        seen: set[str] = set()
        for item in data.get("tasks", []):
            spec = TaskSpec.from_dict(item, self.defaults)
            if spec.id in seen:
                warn("duplicate_task_id", task_id=spec.id)
                continue
            if not spec.command:
                warn("task_missing_command", task_id=spec.id)
            seen.add(spec.id)
            self._tasks[spec.id] = spec

    def all(self) -> list[TaskSpec]:
        return list(self._tasks.values())

    def enabled(self) -> list[TaskSpec]:
        return [t for t in self._tasks.values() if t.enabled]

    def get(self, task_id: str) -> TaskSpec | None:
        return self._tasks.get(task_id)

    def ids(self) -> list[str]:
        return list(self._tasks.keys())

    def __len__(self) -> int:
        return len(self._tasks)
