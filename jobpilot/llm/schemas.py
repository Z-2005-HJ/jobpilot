"""LLM 输出 schema 与结果封装。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeVar

from pydantic import BaseModel

from jobpilot.domain.types import Question

T = TypeVar("T", bound=BaseModel)


class LLMResult(BaseModel, Generic[T]):  # type: ignore[misc]
    value: T
    model: str = ""
    prompt_version: str = ""
    trace_id: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost_cny: float = 0.0
    latency_ms: float = 0.0
    raw_output: str = ""


class CapabilityItem(BaseModel):
    name: str
    level: str = "missing"  # have / partial / missing
    fact_ids: list[str] = []
    no_fact: bool = False


class CapabilityDraft(BaseModel):
    role_class: str = "tech"
    items: list[CapabilityItem] = []


class GreetingDraft(BaseModel):
    text: str = ""


class ReplyClassDraft(BaseModel):
    classification: str = "hr_reply"
    reason: str = ""


class QuestionDraft(BaseModel):
    questions: list[Question] = []


@dataclass(frozen=True)
class TokenUsage:
    tokens_in: int
    tokens_out: int
    cost_cny: float
