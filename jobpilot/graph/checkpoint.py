"""Checkpointer 选型：SQLite 持久化，thread_id = job_id。"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import structlog
from langgraph.checkpoint.memory import InMemorySaver

log = structlog.get_logger(__name__)

THREAD_ID_RULE = "thread_id = job_id；跨天等待用户改稿/回复时用同一 thread_id 恢复"


def build_checkpointer(db_path: str | Path | None = None) -> Any:
    """优先 SQLite；不可用时显式记录原因并退回内存（仅测试/演示）。"""
    if db_path is None:
        return InMemorySaver()
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver

        conn = sqlite3.connect(str(path), check_same_thread=False)
        return SqliteSaver(conn)
    except Exception as exc:  # 环境缺失时必须留痕，不得静默
        log.warning("sqlite_checkpointer_unavailable", path=str(path), error=str(exc))
        return InMemorySaver()


def thread_config(job_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": job_id}}
