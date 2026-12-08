"""招呼语三段式：生成原稿 → 质检建议 → 人工确认落库。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from jobpilot.db.base import session_scope
from jobpilot.db.models import GreetingDraft, Job


def _make_job() -> str:
    with session_scope() as session:
        job = Job(title="后端开发工程师", company="示例科技", track="premium", status="ready")
        session.add(job)
        session.flush()
        return job.id


def _draft(job_id: str) -> GreetingDraft:
    with session_scope() as session:
        row = session.query(GreetingDraft).filter(GreetingDraft.job_id == job_id).first()
        assert row is not None
        return row


def test_greeting_generate_then_confirm(db: Path) -> None:
    job_id = _make_job()
    from jobpilot.web.app import app

    with TestClient(app) as client:
        generated = client.post(f"/premium/{job_id}/greeting", follow_redirects=False)
        assert generated.status_code == 303

        page = client.get(f"/premium/{job_id}")
        assert page.status_code == 200
        assert "生成 → 质检" in page.text
        assert "待人工确认" in page.text
        draft = _draft(job_id)
        assert draft.selected
        assert draft.reviewed is False
        original = draft.original

        confirmed_text = "您好，我是求职者，看到示例科技的后端开发工程师岗位，希望能进一步沟通。"
        confirmed = client.post(
            f"/premium/{job_id}/greeting/confirm",
            data={"text": confirmed_text},
            follow_redirects=False,
        )
        assert confirmed.status_code == 303

        page = client.get(f"/premium/{job_id}")
        assert confirmed_text in page.text
        assert "已确认" in page.text
        draft = _draft(job_id)
        assert draft.reviewed is True
        assert draft.selected == confirmed_text
        assert draft.original == original

        empty = client.post(
            f"/premium/{job_id}/greeting/confirm",
            data={"text": "   "},
            follow_redirects=False,
        )
        assert empty.status_code == 303
        assert "greeting_empty" in empty.headers["location"]
