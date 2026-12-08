"""设置中心路由：模型 API、投递节奏、采集与浏览器参数。"""

from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import ValidationError
from starlette.datastructures import FormData

from jobpilot.config import get_settings, reset_settings
from jobpilot.domain.events import record
from jobpilot.llm.gateway import reset_gateway
from jobpilot.settings_store import (
    ProviderName,
    SettingsUpdate,
    config_path,
    has_env_overrides,
    masked_secret,
    save_settings,
    test_llm_connection,
)
from jobpilot.web.common import render

router = APIRouter()

PROVIDER_PRESETS = [
    {"id": "openai", "name": "OpenAI", "base_url": "https://api.openai.com/v1", "models": ["gpt-4o", "gpt-4o-mini"]},
    {"id": "deepseek", "name": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "models": ["deepseek-chat", "deepseek-reasoner"]},
    {"id": "dashscope", "name": "通义千问", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "models": ["qwen-plus", "qwen-max"]},
    {"id": "zhipu", "name": "智谱 GLM", "base_url": "https://open.bigmodel.cn/api/paas/v4", "models": ["glm-4-plus", "glm-4-flash"]},
    {"id": "ollama", "name": "本地 Ollama", "base_url": "http://127.0.0.1:11434/v1", "models": ["qwen2.5:7b"]},
]


def _int_field(form: FormData, name: str, default: int) -> int:
    raw = form.get(name, default)
    try:
        return int(str(raw))
    except (TypeError, ValueError):
        return -1


def _float_field(form: FormData, name: str, default: float) -> float:
    raw = form.get(name, default)
    try:
        return float(str(raw))
    except (TypeError, ValueError):
        return -1.0


def _text_field(form: FormData, name: str, default: str = "") -> str:
    raw = form.get(name, default)
    return str(raw).strip()


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, saved: int = 0, error: str = "") -> HTMLResponse:
    cfg = get_settings()
    return render(
        request,
        "settings.html",
        active="settings",
        cfg=cfg,
        api_key_masked=masked_secret(cfg.llm.api_key),
        config_file=str(config_path()),
        env_override=has_env_overrides(),
        presets=PROVIDER_PRESETS,
        saved=bool(saved),
        error=error,
    )


@router.post("/settings")
async def settings_save(request: Request) -> RedirectResponse:
    form = await request.form()
    rest_days = [int(str(value)) for value in form.getlist("rest_days") if str(value).isdigit()]
    try:
        update = SettingsUpdate(
            provider=cast(ProviderName, _text_field(form, "provider", "mock")),
            base_url=_text_field(form, "base_url", "https://api.openai.com/v1"),
            api_key=_text_field(form, "api_key"),
            clear_api_key=form.get("clear_api_key") is not None,
            model_heavy=_text_field(form, "model_heavy", "gpt-4o"),
            model_standard=_text_field(form, "model_standard", "gpt-4o-mini"),
            model_light=_text_field(form, "model_light", "gpt-4o-mini"),
            max_retries=_int_field(form, "max_retries", 3),
            backoff_base_seconds=_float_field(form, "backoff_base_seconds", 0.05),
            timeout_seconds=_float_field(form, "timeout_seconds", 60.0),
            daily_cap=_int_field(form, "daily_cap", 15),
            min_interval_seconds=_int_field(form, "min_interval_seconds", 90),
            window_start=_text_field(form, "window_start", "09:00"),
            window_end=_text_field(form, "window_end", "21:00"),
            rest_days=rest_days,
            max_consecutive_failures=_int_field(form, "max_consecutive_failures", 2),
            collect_max_pages=_int_field(form, "collect_max_pages", 3),
            inter_page_delay_seconds=_float_field(form, "inter_page_delay_seconds", 3.0),
            chrome_port=_int_field(form, "chrome_port", 9222),
            chrome_profile_dir=_text_field(form, "chrome_profile_dir", "./data/chrome-profile"),
            office_soffice_path=_text_field(form, "office_soffice_path"),
            max_auto_fix=_int_field(form, "max_auto_fix", 3),
        )
    except ValidationError as exc:
        errors = exc.errors()
        loc = (errors[0].get("loc") or ("form",)) if errors else ("form",)
        record(None, "settings_rejected", {"field": str(loc[0])})
        return RedirectResponse("/settings?error=invalid", status_code=303)

    path = save_settings(update)
    reset_settings()
    reset_gateway()
    record(
        None,
        "settings_saved",
        {"sections": ["llm", "send", "collect", "chrome", "render"], "config": path.name},
    )
    return RedirectResponse("/settings?saved=1", status_code=303)


@router.post("/settings/test")
async def settings_test() -> JSONResponse:
    ok, message = await test_llm_connection()
    return JSONResponse({"ok": ok, "message": message})
