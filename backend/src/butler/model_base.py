"""数据模型基类：统一 dataclass 的字典序列化与白名单反序列化。"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any


class DictModel:
    """给 dataclass 提供 to_dict / from_dict。

    from_dict 只接受已知字段，忽略历史 JSON 中的多余键——防止旧数据多字段时抛错。
    子类直接用 `@dataclass class X(DictModel)` 即可，无需重复实现。
    """

    @classmethod
    def _fields(cls) -> set[str]:
        return set(getattr(cls, "__dataclass_fields__", {}))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)  # type: ignore[arg-type]

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DictModel":
        allowed = cls._fields()
        return cls(**{k: v for k, v in raw.items() if k in allowed})  # type: ignore[call-arg]
