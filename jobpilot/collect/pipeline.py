"""采集流水线：严格串行、低频、可中断、可续采、遇风控自停。"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session

from jobpilot.browser.cdp import PageSnapshot
from jobpilot.browser.risk import RiskDetector
from jobpilot.collect.extract import extract_detail, extract_job_cards
from jobpilot.collect.store import update_job_jd, upsert_job
from jobpilot.db.base import session_scope
from jobpilot.db.models import CollectCheckpoint
from jobpilot.domain.events import record
from jobpilot.send.safety import lock_until_next_day, record_risk

FetchPage = Callable[[int], PageSnapshot]
FetchDetail = Callable[[str], PageSnapshot]


class CollectStats(BaseModel):
    batch_id: str = ""
    pages: int = 0
    collected: int = 0
    duplicates: int = 0
    details: int = 0
    stopped_reason: str = ""
    risk_event: str = ""


@dataclass
class CollectContext:
    batch_id: str
    keyword: str
    city: str
    max_pages: int = 10
    inter_page_delay: float = 0.0
    seen_ids: set[str] = field(default_factory=set)
    seen_urls: set[str] = field(default_factory=set)


def _checkpoint(session: Session, batch_id: str, page: int) -> CollectCheckpoint | None:
    return (
        session.query(CollectCheckpoint)
        .filter(CollectCheckpoint.batch_id == batch_id, CollectCheckpoint.page == page)
        .first()
    )


def _mark_checkpoint(batch_id: str, page: int, last_url: str) -> None:
    with session_scope() as session:
        row = _checkpoint(session, batch_id, page) or CollectCheckpoint(batch_id=batch_id, page=page)
        row.done = True
        row.last_url = last_url
        session.add(row)


def collect_batch(
    fetch_page: FetchPage,
    batch_id: str,
    keyword: str,
    city: str,
    *,
    max_pages: int = 10,
    inter_page_delay: float = 0.0,
    fetch_detail: FetchDetail | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> CollectStats:
    """从断点续采；页码检查点落库（REQ-S5-04）。"""
    ctx = CollectContext(
        batch_id=batch_id,
        keyword=keyword,
        city=city,
        max_pages=max_pages,
        inter_page_delay=inter_page_delay,
    )
    stats = CollectStats(batch_id=batch_id)
    detector = RiskDetector()
    with session_scope() as session:
        done_pages = {
            row.page
            for row in session.query(CollectCheckpoint)
            .filter(CollectCheckpoint.batch_id == batch_id, CollectCheckpoint.done.is_(True))
            .all()
        }

    for page_no in range(1, max_pages + 1):
        if page_no in done_pages:
            continue
        if stats.pages > 0 and inter_page_delay > 0:
            sleep_fn(inter_page_delay)
        snapshot = fetch_page(page_no)
        detector.reset()
        detector.check(snapshot)
        verdict = detector.check(snapshot)
        if verdict.hit:
            record_risk(
                verdict.event_type,
                {"batch_id": batch_id, "page": page_no, "reason": verdict.reason},
                f"collect:{batch_id}:{page_no}",
            )
            lock_until_next_day(f"risk:{verdict.event_type}")
            stats.stopped_reason = "risk"
            stats.risk_event = verdict.event_type
            break

        cards = extract_job_cards(snapshot.html)
        stats.pages += 1
        if not cards:
            _mark_checkpoint(batch_id, page_no, snapshot.url)
            stats.stopped_reason = "empty_page"
            break

        for card in cards:
            fingerprint = card.url or f"{card.company}-{card.title}-{card.city}"
            if card.job_id in ctx.seen_ids or fingerprint in ctx.seen_urls:
                stats.duplicates += 1
                continue
            ctx.seen_ids.add(card.job_id)
            ctx.seen_urls.add(fingerprint)
            job_id, created = upsert_job(card, source="boss_collect", batch_id=batch_id)
            if created:
                stats.collected += 1
            else:
                stats.duplicates += 1
            if fetch_detail is not None:
                detail_snapshot = fetch_detail(job_id)
                detail = extract_detail(detail_snapshot.html)
                if detail.jd_text:
                    update_job_jd(job_id, detail.jd_text, detail.title, detail.company, detail.city)
                    stats.details += 1

        _mark_checkpoint(batch_id, page_no, snapshot.url)
        record(
            None,
            "collect_page_done",
            {"batch_id": batch_id, "page": page_no, "count": len(cards)},
            f"collect:{batch_id}:{page_no}",
        )
    return stats


def fixture_fetch(pages: list[str]) -> FetchPage:
    def fetch(page_no: int) -> PageSnapshot:
        if page_no > len(pages):
            return PageSnapshot(url=f"https://example.invalid/page/{page_no}", html="")
        return PageSnapshot(
            url=f"https://www.zhipin.com/web/geek/job?page={page_no}",
            title="职位列表",
            html=pages[page_no - 1],
        )

    return fetch


def snapshot_from_html(html: str, url: str = "", title: str = "") -> PageSnapshot:
    return PageSnapshot(url=url, title=title, html=html)


def collect_requirements(keyword: str, city: str) -> dict[str, Any]:
    return {"keyword": keyword, "city": city, "source": "boss_collect"}
