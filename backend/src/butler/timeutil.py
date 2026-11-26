"""时间工具：统一 CST 时区与 ISO 格式化（core 与脚本层单一来源）。"""
from __future__ import annotations

import datetime as _dt

CST = _dt.timezone(_dt.timedelta(hours=8))


def now_cst() -> _dt.datetime:
    """当前北京时间（带时区）。"""
    return _dt.datetime.now(CST)


def iso(value: _dt.datetime) -> str:
    """统一秒级 ISO 串，避免各处 timespec 不一致。"""
    return value.isoformat(timespec="seconds")


def parse_iso(value: str | None) -> _dt.datetime | None:
    """容错解析 ISO 时间串；空值或非法值返回 None（历史数据兜底）。"""
    if not value:
        return None
    try:
        return _dt.datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None
