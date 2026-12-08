"""主图：建档→过滤→评分→改稿→确认(interrupt)→投递→监测。

约束：interrupt 之前的节点只读；投递副作用只在 resume 之后执行。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from jobpilot.db.base import session_scope
from jobpilot.db.models import Fact, Job, ResumeVersion, ScoreTrace
from jobpilot.domain.events import record
from jobpilot.domain.filtering import extract_requirements, hard_filter
from jobpilot.domain.types import FilterConfig, JobView, ProfileView, ResumeSpec
from jobpilot.graph.state import JobPilotState
from jobpilot.llm.gateway import Gateway
from jobpilot.llm.tasks import score_job, tailor_resume

DeliverFn = Callable[[str, str], dict[str, Any]]


@dataclass
class GraphDeps:
    gateway: Gateway
    deliver_fn: DeliverFn | None = None
    filter_config: FilterConfig = field(default_factory=FilterConfig)


def _job_view(job: Job) -> JobView:
    return JobView(
        id=job.id,
        title=job.title,
        company=job.company,
        city=job.city,
        salary_raw=job.salary_raw,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        jd_text=job.jd_text,
        track=job.track,
    )


def _profile_view() -> ProfileView:
    from jobpilot.db.models import Profile

    with session_scope() as session:
        row = session.get(Profile, 1)
        if row is None:
            return ProfileView()
        return ProfileView(
            name=row.name,
            phone=row.phone,
            email=row.email,
            city=row.city,
            target_role=row.target_role,
            salary_expect=row.salary_expect,
            availability=row.availability,
            education=row.education,
        )


def load_job_node(state: JobPilotState) -> dict[str, Any]:
    with session_scope() as session:
        job = session.get(Job, state["job_id"])
        if job is None:
            raise ValueError(f"job not found: {state['job_id']}")
        facts = [
            {
                "id": fact.id,
                "module": fact.module,
                "action": fact.action,
                "object": fact.object,
                "scale": fact.scale,
                "period": fact.period,
                "result": fact.result,
                "metric": fact.metric,
                "confirmed": fact.confirmed,
            }
            for fact in session.query(Fact).all()
        ]
        view = _job_view(job).model_dump()
    return {"job": view, "facts": facts, "stage": "S3", "audit": ["job_loaded"]}


def hard_filter_node(state: JobPilotState, cfg: FilterConfig) -> dict[str, Any]:
    job = JobView.model_validate(state["job"])
    req = extract_requirements(job.jd_text)
    result = hard_filter(job, _profile_view(), req, cfg)
    if not result.passed:
        from jobpilot.domain.state_machine import apply_transition

        apply_transition(job.id, "filtered", state.get("trace_id", ""), ",".join(result.reasons))
        record(job.id, "hard_filtered", result.model_dump(), state.get("trace_id", ""))
    return {"filter_result": result.model_dump(), "audit": ["hard_filter"]}


def route_filter(state: JobPilotState) -> str:
    result = state.get("filter_result", {})
    return "score" if result.get("passed") else END


def score_node(state: JobPilotState, gateway: Gateway) -> dict[str, Any]:
    job = JobView.model_validate(state["job"])
    trace = score_job(
        job,
        state.get("facts", []),
        gateway=gateway,
        trace_id=state.get("trace_id", ""),
    )
    with session_scope() as session:
        row = session.get(ScoreTrace, job.id) or ScoreTrace(job_id=job.id)
        row.trace_json = trace.model_dump_json()
        row.prompt_version = trace.prompt_version
        session.add(row)
        job_row = session.get(Job, job.id)
        if job_row is not None:
            job_row.score = trace.total
            job_row.score_trace_id = job.id
    return {
        "score": trace.model_dump(),
        "score_dimensions": {dim.name: dim.model_dump() for dim in trace.dimensions},
        "stage": "S4",
        "audit": ["scored"],
    }


def tailor_node(state: JobPilotState, gateway: Gateway) -> dict[str, Any]:
    job = JobView.model_validate(state["job"])
    base = ResumeSpec.model_validate(state["resume_spec"]) if state.get("resume_spec") else None
    spec = tailor_resume(
        job,
        _profile_view(),
        state.get("facts", []),
        base_spec=base,
        gateway=gateway,
        trace_id=state.get("trace_id", ""),
    )
    with session_scope() as session:
        row = ResumeVersion(
            job_id=job.id,
            template_id=spec.template_id,
            style_json="{}",
            spec_json=spec.model_dump_json(),
            base_version_id=state.get("resume_version_id") or None,
            source_of_edit="ai",
        )
        session.add(row)
        session.flush()
        version_id = row.id
    return {"resume_spec": spec.model_dump(), "resume_version_id": version_id, "audit": ["tailored"]}


def confirm_node(state: JobPilotState) -> dict[str, Any]:
    """纯读展示；真正的发送副作用在 resume 之后的 deliver 节点。"""
    decision = interrupt(
        {
            "type": "confirm_delivery",
            "job_id": state.get("job_id"),
            "score": state.get("score", {}).get("total"),
            "resume_version_id": state.get("resume_version_id"),
        }
    )
    approved = bool(decision.get("approved")) if isinstance(decision, dict) else bool(decision)
    return {"approved": approved, "audit": ["confirmed"]}


def route_confirm(state: JobPilotState) -> str:
    return "deliver" if state.get("approved") else END


def deliver_node(state: JobPilotState, deliver_fn: DeliverFn | None) -> dict[str, Any]:
    job_id = state["job_id"]
    version_id = state.get("resume_version_id", "")
    if deliver_fn is not None:
        result = deliver_fn(job_id, version_id)
    else:
        record(job_id, "delivery_planned", {"resume_version_id": version_id}, state.get("trace_id", ""))
        result = {"status": "planned", "job_id": job_id, "resume_version_id": version_id}
    return {"delivery_result": result, "stage": "S6", "audit": ["delivered"]}


def build_main_graph(deps: GraphDeps, checkpointer: Any = None) -> Any:
    graph = StateGraph(JobPilotState)
    graph.add_node("load_job", load_job_node)
    graph.add_node("filter", lambda state: hard_filter_node(state, deps.filter_config))
    graph.add_node("score", lambda state: score_node(state, deps.gateway))
    graph.add_node("tailor", lambda state: tailor_node(state, deps.gateway))
    graph.add_node("confirm", confirm_node)
    graph.add_node("deliver", lambda state: deliver_node(state, deps.deliver_fn))

    graph.add_edge(START, "load_job")
    graph.add_edge("load_job", "filter")
    graph.add_conditional_edges("filter", route_filter, {"score": "score", END: END})
    graph.add_edge("score", "tailor")
    graph.add_edge("tailor", "confirm")
    graph.add_conditional_edges("confirm", route_confirm, {"deliver": "deliver", END: END})
    graph.add_edge("deliver", END)
    return graph.compile(checkpointer=checkpointer)


def serialize_state(state: JobPilotState) -> str:
    return json.dumps(state, ensure_ascii=False, default=str)
