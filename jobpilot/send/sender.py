"""批量投递执行器：十步流程 + DOM 送达校验 + 幂等 + Saga。"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from jobpilot.browser.risk import RiskDetector
from jobpilot.collect.extract import extract_chat_items
from jobpilot.config import SendSettings, get_settings
from jobpilot.db.base import session_scope
from jobpilot.db.models import Delivery, Job
from jobpilot.domain.clock import now_shanghai
from jobpilot.domain.errors import GateBlockedError, RiskLockedError
from jobpilot.domain.events import record
from jobpilot.domain.gates import gate
from jobpilot.domain.state_machine import apply_transition
from jobpilot.send.page import SandboxSendPage
from jobpilot.send.queue import build_queue, set_state
from jobpilot.send.safety import (
    get_lock,
    lock_until_next_day,
    record_risk,
    sent_today,
)


class DeliveryReceipt(BaseModel):
    job_id: str = ""
    resume_version_id: str = ""
    idem_key: str = ""
    status: str = ""
    evidence: dict[str, Any] = Field(default_factory=dict)
    screenshot_path: str = ""
    sent_at: str = ""
    error_reason: str = ""
    idempotent_skip: bool = False
    steps: list[str] = Field(default_factory=list)


class BatchResult(BaseModel):
    attempted: int = 0
    delivered: int = 0
    failed: int = 0
    skipped: int = 0
    stopped_reason: str = ""
    receipts: list[DeliveryReceipt] = Field(default_factory=list)


def idem_key(job_id: str, resume_version_id: str) -> str:
    return f"send:{job_id}:{resume_version_id}"


def verify_delivery(snapshot: Any, company: str, greeting: str) -> str:
    """DOM 轮询判定：delivered / pending / failed / missing；模糊时公司名+完整招呼语双匹配。"""
    html = snapshot.html
    items = extract_chat_items(html)
    for item in items:
        if item.company.strip() == company.strip() and greeting.strip() in item.text:
            return "delivered"
    if "发送失败" in html:
        return "failed"
    if "发送中" in html:
        return "pending"
    return "missing"


def _find_delivery(session: Session, key: str) -> Delivery | None:
    return session.query(Delivery).filter(Delivery.idem_key == key).first()


def send_one(
    page: Any,
    job_id: str,
    resume_version_id: str,
    greeting: str,
    *,
    now: datetime | None = None,
    max_verify_attempts: int = 3,
    sleep_fn: Callable[[float], None] = time.sleep,
    screenshot_dir: str = "./data/screenshots",
) -> DeliveryReceipt:
    """十步发送；失败可重试，但 idem_key 不变，绝不产生第二条 sent。"""
    now = now or now_shanghai()
    key = idem_key(job_id, resume_version_id)
    steps: list[str] = []
    with session_scope() as session:
        existing = _find_delivery(session, key)
        if existing is not None and existing.status in ("delivered", "sent"):
            return DeliveryReceipt(
                job_id=job_id,
                resume_version_id=resume_version_id,
                idem_key=key,
                status=existing.status,
                idempotent_skip=True,
                evidence=json.loads(existing.delivered_evidence_json or "{}"),
            )
        job = session.get(Job, job_id)
        if job is None:
            raise ValueError(f"job not found: {job_id}")
        if job.status not in ("approved", "sending", "error"):
            raise GateBlockedError("approval", f"job status is {job.status}, 需人工确认")
        if existing is None:
            delivery = Delivery(
                job_id=job_id,
                resume_version_id=resume_version_id,
                greeting_text=greeting,
                status="sending",
                idem_key=key,
            )
            session.add(delivery)
            session.flush()
        else:
            delivery = existing
            delivery.status = "sending"
            delivery.retry_count += 1
            delivery.greeting_text = greeting
        delivery_id = delivery.id
        job_url = job.url

    steps.append("1_idempotency_checked")
    if job_status_is_approved(job_id):
        apply_transition(job_id, "sending", key, "send_started")
    steps.append("2_status_sending")

    snapshot = page.open_job(job_id, job_url)
    steps.append("3_job_opened")

    detector = RiskDetector()
    first = detector.check(snapshot)
    second = detector.check(snapshot)
    verdict = second if second.hit else first
    if verdict.hit:
        record_risk(verdict.event_type, {"job_id": job_id, "reason": verdict.reason}, key)
        lock_until_next_day(f"risk:{verdict.event_type}", now)
        _mark_failed(delivery_id, f"risk:{verdict.event_type}", job_id, key)
        raise RiskLockedError(verdict.reason)
    steps.append("4_risk_checked")

    sent = page.send_greeting(greeting)
    steps.append("5_greeting_sent")
    if not sent.get("ok"):
        error = str(sent.get("reason", "send_failed"))
        _mark_failed(delivery_id, error, job_id, key)
        return DeliveryReceipt(
            job_id=job_id,
            resume_version_id=resume_version_id,
            idem_key=key,
            status="error",
            error_reason=error,
            steps=steps,
        )

    status = "missing"
    snapshot = page.conversation_list()
    for attempt in range(max_verify_attempts):
        status = verify_delivery(snapshot, _job_company(job_id), greeting)
        if status in ("delivered", "failed"):
            break
        if attempt < max_verify_attempts - 1:
            sleep_fn(0.01)
            snapshot = page.conversation_list()
    steps.append("6_delivery_verified")

    screenshot_path = page.screenshot(f"{screenshot_dir}/{delivery_id}.txt")
    steps.append("7_screenshot_saved")

    if status != "delivered":
        _mark_failed(delivery_id, f"verify:{status}", job_id, key, screenshot_path, steps)
        return DeliveryReceipt(
            job_id=job_id,
            resume_version_id=resume_version_id,
            idem_key=key,
            status="error",
            error_reason=f"verify:{status}",
            screenshot_path=screenshot_path,
            steps=steps,
        )

    with session_scope() as session:
        delivery_row = session.get(Delivery, delivery_id)
        assert delivery_row is not None
        delivery_row.status = "delivered"
        delivery_row.sent_at = now
        delivery_row.screenshot_path = screenshot_path
        delivery_row.delivered_evidence_json = json.dumps(
            {"company": _job_company(job_id), "greeting": greeting, "verified": status, "steps": steps},
            ensure_ascii=False,
        )
    apply_transition(job_id, "sent", key, "delivery_verified")
    record(job_id, "delivery_receipt", {"idem_key": key, "status": "delivered"}, key)
    steps.append("8_receipt_recorded")
    return DeliveryReceipt(
        job_id=job_id,
        resume_version_id=resume_version_id,
        idem_key=key,
        status="delivered",
        evidence={"verified": status},
        screenshot_path=screenshot_path,
        sent_at=now.isoformat(),
        steps=steps,
    )


def job_status_is_approved(job_id: str) -> bool:
    with session_scope() as session:
        job = session.get(Job, job_id)
        return job is not None and job.status in ("approved", "error")


def _job_company(job_id: str) -> str:
    with session_scope() as session:
        job = session.get(Job, job_id)
        return job.company if job else ""


def _mark_failed(
    delivery_id: str,
    reason: str,
    job_id: str,
    key: str,
    screenshot_path: str = "",
    steps: list[str] | None = None,
) -> None:
    with session_scope() as session:
        delivery = session.get(Delivery, delivery_id)
        if delivery is not None:
            delivery.status = "error"
            delivery.error_reason = reason
            if screenshot_path:
                delivery.screenshot_path = screenshot_path
    try:
        apply_transition(job_id, "error", key, reason)
    except ValueError:
        record(job_id, "delivery_error_without_transition", {"reason": reason}, key)
    record(job_id, "delivery_failed", {"reason": reason, "steps": steps or []}, key)


def approve_batch(batch_id: str | None = None) -> int:
    """批量确认：ready → approved；这是发送前的 HITL 闸门。"""
    count = 0
    with session_scope() as session:
        query = session.query(Job).filter(Job.status == "ready", Job.deleted_at.is_(None))
        if batch_id:
            query = query.filter(Job.batch_id == batch_id)
        for job in query.all():
            job.status = "approved"
            session.flush()
            record(job.id, "status_change", {"from": "ready", "to": "approved", "reason": "batch_approved"}, session=session)
            count += 1
    return count


def send_batch(
    page: Any,
    *,
    batch_id: str | None = None,
    resume_version_for: Callable[[str], str],
    greeting_for: Callable[[str], str],
    now: datetime | None = None,
    cfg: SendSettings | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    limit: int | None = None,
    only_job_ids: set[str] | None = None,
) -> BatchResult:
    """严格串行、低频；任一闸门未过立即返回。limit 只限制本轮最多尝试的队列项。"""
    cfg = cfg or get_settings().send
    now = now or now_shanghai()
    items = build_queue(batch_id)
    if only_job_ids is not None:
        items = [item for item in items if item.job_id in only_job_ids]
    if limit is not None and limit > 0:
        items = items[:limit]
    result = BatchResult()
    failures = 0
    locked_until, _ = get_lock()
    for item in items:
        if item.state in ("sent",):
            result.skipped += 1
            continue
        decision = gate(now, cfg, sent_today(now), locked_until=locked_until)
        if not decision.allowed:
            result.stopped_reason = f"{decision.gate}:{decision.reason}"
            break
        result.attempted += 1
        set_state(item.id, "sending")
        try:
            receipt = send_one(
                page,
                item.job_id,
                resume_version_for(item.job_id),
                greeting_for(item.job_id),
                now=now,
                sleep_fn=sleep_fn,
            )
        except RiskLockedError as exc:
            set_state(item.id, "failed", str(exc))
            result.stopped_reason = "risk_locked"
            break
        except GateBlockedError as exc:
            set_state(item.id, "failed", exc.reason)
            result.failed += 1
            failures += 1
            continue
        result.receipts.append(receipt)
        if receipt.status == "delivered":
            result.delivered += 1
            failures = 0
            set_state(item.id, "sent")
        else:
            result.failed += 1
            failures += 1
            set_state(item.id, "failed", receipt.error_reason)
            if failures >= cfg.max_consecutive_failures:
                result.stopped_reason = "consecutive_failures"
                break
        if cfg.min_interval_seconds > 0:
            sleep_fn(cfg.min_interval_seconds)
    return result


def saga_compensate(delivery_id: str, reason: str, *, session: Session | None = None) -> None:
    """不可逆错误：记录事故、停止后续动作、转人工（不删除历史）。"""
    with session_scope() as own:
        delivery = own.get(Delivery, delivery_id)
        if delivery is None:
            return
        delivery.error_reason = f"irreversible:{reason}"
        own.flush()
    record_risk("irreversible_incident", {"delivery_id": delivery_id, "reason": reason})
    record(None, "irreversible_incident", {"delivery_id": delivery_id, "reason": reason})


def sandbox_page(jobs: dict[str, dict[str, str]]) -> SandboxSendPage:
    return SandboxSendPage(jobs)
