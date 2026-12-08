"""State 与 reducer：并行分支写同一 key 必须经 reducer（L03/L04）。"""

from __future__ import annotations

from typing import Annotated, Any, TypedDict


def merge_dicts(left: dict[str, Any] | None, right: dict[str, Any] | None) -> dict[str, Any]:
    merged: dict[str, Any] = dict(left or {})
    merged.update(right or {})
    return merged


def append_list(left: list[Any] | None, right: list[Any] | None) -> list[Any]:
    return list(left or []) + list(right or [])


def merge_audit(left: list[str] | None, right: list[str] | None) -> list[str]:
    merged = list(left or [])
    for item in right or []:
        if item not in merged:
            merged.append(item)
    return merged


class JobPilotState(TypedDict, total=False):
    """从边推导 State；禁止从未被任何边写入的死字段（REQ-S0-07）。"""

    job_id: str
    trace_id: str
    stage: str
    job: dict[str, Any]
    facts: list[dict[str, Any]]
    filter_result: dict[str, Any]
    score: dict[str, Any]
    score_dimensions: Annotated[dict[str, Any], merge_dicts]
    resume_spec: dict[str, Any]
    resume_version_id: str
    approved: bool
    delivery_result: dict[str, Any]
    audit: Annotated[list[str], merge_audit]


class InterviewState(TypedDict, total=False):
    session_id: str
    job_id: str
    round: int
    max_turns: int
    turns: Annotated[list[dict[str, Any]], append_list]
    question: str
    answer: str
    finished: bool
    report: dict[str, Any]
