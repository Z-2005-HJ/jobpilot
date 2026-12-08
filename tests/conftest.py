"""pytest 公共夹具：每个测试独立 SQLite 临时库。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture()
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("JOBPILOT_DB_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("JOBPILOT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("JOBPILOT_CONFIG_FILE", str(tmp_path / "missing.yaml"))
    from jobpilot.config import reset_settings
    from jobpilot.db.base import init_db, reset_engine
    from jobpilot.llm.gateway import reset_gateway

    reset_settings()
    reset_engine()
    reset_gateway()
    init_db()
    yield tmp_path
    reset_engine()
    reset_settings()
    reset_gateway()
