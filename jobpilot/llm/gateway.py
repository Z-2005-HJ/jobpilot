"""统一 LLM 网关：结构化输出、指数退避、schema 校验、成本记账、PII 中间件。"""

from __future__ import annotations

import asyncio
import json
import time
from typing import TypeVar

import structlog
from pydantic import BaseModel, ValidationError

from jobpilot.config import LLMSettings, get_settings
from jobpilot.db.base import session_scope
from jobpilot.db.models import LlmCall
from jobpilot.domain.errors import LLMContractError
from jobpilot.domain.pii import PIIVault
from jobpilot.llm.pii import mask_messages
from jobpilot.llm.prompts import Msg
from jobpilot.llm.providers import (
    MockProvider,
    OpenAICompatibleProvider,
    Provider,
    extract_json,
)
from jobpilot.llm.schemas import LLMResult

T = TypeVar("T", bound=BaseModel)

log = structlog.get_logger(__name__)

# 每 1K token 的人民币参考价（仅用于本地成本归因，可按需调整）
TIER_PRICE: dict[str, float] = {"heavy": 0.03, "standard": 0.008, "light": 0.002}
TIER_MODEL_FIELD: dict[str, str] = {
    "heavy": "model_heavy",
    "standard": "model_standard",
    "light": "model_light",
}


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def build_provider(settings: LLMSettings) -> Provider:
    if settings.provider == "mock":
        return MockProvider()
    if settings.provider in ("openai", "openai_compatible"):
        return OpenAICompatibleProvider(settings.base_url, settings.api_key)
    raise ValueError(f"unknown llm provider: {settings.provider}")


class Gateway:
    def __init__(
        self,
        settings: LLMSettings | None = None,
        provider: Provider | None = None,
        vault: PIIVault | None = None,
    ) -> None:
        self.settings = settings or get_settings().llm
        self.provider = provider or build_provider(self.settings)
        self.vault = vault or PIIVault()

    async def complete(
        self,
        *,
        tier: str,
        schema: type[T],
        messages: list[Msg],
        trace_id: str,
        stage: str,
        prompt_version: str,
        max_retries: int = 3,
        job_id: str | None = None,
    ) -> LLMResult[T]:
        if tier not in TIER_MODEL_FIELD:
            raise ValueError(f"unknown tier: {tier}")
        model = str(getattr(self.settings, TIER_MODEL_FIELD[tier]))
        masked = mask_messages(messages, self.vault)
        last_raw = ""
        last_error: Exception | None = None

        for attempt in range(max_retries + 1):
            started = time.perf_counter()
            try:
                raw = await self.provider.complete(
                    model, masked, prompt_version.split("@")[0], self.settings.timeout_seconds
                )
                last_raw = raw
                payload = json.loads(extract_json(raw))
                value = schema.model_validate(payload)
            except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                last_error = exc
                latency = (time.perf_counter() - started) * 1000
                self._record(
                    trace_id=trace_id,
                    job_id=job_id,
                    stage=stage,
                    model=model,
                    prompt_version=prompt_version,
                    tokens_in=_estimate_tokens("".join(m.content for m in masked)),
                    tokens_out=_estimate_tokens(last_raw),
                    latency_ms=latency,
                    status="schema_error",
                    raw_output=last_raw,
                )
                log.warning(
                    "llm_schema_invalid",
                    trace_id=trace_id,
                    stage=stage,
                    attempt=attempt,
                    error=str(exc)[:300],
                )
                if attempt < max_retries:
                    await asyncio.sleep(self.settings.backoff_base_seconds * (2**attempt))
                    continue
                raise LLMContractError(
                    f"LLM output failed schema validation after {max_retries + 1} attempts: {exc}",
                    raw_output=last_raw,
                    trace_id=trace_id,
                ) from last_error

            latency = (time.perf_counter() - started) * 1000
            tokens_in = _estimate_tokens("".join(m.content for m in masked))
            tokens_out = _estimate_tokens(raw)
            cost = (tokens_in + tokens_out) / 1000 * TIER_PRICE[tier]
            self._record(
                trace_id=trace_id,
                job_id=job_id,
                stage=stage,
                model=model,
                prompt_version=prompt_version,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                latency_ms=latency,
                status="ok",
                raw_output="",
                cost=cost,
            )
            return LLMResult[T](
                value=value,
                model=model,
                prompt_version=prompt_version,
                trace_id=trace_id,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                cost_cny=cost,
                latency_ms=latency,
                raw_output=raw,
            )

        raise LLMContractError("unreachable", raw_output=last_raw, trace_id=trace_id)

    def complete_sync(
        self,
        *,
        tier: str,
        schema: type[T],
        messages: list[Msg],
        trace_id: str,
        stage: str,
        prompt_version: str,
        max_retries: int = 3,
        job_id: str | None = None,
    ) -> LLMResult[T]:
        """同步包装：供 CLI / 同步业务调用。"""
        return asyncio.run(
            self.complete(
                tier=tier,
                schema=schema,
                messages=messages,
                trace_id=trace_id,
                stage=stage,
                prompt_version=prompt_version,
                max_retries=max_retries,
                job_id=job_id,
            )
        )

    @staticmethod
    def _record(
        *,
        trace_id: str,
        job_id: str | None,
        stage: str,
        model: str,
        prompt_version: str,
        tokens_in: int,
        tokens_out: int,
        latency_ms: float,
        status: str,
        raw_output: str,
        cost: float | None = None,
    ) -> None:
        cost_cny = cost if cost is not None else (tokens_in + tokens_out) / 1000 * 0.008
        with session_scope() as session:
            session.add(
                LlmCall(
                    trace_id=trace_id,
                    job_id=job_id,
                    stage=stage,
                    model=model,
                    prompt_version=prompt_version,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    cost_cny=cost_cny,
                    latency_ms=latency_ms,
                    status=status,
                    raw_output=raw_output,
                )
            )


_gateway: Gateway | None = None


def get_gateway() -> Gateway:
    global _gateway
    if _gateway is None:
        _gateway = Gateway()
    return _gateway


def reset_gateway() -> None:
    global _gateway
    _gateway = None
