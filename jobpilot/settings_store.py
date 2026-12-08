"""设置中心：读写本机 config.yaml，敏感值只落盘不回显。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from jobpilot.config import get_settings
from jobpilot.llm.gateway import build_provider
from jobpilot.llm.prompts import Msg

ProviderName = Literal["mock", "openai", "openai_compatible"]


def config_path() -> Path:
    return Path(os.environ.get("JOBPILOT_CONFIG_FILE", "config.yaml"))


def masked_secret(value: str) -> str:
    """只回显尾部 4 位，避免真实密钥进入页面与日志。"""
    if not value:
        return "未设置"
    if len(value) <= 8:
        return "••••••••"
    return f"••••••••{value[-4:]}"


def has_env_overrides() -> bool:
    return any(key.startswith("JOBPILOT_") and key != "JOBPILOT_CONFIG_FILE" for key in os.environ)


class SettingsUpdate(BaseModel):
    """设置页提交边界：所有可调项在写盘前统一校验。"""

    provider: ProviderName = "mock"
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    clear_api_key: bool = False
    model_heavy: str = "gpt-4o"
    model_standard: str = "gpt-4o-mini"
    model_light: str = "gpt-4o-mini"
    max_retries: int = Field(default=3, ge=1, le=6)
    backoff_base_seconds: float = Field(default=0.05, ge=0, le=5)
    timeout_seconds: float = Field(default=60, ge=5, le=300)

    daily_cap: int = Field(default=15, ge=1, le=100)
    min_interval_seconds: int = Field(default=90, ge=30, le=600)
    window_start: str = "09:00"
    window_end: str = "21:00"
    rest_days: list[int] = Field(default_factory=lambda: [0])
    max_consecutive_failures: int = Field(default=2, ge=1, le=10)

    collect_max_pages: int = Field(default=3, ge=1, le=10)
    inter_page_delay_seconds: float = Field(default=3.0, ge=0, le=60)
    chrome_port: int = Field(default=9222, ge=1024, le=65535)
    chrome_profile_dir: str = "./data/chrome-profile"

    office_soffice_path: str = ""
    max_auto_fix: int = Field(default=3, ge=0, le=10)

    @field_validator("rest_days")
    @classmethod
    def _valid_rest_days(cls, value: list[int]) -> list[int]:
        days = sorted({day for day in value if 0 <= day <= 6})
        return days

    @field_validator("window_start", "window_end")
    @classmethod
    def _valid_time(cls, value: str) -> str:
        parts = value.strip().split(":")
        if len(parts) != 2 or not all(part.isdigit() for part in parts):
            raise ValueError("时间格式应为 HH:MM")
        hour, minute = int(parts[0]), int(parts[1])
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError("时间超出范围")
        return f"{hour:02d}:{minute:02d}"

    @model_validator(mode="after")
    def _valid_window(self) -> SettingsUpdate:
        if self.window_end <= self.window_start:
            raise ValueError("结束时间必须晚于开始时间，本系统不支持跨天窗口")
        return self


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(update: SettingsUpdate) -> Path:
    """把设置写入 config.yaml；保留未在本页暴露的其他键。"""
    path = config_path()
    data = _read_yaml(path)
    llm_raw = data.get("llm")
    existing_llm: dict[str, Any] = llm_raw if isinstance(llm_raw, dict) else {}
    api_key = update.api_key.strip()
    if not api_key and not update.clear_api_key:
        api_key = str(existing_llm.get("api_key") or "")

    llm = {
        "provider": update.provider,
        "base_url": update.base_url.strip(),
        "api_key": api_key,
        "model_heavy": update.model_heavy.strip(),
        "model_standard": update.model_standard.strip(),
        "model_light": update.model_light.strip(),
        "max_retries": update.max_retries,
        "backoff_base_seconds": update.backoff_base_seconds,
        "timeout_seconds": update.timeout_seconds,
    }
    send = {
        "daily_cap": update.daily_cap,
        "min_interval_seconds": update.min_interval_seconds,
        "window_start": update.window_start,
        "window_end": update.window_end,
        "rest_days": update.rest_days,
        "max_consecutive_failures": update.max_consecutive_failures,
    }
    collect = {
        "max_pages": update.collect_max_pages,
        "inter_page_delay_seconds": update.inter_page_delay_seconds,
    }
    chrome = {
        "port": update.chrome_port,
        "profile_dir": update.chrome_profile_dir.strip(),
    }
    render_raw = data.get("render")
    render: dict[str, Any] = render_raw if isinstance(render_raw, dict) else {}
    render.update(
        {
            "office_soffice_path": update.office_soffice_path.strip(),
            "max_auto_fix": update.max_auto_fix,
        }
    )
    data.update({"llm": llm, "send": send, "collect": collect, "chrome": chrome, "render": render})

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    tmp.replace(path)
    return path


async def test_llm_connection() -> tuple[bool, str]:
    """用当前生效配置做一次最小调用；失败只返回错误类别，不泄露密钥。"""
    cfg = get_settings().llm
    try:
        provider = build_provider(cfg)
        raw = await provider.complete(
            cfg.model_light,
            [Msg(role="user", content='只回复这个 JSON，不要解释：{"ok": true}')],
            "ping",
            timeout=min(cfg.timeout_seconds, 20),
        )
    except Exception as exc:  # 网络/鉴权错误统一转为可读提示
        return False, f"连接失败：{type(exc).__name__}: {str(exc)[:120]}"
    if not raw.strip():
        return False, "连接失败：模型返回为空"
    return True, f"连接成功 · {cfg.provider} · {cfg.model_light}"
