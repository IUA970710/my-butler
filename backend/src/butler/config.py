"""配置加载：读取 .env 与任务注册表，注入环境变量。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

_ENV_VAR = re.compile(r"\$\{([A-Z0-9_]+)\}")


def load_env(env_path: str | Path | None = None) -> None:
    """加载 .env 到 os.environ（不覆盖已有值）。"""
    try:
        from dotenv import load_dotenv
        load_dotenv(env_path, override=False)
    except ImportError:
        if env_path and Path(env_path).exists():
            for line in Path(env_path).read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def expand(value: Any) -> Any:
    """递归展开 ${VAR} 占位符；缺失变量保留原样并告警。"""
    if isinstance(value, str):
        def repl(m: re.Match) -> str:
            name = m.group(1)
            val = os.environ.get(name)
            if val is None:
                return m.group(0)
            return val
        return _ENV_VAR.sub(repl, value)
    if isinstance(value, list):
        return [expand(v) for v in value]
    if isinstance(value, dict):
        return {k: expand(v) for k, v in value.items()}
    return value


def project_root() -> Path:
    """backend 目录的绝对路径。"""
    return Path(__file__).resolve().parents[2]


def load_tasks_config(path: str | Path | None = None) -> dict[str, Any]:
    p = Path(path) if path else project_root() / "config" / "tasks.json"
    raw = json.loads(p.read_text(encoding="utf-8"))
    return expand(raw)


def setting(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)
