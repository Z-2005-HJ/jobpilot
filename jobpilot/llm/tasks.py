"""LLM 任务编排：评分、定制、招呼语、准备包、评分、复盘。

所有任务只使用「已确认」事实；模型输出一律经 schema 校验。
"""

from __future__ import annotations

from typing import Any

from jobpilot.domain.factcheck import assert_no_new_facts
from jobpilot.domain.scoring import build_trace
from jobpilot.domain.types import (
    JobView,
    PrepPackView,
    ProfileView,
    ResumeSpec,
    ScoreDraft,
    ScoreTrace,
)
from jobpilot.llm.gateway import Gateway, get_gateway
from jobpilot.llm.prompts import build_messages, prompt_version
from jobpilot.llm.schemas import CapabilityDraft, GreetingDraft, QuestionDraft


def confirmed_facts(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [fact for fact in facts if bool(fact.get("confirmed", False))]


def score_job(
    job: JobView,
    facts: list[dict[str, Any]],
    *,
    gateway: Gateway | None = None,
    trace_id: str = "",
) -> ScoreTrace:
    usable = confirmed_facts(facts)
    data: dict[str, Any] = {
        "job_id": job.id,
        "title": job.title,
        "company": job.company,
        "jd_text": job.jd_text,
        "jd_items": [line for line in job.jd_text.splitlines() if line.strip()][:8],
        "skills": list({skill for f in usable for skill in str(f.get("metric", "")).split()}),
        "facts": usable,
    }
    gw = gateway or get_gateway()
    result = gw.complete_sync(
        tier="heavy",
        schema=ScoreDraft,
        messages=build_messages("score", data),
        trace_id=trace_id or f"score:{job.id}",
        stage="S3",
        prompt_version=prompt_version("score"),
        job_id=job.id,
    )
    trace = build_trace(job.id, result.value)
    return trace


def tailor_resume(
    job: JobView,
    profile: ProfileView,
    facts: list[dict[str, Any]],
    *,
    template_id: str = "classic-single",
    base_spec: ResumeSpec | None = None,
    gateway: Gateway | None = None,
    trace_id: str = "",
) -> ResumeSpec:
    usable = confirmed_facts(facts)
    allowed = {str(fact.get("id")) for fact in usable}
    if base_spec is not None:
        for section in base_spec.sections:
            for bullet in section.bullets:
                allowed.update(bullet.fact_ids)
    data: dict[str, Any] = {
        "job_id": job.id,
        "title": job.title,
        "company": job.company,
        "jd_text": job.jd_text,
        "name": profile.name,
        "phone": profile.phone,
        "email": profile.email,
        "city": profile.city,
        "template_id": template_id,
        "facts": usable,
    }
    if base_spec is not None:
        data["base_spec"] = base_spec.model_dump()
    gw = gateway or get_gateway()
    result = gw.complete_sync(
        tier="heavy",
        schema=ResumeSpec,
        messages=build_messages("tailor", data),
        trace_id=trace_id or f"tailor:{job.id}",
        stage="S4",
        prompt_version=prompt_version("tailor"),
        job_id=job.id,
    )
    spec = result.value
    spec.job_id = job.id
    spec.template_id = template_id
    assert_no_new_facts(spec, allowed)
    return spec


def generate_greeting(
    job: JobView,
    profile: ProfileView,
    facts: list[dict[str, Any]],
    *,
    gateway: Gateway | None = None,
    trace_id: str = "",
) -> str:
    usable = confirmed_facts(facts)
    data = {
        "job_id": job.id,
        "title": job.title,
        "company": job.company,
        "name": profile.name,
        "facts": usable[:3],
    }
    gw = gateway or get_gateway()
    result = gw.complete_sync(
        tier="standard",
        schema=GreetingDraft,
        messages=build_messages("greeting", data),
        trace_id=trace_id or f"greet:{job.id}",
        stage="S6",
        prompt_version=prompt_version("greeting"),
        job_id=job.id,
    )
    return result.value.text


def capability_report(
    role_class: str,
    facts: list[dict[str, Any]],
    *,
    skills: list[str] | None = None,
    gateway: Gateway | None = None,
    trace_id: str = "",
) -> CapabilityDraft:
    usable = confirmed_facts(facts)
    data = {"role_class": role_class, "skills": skills or ["沟通", "项目管理", "数据分析"], "facts": usable}
    gw = gateway or get_gateway()
    result = gw.complete_sync(
        tier="standard",
        schema=CapabilityDraft,
        messages=build_messages("capability", data),
        trace_id=trace_id or f"capability:{role_class}",
        stage="S1",
        prompt_version=prompt_version("capability"),
    )
    return result.value


def prep_pack(
    job: JobView,
    facts: list[dict[str, Any]],
    round_no: int = 1,
    *,
    gateway: Gateway | None = None,
    trace_id: str = "",
) -> PrepPackView:
    usable = confirmed_facts(facts)
    data = {
        "job_id": job.id,
        "title": job.title,
        "company": job.company,
        "jd_items": [line for line in job.jd_text.splitlines() if line.strip()][:8],
        "round": round_no,
        "facts": usable,
    }
    gw = gateway or get_gateway()
    result = gw.complete_sync(
        tier="heavy",
        schema=QuestionDraft,
        messages=build_messages("prep_pack", data),
        trace_id=trace_id or f"prep:{job.id}",
        stage="S8",
        prompt_version=prompt_version("prep_pack"),
        job_id=job.id,
    )
    from jobpilot.domain.types import Question

    questions = [Question.model_validate(question) for question in result.value.questions]
    return PrepPackView(
        job_id=job.id,
        round=round_no,
        company_background=f"{job.company} 的 {job.title} 岗位",
        requirement_repeat=[line for line in job.jd_text.splitlines() if line.strip()][:5],
        questions=questions,
        match_points=[str(fact.get("result", "")) for fact in usable[:3]],
        questions_to_ask=["团队目前最核心的目标是什么？", "这个岗位前三个月的关键交付是什么？"],
    )


def draft_followup(
    job: JobView,
    facts: list[dict[str, Any]],
    *,
    gateway: Gateway | None = None,
    trace_id: str = "",
) -> str:
    data = {"job_id": job.id, "company": job.company, "title": job.title, "facts": confirmed_facts(facts)[:1]}
    gw = gateway or get_gateway()
    result = gw.complete_sync(
        tier="light",
        schema=GreetingDraft,
        messages=build_messages("followup_message", data),
        trace_id=trace_id or f"followup:{job.id}",
        stage="S7",
        prompt_version=prompt_version("followup_message"),
        job_id=job.id,
    )
    return result.value.text
