"""失败分类与三张版本表查询（L25）。"""

from __future__ import annotations

from datetime import timedelta

from jobpilot.db.base import session_scope
from jobpilot.db.models import FailureRecord, KbVersion, ModelVersion, PromptVersion
from jobpilot.domain.clock import today_shanghai

FAILURE_LAYERS = ("intent", "slot", "memory", "retrieval", "tool", "generation")


def record_failure(layer: str, detail: str, priority: str = "P2", trace_id: str = "") -> str:
    if layer not in FAILURE_LAYERS:
        raise ValueError(f"invalid failure layer: {layer}")
    with session_scope() as session:
        row = FailureRecord(layer=layer, priority=priority, detail=detail, trace_id=trace_id)
        session.add(row)
        session.flush()
        return row.id


def failure_trend(days: int = 7) -> dict[str, int]:
    since = today_shanghai() - timedelta(days=days)
    with session_scope() as session:
        rows = session.query(FailureRecord).all()
        counts = {layer: 0 for layer in FAILURE_LAYERS}
        for row in rows:
            if row.created_at.date() >= since:
                counts[row.layer] = counts.get(row.layer, 0) + 1
        return counts


def register_versions(
    prompt_id: str | None = None,
    prompt_version: str | None = None,
    model_id: str | None = None,
    model_version: str | None = None,
    kb_id: str | None = None,
    kb_version: str | None = None,
    eval_run_id: str = "",
) -> dict[str, str]:
    """任何变更必须联动三张版本表（REQ-S9-07）。"""
    with session_scope() as session:
        if prompt_id and prompt_version:
            session.add(
                PromptVersion(
                    prompt_id=prompt_id,
                    version=prompt_version,
                    hash=f"{prompt_id}:{prompt_version}",
                    eval_run_id=eval_run_id,
                )
            )
        if model_id and model_version:
            session.add(ModelVersion(model_id=model_id, version=model_version, provider="local"))
        if kb_id and kb_version:
            session.add(
                KbVersion(kb_id=kb_id, version=kb_version, effective_date=today_shanghai().isoformat(), source="builtin")
            )
    return {"prompt": prompt_version or "", "model": model_version or "", "kb": kb_version or ""}


def version_alignment() -> dict[str, list[str]]:
    with session_scope() as session:
        prompts = [f"{row.prompt_id}@{row.version}" for row in session.query(PromptVersion).all()]
        models = [f"{row.model_id}@{row.version}" for row in session.query(ModelVersion).all()]
        kbs = [f"{row.kb_id}@{row.version}" for row in session.query(KbVersion).all()]
        return {"prompt": prompts, "model": models, "kb": kbs}
