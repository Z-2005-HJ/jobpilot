"""S6 投递：四道闸门、十步发送、送达校验、幂等、风控、招呼语九约束、Saga。"""

from __future__ import annotations

from pathlib import Path

import pytest

from jobpilot.config import SendSettings
from jobpilot.db.base import reset_engine, session_scope
from jobpilot.db.models import Delivery, RiskEvent
from jobpilot.domain.errors import GateBlockedError, RiskLockedError
from jobpilot.domain.types import JobView
from jobpilot.send.greeting import validate_greeting
from jobpilot.send.page import SandboxSendPage
from jobpilot.send.safety import get_lock, sent_today
from jobpilot.send.sender import idem_key, saga_compensate, send_batch, send_one
from tests.helpers import add_version, create_job, make_spec

NOW = __import__("datetime").datetime(2026, 12, 3, 10, 0, tzinfo=__import__("jobpilot.domain.clock", fromlist=["SHANGHAI"]).SHANGHAI)
CFG = SendSettings(daily_cap=15, min_interval_seconds=0, window_start="09:00", window_end="21:00", rest_days=[])


def _job_with_version(index: int, status: str = "approved") -> tuple[str, str, dict[str, str]]:
    company = f"公司{index}"
    job_id = create_job(company=company, title=f"Python 工程师 {index}", status=status, hr_name=f"HR{index}")
    version = add_version(job_id, make_spec(job_id))
    return job_id, version, {"company": company, "title": f"Python 工程师 {index}", "hr_name": f"HR{index}", "url": f"https://x/{index}"}


@pytest.mark.REQ_S6_02
@pytest.mark.REQ_S6_03
def test_ten_jobs_all_delivered_and_no_fake_sent(db: Path) -> None:
    records = []
    jobs: dict[str, dict[str, str]] = {}
    for index in range(10):
        job_id, version, info = _job_with_version(index)
        jobs[job_id] = info
        records.append((job_id, version, info))
    page = SandboxSendPage(jobs)
    result = send_batch(
        page,
        resume_version_for=lambda job_id: next(v for j, v, _ in records if j == job_id),
        greeting_for=lambda job_id: next(
            f"您好，我是林晓，看到{i['company']}的{i['title']}岗位，我有支付系统重构经验，希望能进一步沟通。"
            for j, _, i in records
            if j == job_id
        ),
        now=NOW,
        cfg=CFG,
    )
    assert result.delivered == 10
    assert result.failed == 0
    with session_scope() as session:
        assert session.query(Delivery).filter(Delivery.status == "delivered").count() == 10
        assert session.query(Delivery).count() == 10
        for job_id, version, _ in records:
            delivery = session.query(Delivery).filter(Delivery.idem_key == idem_key(job_id, version)).one()
            assert delivery.delivered_evidence_json
    assert sent_today(NOW) == 10
    again = send_batch(
        page,
        resume_version_for=lambda job_id: next(v for j, v, _ in records if j == job_id),
        greeting_for=lambda job_id: "您好",
        now=NOW,
        cfg=CFG,
    )
    assert again.attempted == 0
    assert again.skipped == 10


@pytest.mark.REQ_S6_04
def test_missing_delivery_is_not_sent(db: Path) -> None:
    job_id, version, info = _job_with_version(1)
    page = SandboxSendPage({job_id: info}, missing_job_ids={job_id})
    receipt = send_one(page, job_id, version, f"您好，{info['company']}的{info['title']}岗位", now=NOW)
    assert receipt.status == "error"
    with session_scope() as session:
        assert session.query(Delivery).filter(Delivery.status == "delivered").count() == 0


@pytest.mark.REQ_S6_05
@pytest.mark.INV_11
def test_risk_locks_and_stops(db: Path) -> None:
    job_id, version, info = _job_with_version(1)
    page = SandboxSendPage({job_id: info}, risk_html="<html><title>安全验证</title>请输入验证码</html>")
    with pytest.raises(RiskLockedError):
        send_one(page, job_id, version, "您好", now=NOW)
    locked_until, reason = get_lock()
    assert locked_until is not None and locked_until > NOW
    assert reason.startswith("risk:")
    with session_scope() as session:
        assert session.query(RiskEvent).count() >= 1


@pytest.mark.REQ_S6_01
def test_quota_gate_uses_database_today(db: Path) -> None:
    records = []
    jobs = {}
    for index in range(3):
        job_id, version, info = _job_with_version(index)
        jobs[job_id] = info
        records.append((job_id, version, info))
    page = SandboxSendPage(jobs)
    cfg = CFG.model_copy(update={"daily_cap": 1})
    result = send_batch(
        page,
        resume_version_for=lambda job_id: next(v for j, v, _ in records if j == job_id),
        greeting_for=lambda job_id: "您好，我对贵司岗位很感兴趣，希望进一步沟通。",
        now=NOW,
        cfg=cfg,
    )
    assert result.delivered == 1
    assert result.stopped_reason.startswith("daily_quota")
    reset_engine()
    assert sent_today(NOW) == 1


@pytest.mark.REQ_S6_02
def test_unapproved_job_is_blocked(db: Path) -> None:
    job_id = create_job(status="ready")
    version = add_version(job_id, make_spec(job_id))
    page = SandboxSendPage({job_id: {"company": "星海科技", "title": "Python", "hr_name": "星海HR"}})
    with pytest.raises(GateBlockedError):
        send_one(page, job_id, version, "您好", now=NOW)


@pytest.mark.REQ_S6_07
def test_greeting_nine_constraints() -> None:
    job = JobView(id="j", title="Python 工程师", company="星海科技", salary_raw="30-45K")
    facts = [{"id": "f", "action": "主导", "object": "支付系统", "result": "支付成功率提升 18%", "metric": "18%", "confirmed": True}]
    valid = "您好，我是林晓，看到星海科技的Python 工程师岗位，我主导支付系统重构，支付成功率提升 18%，希望进一步沟通。"
    assert validate_greeting(valid, job, facts).passed
    assert not validate_greeting(valid.replace("星海科技", "别家公司"), job, facts).passed
    assert not validate_greeting(valid + "保证录用", job, facts).passed
    assert not validate_greeting("您好，我对岗位感兴趣。", job, facts).passed
    assert not validate_greeting(valid.replace("18%", "99%"), job, facts).passed
    assert not validate_greeting("{" + valid + "}", job, facts).passed


@pytest.mark.REQ_S6_09
def test_saga_compensation_records_incident(db: Path) -> None:
    job_id, version, info = _job_with_version(1)
    page = SandboxSendPage({job_id: info})
    receipt = send_one(page, job_id, version, "您好，我对贵司岗位很感兴趣，希望进一步沟通。", now=NOW)
    assert receipt.status == "delivered"
    with session_scope() as session:
        delivery = session.query(Delivery).first()
        assert delivery is not None
        delivery_id = delivery.id
    saga_compensate(delivery_id, "误发")
    with session_scope() as session:
        delivery = session.get(Delivery, delivery_id)
        assert delivery.error_reason.startswith("irreversible")
        assert session.query(RiskEvent).filter(RiskEvent.event_type == "irreversible_incident").count() == 1
