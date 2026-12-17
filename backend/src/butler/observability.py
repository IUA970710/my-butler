"""可观测性：结构化日志 + 决策ID全链路埋点。"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from typing import Any

from .models import iso, now_cst

LEVELS = {"DEBUG": 10, "INFO": 20, "WARN": 30, "ERROR": 40}
_MIN_LEVEL = 20


def configure(level: str = "INFO") -> None:
    global _MIN_LEVEL
    _MIN_LEVEL = LEVELS.get(level.upper(), 20)


def log(log_level: str, event: str, **fields: Any) -> None:
    """输出单行 JSON 日志，决策ID由调用方显式传入，保证链路可追踪。

    内部参数命名 log_level，避免与业务字段 level（通知级别）冲突。
    """
    if LEVELS.get(log_level, 20) < _MIN_LEVEL:
        return
    record = {
        "ts": iso(now_cst()),
        "level": log_level,
        "event": event,
        **fields,
    }
    print(json.dumps(record, ensure_ascii=False, default=str), file=sys.stdout, flush=True)


def debug(event: str, **fields: Any) -> None:
    log("DEBUG", event, **fields)


def info(event: str, **fields: Any) -> None:
    log("INFO", event, **fields)


def warn(event: str, **fields: Any) -> None:
    log("WARN", event, **fields)


def error(event: str, **fields: Any) -> None:
    log("ERROR", event, **fields)
