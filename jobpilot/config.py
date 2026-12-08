"""统一配置体系：默认值 < config.yaml < 环境变量（JOBPILOT_ 前缀）。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict
from pydantic_settings.sources import YamlConfigSettingsSource


class ChromeSettings(BaseModel):
    port: int = 9222
    profile_dir: str = "./data/chrome-profile"


class LLMSettings(BaseModel):
    provider: str = "mock"
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model_heavy: str = "gpt-4o"
    model_standard: str = "gpt-4o-mini"
    model_light: str = "gpt-4o-mini"
    max_retries: int = 3
    backoff_base_seconds: float = 0.05
    timeout_seconds: float = 60.0


class SendSettings(BaseModel):
    daily_cap: int = 15
    min_interval_seconds: int = 90
    window_start: str = "09:00"
    window_end: str = "21:00"
    rest_days: list[int] = Field(default_factory=lambda: [0])
    max_consecutive_failures: int = 2


class CollectSettings(BaseModel):
    max_pages: int = 3
    inter_page_delay_seconds: float = 3.0


class RenderSettings(BaseModel):
    font_whitelist: list[str] = Field(
        default_factory=lambda: [
            "SimSun",
            "Microsoft YaHei",
            "Arial",
            "Times New Roman",
            "Calibri",
        ]
    )
    office_soffice_path: str = ""
    max_auto_fix: int = 3


class EvalSettings(BaseModel):
    pass_k: int = 3


class SafetySettings(BaseModel):
    official_daily_hard_limit: int = 100


class Settings(BaseSettings):
    """所有配置的唯一入口。"""

    model_config = SettingsConfigDict(
        env_prefix="JOBPILOT_",
        env_nested_delimiter="__",
        extra="ignore",
        yaml_file=os.environ.get("JOBPILOT_CONFIG_FILE", "config.yaml"),
        yaml_file_encoding="utf-8",
    )

    data_dir: str = "./data"
    db_url: str = "sqlite:///./data/jobpilot.db"
    chrome: ChromeSettings = Field(default_factory=ChromeSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    send: SendSettings = Field(default_factory=SendSettings)
    collect: CollectSettings = Field(default_factory=CollectSettings)
    render: RenderSettings = Field(default_factory=RenderSettings)
    eval: EvalSettings = Field(default_factory=EvalSettings)
    safety: SafetySettings = Field(default_factory=SafetySettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # 优先级：显式入参 > 环境变量 > .env > config.yaml > 默认值
        yaml_path = os.environ.get("JOBPILOT_CONFIG_FILE", "config.yaml")
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            YamlConfigSettingsSource(settings_cls, yaml_file=yaml_path),
            file_secret_settings,
        )

    @property
    def data_path(self) -> Path:
        path = Path(self.data_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings() -> None:
    """测试辅助：清空单例。"""
    global _settings
    _settings = None


def load_settings(**overrides: Any) -> Settings:
    """按显式入参构造配置（测试与 CLI 使用）。"""
    global _settings
    _settings = Settings(**overrides)
    return _settings
