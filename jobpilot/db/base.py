"""数据库连接与会话管理：单写线程、进程重启后状态一致。"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from jobpilot.config import get_settings
from jobpilot.db.models import Base

_lock = threading.Lock()
_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def configure(db_url: str | None = None) -> Engine:
    """构造（或重建）引擎。测试可传入 sqlite:///:memory: 或临时文件。"""
    global _engine, _factory
    with _lock:
        url = db_url or get_settings().db_url
        connect_args: dict[str, Any] = {}
        if url.startswith("sqlite"):
            connect_args["check_same_thread"] = False
            if ":memory:" not in url:
                raw = url.split("sqlite:///", 1)[-1]
                Path(raw).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(url, connect_args=connect_args, future=True)
        _factory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
        return _engine


def get_engine() -> Engine:
    if _engine is None:
        return configure()
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _factory is None:
        configure()
    assert _factory is not None
    return _factory


@contextmanager
def session_scope() -> Iterator[Session]:
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db(db_url: str | None = None) -> None:
    engine = configure(db_url) if db_url else get_engine()
    Base.metadata.create_all(engine)


def reset_engine() -> None:
    """测试辅助：丢弃当前引擎。"""
    global _engine, _factory
    _engine = None
    _factory = None
