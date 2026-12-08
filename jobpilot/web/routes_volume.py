"""海投模块：批量采集、投递队列、批量发送、回复监测与跟进。"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from jobpilot.browser.cdp import PageSnapshot
from jobpilot.collect.pipeline import collect_batch, fixture_fetch
from jobpilot.config import get_settings
from jobpilot.db.base import session_scope
from jobpilot.db.models import (
    Delivery,
    FollowUp,
    GreetingDraft,
    HumanLock,
    InboundMessage,
    Job,
    ResumeVersion,
    TransitionProposal,
)
from jobpilot.domain.clock import now_shanghai
from jobpilot.domain.events import record
from jobpilot.domain.filtering import fast_filter
from jobpilot.domain.state_machine import apply_transition
from jobpilot.domain.types import FilterConfig, JobView
from jobpilot.llm.tasks import tailor_resume as build_generic_spec
from jobpilot.render.versions import create_version
from jobpilot.send.monitor import apply_proposal, draft_followup, monitor_once
from jobpilot.send.page import SandboxSendPage
from jobpilot.send.queue import queue_view, remove_item
from jobpilot.send.safety import get_lock, sent_today
from jobpilot.send.sender import approve_batch, send_batch
from jobpilot.web.common import facts_as_dicts, profile_view, render

router = APIRouter()

STRENGTH_PRESETS = [
    {"name": "保守", "cap": "10-15", "interval": "3-6 分钟", "scene": "重点公司、需要留足跟进精力"},
    {"name": "标准", "cap": "25-40", "interval": "1.5-3 分钟", "scene": "常规投递"},
    {"name": "激进", "cap": "60-80", "interval": "30-90 秒", "scene": "批量铺量、保底岗位"},
]


def _fixture_pages() -> list[str]:
    return [path.read_text(encoding="utf-8") for path in sorted(Path("fixtures/collect").glob("list-*.html"))]


@router.get("/volume", response_class=HTMLResponse)
def volume_page(
    request: Request,
    collected: int = 0,
    pages: int = 0,
    duplicates: int = 0,
    stopped: str = "",
    approved: int = 0,
    screened: int = 0,
    filtered: int = 0,
    sent: int = 0,
    failed: int = 0,
    skipped: int = 0,
    error: str = "",
) -> HTMLResponse:
    cfg = get_settings().send
    collect_cfg = get_settings().collect
    items = queue_view()
    with session_scope() as session:
        batches = sorted(
            {job.batch_id for job in session.query(Job).all() if job.batch_id},
        )
        volume_jobs = [
            {
                "id": job.id,
                "company": job.company,
                "title": job.title,
                "status": job.status,
                "score": job.score,
                "batch_id": job.batch_id,
            }
            for job in session.query(Job).filter(Job.track == "volume", Job.deleted_at.is_(None)).all()
        ]
        delivered = session.query(Delivery).filter(Delivery.status == "delivered").count()
        queued_states: dict[str, int] = {}
        for item in items:
            queued_states[str(item["state"])] = queued_states.get(str(item["state"]), 0) + 1
    locked_until, lock_reason = get_lock()
    now = now_shanghai()
    return render(
        request,
        "volume.html",
        active="volume",
        items=items,
        presets=STRENGTH_PRESETS,
        cfg=cfg,
        collect_cfg=collect_cfg,
        batches=batches,
        volume_jobs=volume_jobs,
        volume_total=len(volume_jobs),
        delivered=delivered,
        queued_states=queued_states,
        locked_until=locked_until,
        lock_reason=lock_reason,
        sent_today=sent_today(now),
        fixture_count=len(_fixture_pages()),
        collected=collected,
        pages=pages,
        duplicates=duplicates,
        stopped=stopped,
        approved=approved,
        screened=screened,
        filtered=filtered,
        sent=sent,
        failed=failed,
        skipped=skipped,
        error=error,
    )


@router.post("/volume/collect")
def collect(
    keyword: str = Form("Python"),
    city: str = Form("上海"),
    max_pages: int = Form(0),
    batch_id: str = Form(""),
) -> RedirectResponse:
    pages = _fixture_pages()
    if not pages:
        return RedirectResponse("/volume?error=no_fixture", status_code=303)
    cfg = get_settings().collect
    page_limit = max_pages if max_pages > 0 else cfg.max_pages
    batch = batch_id.strip() or f"web-{now_shanghai().strftime('%m%d-%H%M')}"
    stats = collect_batch(
        fixture_fetch(pages),
        batch,
        keyword,
        city,
        max_pages=max(1, min(page_limit, 10)),
        inter_page_delay=cfg.inter_page_delay_seconds,
    )
    return RedirectResponse(
        f"/volume?collected={stats.collected}&pages={stats.pages}&duplicates={stats.duplicates}"
        f"&stopped={quote(stats.stopped_reason)}",
        status_code=303,
    )


@router.post("/volume/screen")
def screen(batch_id: str = Form("")) -> RedirectResponse:
    """规则筛选：pending → ready / filtered，不调用模型。"""
    batch = batch_id.strip() or None
    passed = rejected = 0
    with session_scope() as session:
        query = session.query(Job).filter(
            Job.track == "volume", Job.status == "pending", Job.deleted_at.is_(None)
        )
        if batch:
            query = query.filter(Job.batch_id == batch)
        jobs = query.all()
        for job in jobs:
            view = JobView(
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
            result = fast_filter(view, FilterConfig())
            if result.passed:
                apply_transition(job.id, "ready", "web-screen", "rule_pass", session=session)
                passed += 1
            else:
                apply_transition(
                    job.id, "filtered", "web-screen", ",".join(result.reasons), session=session
                )
                rejected += 1
    return RedirectResponse(f"/volume?screened={passed}&filtered={rejected}", status_code=303)


@router.post("/volume/approve")
def approve(batch_id: str = Form("")) -> RedirectResponse:
    count = approve_batch(batch_id.strip() or None)
    return RedirectResponse(f"/volume?approved={count}", status_code=303)


@router.post("/volume/queue/{item_id}/remove")
def remove_queue_item(item_id: str) -> RedirectResponse:
    remove_item(item_id)
    return RedirectResponse("/volume", status_code=303)


def _ensure_generic_versions(job_ids: list[str]) -> None:
    """海投使用通用简历：按目标岗位大类生成一份，再绑定到每个岗位版本。"""
    with session_scope() as session:
        missing = [
            job_id
            for job_id in job_ids
            if session.query(ResumeVersion).filter(ResumeVersion.job_id == job_id).first() is None
        ]
    if not missing:
        return
    profile = profile_view()
    facts = facts_as_dicts()
    generic_job = JobView(
        id="generic",
        title=profile.target_role or "通用岗位",
        company="通用",
        jd_text="通用岗位要求：具备相关技能与项目经验。",
    )
    spec = build_generic_spec(generic_job, profile, facts)
    for job_id in missing:
        create_version(job_id, spec, spec.template_id or "classic-single", source_of_edit="ai")


@router.post("/volume/send")
def send(limit: int = Form(10), batch_id: str = Form("")) -> RedirectResponse:
    cfg = get_settings().send
    batch = batch_id.strip() or None
    jobs: dict[str, dict[str, Any]] = {}
    versions: dict[str, str] = {}
    greetings: dict[str, str] = {}
    profile = profile_view()
    with session_scope() as session:
        query = session.query(Job).filter(Job.status == "approved", Job.deleted_at.is_(None))
        if batch:
            query = query.filter(Job.batch_id == batch)
        rows = query.all()
        job_ids = [job.id for job in rows]
    if not job_ids:
        return RedirectResponse("/volume?error=no_approved", status_code=303)
    try:
        _ensure_generic_versions(job_ids)
    except Exception as exc:
        record(None, "volume_resume_failed", {"error": str(exc)[:300]})
        return RedirectResponse("/volume?error=resume", status_code=303)
    for job_id in job_ids:
        with session_scope() as session:
            job = session.get(Job, job_id)
            version = (
                session.query(ResumeVersion)
                .filter(ResumeVersion.job_id == job_id)
                .order_by(ResumeVersion.created_at.desc())
                .first()
            )
            if job is None or version is None:
                continue
            jobs[job_id] = {
                "company": job.company,
                "title": job.title,
                "url": job.url,
                "hr_name": job.hr_name,
            }
            versions[job_id] = version.id
            draft = (
                session.query(GreetingDraft)
                .filter(GreetingDraft.job_id == job_id, GreetingDraft.reviewed.is_(True))
                .first()
            )
            confirmed_greeting = draft.selected.strip() if draft is not None else ""
        greetings[job_id] = confirmed_greeting or (
            f"您好，我是{profile.name or '求职者'}，看到岗位很感兴趣，希望能进一步沟通。"
        )
    if not jobs:
        return RedirectResponse("/volume?error=no_version", status_code=303)
    page = SandboxSendPage(jobs)
    result = send_batch(
        page,
        batch_id=batch,
        resume_version_for=lambda job_id: versions[job_id],
        greeting_for=lambda job_id: greetings[job_id],
        cfg=cfg,
        limit=max(1, min(limit, 30)),
        only_job_ids=set(jobs),
    )
    return RedirectResponse(
        f"/volume?sent={result.delivered}&failed={result.failed}&skipped={result.skipped}"
        f"&stopped={quote(result.stopped_reason)}",
        status_code=303,
    )


@router.get("/monitor", response_class=HTMLResponse)
def monitor_page(request: Request, run: int = 0, applied: int = 0, followup: str = "", error: str = "") -> HTMLResponse:
    with session_scope() as session:
        messages = [
            {
                "id": row.id,
                "company": row.company,
                "hr_name": row.hr_name,
                "text": row.text,
                "classification": row.classification,
                "job_id": row.matched_job_id,
                "received_at": row.received_at,
            }
            for row in session.query(InboundMessage).order_by(InboundMessage.created_at.desc()).limit(30).all()
        ]
        proposals = [
            {
                "id": row.id,
                "job_id": row.job_id,
                "from_status": row.from_status,
                "to_status": row.to_status,
                "reason": row.reason,
                "created_at": row.created_at,
            }
            for row in session.query(TransitionProposal)
            .filter(TransitionProposal.status == "proposed")
            .all()
        ]
        followups = [
            {"id": row.id, "job_id": row.job_id, "text": row.text, "sent": row.sent, "created_at": row.created_at}
            for row in session.query(FollowUp).order_by(FollowUp.created_at.desc()).all()
        ]
        locks = [
            {"conversation_id": row.conversation_id, "owner": row.owner, "state": row.state}
            for row in session.query(HumanLock).all()
        ]
    return render(
        request,
        "monitor.html",
        active="monitor",
        messages=messages,
        proposals=proposals,
        followups=followups,
        locks=locks,
        run=run,
        applied=applied,
        followup=followup,
        error=error,
    )


@router.post("/monitor/run")
def run_monitor() -> RedirectResponse:
    path = Path("fixtures/chat/chat.html")
    if not path.exists():
        return RedirectResponse("/monitor?error=no_fixture", status_code=303)
    snapshot = PageSnapshot(url="https://www.zhipin.com/web/geek/chat", title="聊天", html=path.read_text(encoding="utf-8"))
    try:
        monitor_once(snapshot, "web-monitor")
    except Exception as exc:
        record(None, "monitor_failed", {"error": str(exc)[:300]})
        return RedirectResponse("/monitor?error=monitor", status_code=303)
    return RedirectResponse("/monitor?run=1", status_code=303)


@router.post("/monitor/proposal/{proposal_id}")
def decide_proposal(proposal_id: str, approved: int = Form(1)) -> RedirectResponse:
    try:
        apply_proposal(proposal_id, bool(approved))
    except Exception as exc:
        record(None, "proposal_failed", {"proposal_id": proposal_id, "error": str(exc)[:300]})
        return RedirectResponse("/monitor?error=proposal", status_code=303)
    return RedirectResponse(f"/monitor?applied={1 if approved else 0}", status_code=303)


@router.post("/monitor/followup/{job_id}")
def followup(job_id: str) -> RedirectResponse:
    try:
        text = draft_followup(job_id)
    except Exception as exc:
        record(job_id, "followup_failed", {"error": str(exc)[:300]})
        return RedirectResponse("/monitor?error=followup", status_code=303)
    return RedirectResponse(f"/monitor?followup={quote(text)}", status_code=303)
