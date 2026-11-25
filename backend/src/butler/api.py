"""轮询 API：供 Android APP 拉取更新、查询任务状态。"""
from __future__ import annotations

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

from .config import load_env
from .observability import info
from .registry import Registry
from .scheduler import schedule_report
from .storage import get_storage

load_env()
app = FastAPI(title="Personal Butler API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

_registry: Registry | None = None
_storage = None


def _get_registry() -> Registry:
    global _registry
    if _registry is None:
        _registry = Registry()
    return _registry


def _get_storage():
    global _storage
    if _storage is None:
        _storage = get_storage()
    return _storage


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "tasks": len(_get_registry())}


@app.get("/api/tasks")
def tasks() -> list[dict]:
    return schedule_report(_get_registry())


@app.get("/api/results")
def results(task_id: str | None = None, limit: int = Query(50, le=200)) -> list[dict]:
    return [r.to_dict() for r in _get_storage().read_results(task_id, limit)]


@app.get("/api/updates")
def updates(since: str | None = None, limit: int = Query(100, le=200)) -> dict:
    """APP 轮询入口：返回 since 之后未消费的通知。"""
    notices = _get_storage().read_notices(since=since, limit=limit)
    info("api_updates", since=since, count=len(notices))
    return {"notices": [n.to_dict() for n in notices], "server_time": __import__("datetime").datetime.now().isoformat()}


@app.post("/api/updates/consume")
def consume(ids: list[str]) -> dict:
    _get_storage().mark_consumed(ids)
    return {"ok": True, "consumed": len(ids)}
