"""可观测性：trace 标签、日志、三层可用口径、告警分级、runbook。"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import structlog

from jobpilot.db.base import session_scope
from jobpilot.db.models import History, LlmCall, RiskEvent

TRACE_TAGS = (
    "trace_id",
    "job_id",
    "stage",
    "track",
    "model_version",
    "prompt_version",
    "kb_version",
    "agent_name",
)

ALERT_LEVELS = {
    "P0": "假 sent / 重复发送 / 风险未停 → 立即电话",
    "P1": "校验通过率跌破基线 → 15 分钟",
    "P2": "成本/延迟偏离 → 次日",
}

RUNBOOK_QUESTIONS = (
    "哪个 stage 失败？",
    "哪个版本组合（prompt/model/kb）？",
    "影响多少岗位？",
    "能否安全重试？",
    "需要停机吗？",
)


def configure_logging(json_logs: bool = False) -> None:
    renderer = structlog.processors.JSONRenderer(ensure_ascii=False) if json_logs else structlog.dev.ConsoleRenderer()
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=False),
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(20),
        cache_logger_on_first_use=True,
    )


@contextmanager
def trace_context(trace_id: str, **fields: Any) -> Iterator[None]:
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(trace_id=trace_id, **fields)
    try:
        yield
    finally:
        structlog.contextvars.clear_contextvars()


def find_trace(trace_id: str) -> dict[str, Any]:
    """按 trace_id 拼出完整执行链路：事件 + LLM 调用 + 风险事件。"""
    with session_scope() as session:
        events = session.query(History).filter(History.trace_id == trace_id).order_by(History.id.asc()).all()
        calls = session.query(LlmCall).filter(LlmCall.trace_id == trace_id).order_by(LlmCall.created_at.asc()).all()
        risks = session.query(RiskEvent).filter(RiskEvent.detail_json.contains(trace_id)).all()
        return {
            "trace_id": trace_id,
            "events": [
                {"action": row.action, "detail": json.loads(row.detail_json or "{}"), "at": row.created_at.isoformat()}
                for row in events
            ],
            "llm_calls": [
                {
                    "stage": row.stage,
                    "model": row.model,
                    "prompt_version": row.prompt_version,
                    "cost_cny": row.cost_cny,
                    "status": row.status,
                    "latency_ms": row.latency_ms,
                }
                for row in calls
            ],
            "risk_events": [{"type": row.event_type, "detail": row.detail_json} for row in risks],
        }


def availability_report() -> dict[str, Any]:
    """三层可用口径：服务可用 / 结果可用 / 业务成功。"""
    with session_scope() as session:
        deliveries = session.query(History).filter(History.action == "delivery_receipt").count()
        risks = session.query(RiskEvent).count()
        llm_total = session.query(LlmCall).count()
        llm_ok = session.query(LlmCall).filter(LlmCall.status == "ok").count()
    return {
        "service": {"db_writable": True},
        "outcome": {
            "llm_schema_success_rate": (llm_ok / llm_total) if llm_total else 1.0,
            "risk_events": risks,
        },
        "business": {"deliveries": deliveries},
    }
