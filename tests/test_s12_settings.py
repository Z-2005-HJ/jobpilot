"""设置中心：密钥不回显、保存生效、非法值拒绝、事件不含密钥。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from jobpilot.config import get_settings, reset_settings
from jobpilot.db.base import session_scope
from jobpilot.db.models import History
from jobpilot.llm.gateway import reset_gateway


@pytest.fixture()
def config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "config.yaml"
    monkeypatch.setenv("JOBPILOT_CONFIG_FILE", str(path))
    reset_settings()
    reset_gateway()
    yield path
    reset_settings()
    reset_gateway()


def _form(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "provider": "mock",
        "base_url": "https://api.openai.com/v1",
        "api_key": "",
        "model_heavy": "gpt-4o",
        "model_standard": "gpt-4o-mini",
        "model_light": "gpt-4o-mini",
        "max_retries": "3",
        "backoff_base_seconds": "0.05",
        "timeout_seconds": "60",
        "daily_cap": "15",
        "min_interval_seconds": "90",
        "window_start": "09:00",
        "window_end": "21:00",
        "rest_days": ["0"],
        "max_consecutive_failures": "2",
        "collect_max_pages": "3",
        "inter_page_delay_seconds": "3",
        "chrome_port": "9222",
        "chrome_profile_dir": "./data/chrome-profile",
        "office_soffice_path": "",
        "max_auto_fix": "3",
    }
    data.update(overrides)
    return data


def test_settings_page_masks_api_key(db: Path, config_file: Path) -> None:
    config_file.write_text(
        yaml.safe_dump({"llm": {"provider": "openai", "api_key": "sk-test-1234567890abcd"}}, allow_unicode=True),
        encoding="utf-8",
    )
    reset_settings()
    from jobpilot.web.app import app

    with TestClient(app) as client:
        page = client.get("/settings")
        assert page.status_code == 200
        assert "模型 API" in page.text
        assert "投递节奏" in page.text
        assert "••••••••abcd" in page.text
        assert "sk-test-1234567890abcd" not in page.text


def test_settings_save_persists_and_keeps_existing_key(db: Path, config_file: Path) -> None:
    config_file.write_text(
        yaml.safe_dump({"llm": {"api_key": "sk-keep-12345678"}}, allow_unicode=True), encoding="utf-8"
    )
    reset_settings()
    from jobpilot.web.app import app

    with TestClient(app) as client:
        response = client.post(
            "/settings",
            data=_form(daily_cap="20", min_interval_seconds="120", collect_max_pages="4", rest_days=["5", "6"]),
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert "saved=1" in response.headers["location"]

        status = client.post("/settings/test")
        assert status.status_code == 200
        assert status.json()["ok"] is True

    reset_settings()
    cfg = get_settings()
    assert cfg.send.daily_cap == 20
    assert cfg.send.min_interval_seconds == 120
    assert cfg.send.rest_days == [5, 6]
    assert cfg.collect.max_pages == 4
    assert cfg.llm.api_key == "sk-keep-12345678"

    raw = yaml.safe_load(config_file.read_text(encoding="utf-8"))
    assert raw["send"]["daily_cap"] == 20
    assert raw["send"]["rest_days"] == [5, 6]
    assert raw["collect"]["max_pages"] == 4
    assert raw["llm"]["api_key"] == "sk-keep-12345678"

    with session_scope() as session:
        events = session.query(History).filter(History.action == "settings_saved").all()
        assert events
        assert all("sk-keep" not in (row.detail_json or "") for row in events)


def test_settings_reject_invalid_values(db: Path, config_file: Path) -> None:
    reset_settings()
    from jobpilot.web.app import app

    with TestClient(app) as client:
        bad_cap = client.post("/settings", data=_form(daily_cap="500"), follow_redirects=False)
        assert bad_cap.status_code == 303
        assert "error=invalid" in bad_cap.headers["location"]

        bad_window = client.post(
            "/settings", data=_form(window_start="22:00", window_end="09:00"), follow_redirects=False
        )
        assert bad_window.status_code == 303
        assert "error=invalid" in bad_window.headers["location"]

    assert not config_file.exists() or "daily_cap: 500" not in config_file.read_text(encoding="utf-8")


def test_clear_api_key(db: Path, config_file: Path) -> None:
    config_file.write_text(
        yaml.safe_dump({"llm": {"api_key": "sk-clear-me-1234"}}, allow_unicode=True), encoding="utf-8"
    )
    reset_settings()
    from jobpilot.web.app import app

    with TestClient(app) as client:
        response = client.post("/settings", data=_form(clear_api_key="on"), follow_redirects=False)
        assert response.status_code == 303

    reset_settings()
    assert get_settings().llm.api_key == ""
