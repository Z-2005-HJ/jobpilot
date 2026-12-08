"""S5 采集与浏览器：去重、断点续采、风控停、薪资解码、定位兜底。"""

from __future__ import annotations

from pathlib import Path

import pytest

from jobpilot.browser.cdp import Selector
from jobpilot.browser.locator import locate
from jobpilot.collect.extract import extract_chat_items, extract_detail, extract_job_cards
from jobpilot.collect.pipeline import collect_batch, fixture_fetch
from jobpilot.db.base import session_scope
from jobpilot.db.models import Job, RiskEvent, SafetyState
from jobpilot.domain.salary import decode_salary

ROOT = Path(__file__).resolve().parent.parent


def _pages() -> list[str]:
    return [path.read_text(encoding="utf-8") for path in sorted((ROOT / "fixtures" / "collect").glob("list-*.html"))]


@pytest.mark.REQ_S5_01
@pytest.mark.REQ_S5_06
def test_200_records_no_duplicates(db: Path) -> None:
    stats = collect_batch(fixture_fetch(_pages()), "batch-a", "Python", "上海", max_pages=10)
    assert stats.collected == 200
    assert stats.duplicates == 0
    assert stats.pages == 10
    with session_scope() as session:
        assert session.query(Job).count() == 200
        assert session.query(Job).filter(Job.source == "boss_collect").count() == 200


@pytest.mark.REQ_S5_04
def test_resume_from_checkpoint(db: Path) -> None:
    first = collect_batch(fixture_fetch(_pages()), "batch-resume", "Python", "上海", max_pages=3)
    assert first.collected == 60
    second = collect_batch(fixture_fetch(_pages()), "batch-resume", "Python", "上海", max_pages=5)
    assert second.pages == 2
    assert second.collected == 40
    assert second.duplicates == 0
    with session_scope() as session:
        assert session.query(Job).count() == 100


@pytest.mark.REQ_S5_03
@pytest.mark.INV_11
def test_risk_stops_and_locks(db: Path) -> None:
    risk_html = (ROOT / "fixtures" / "risk" / "captcha.html").read_text(encoding="utf-8")
    pages = [risk_html, *_pages()]
    stats = collect_batch(fixture_fetch(pages), "batch-risk", "Python", "上海", max_pages=2)
    assert stats.stopped_reason == "risk"
    assert stats.risk_event == "captcha"
    with session_scope() as session:
        assert session.query(RiskEvent).count() >= 1
        state = session.get(SafetyState, 1)
        assert state is not None and state.locked_until is not None
        assert session.query(Job).count() == 0


@pytest.mark.REQ_S5_02
def test_salary_decode_and_parse() -> None:
    assert decode_salary("20-35K").text == "20-35K"
    assert decode_salary(chr(0xE033) + chr(0xE031) + "-" + chr(0xE034) + chr(0xE036) + chr(0xE03B)).text == "20-35K"
    assert not decode_salary(chr(0xE100)).ok


@pytest.mark.REQ_S5_05
def test_locator_falls_back_to_coordinate() -> None:
    located = locate([Selector(css=".not-exist")], "<html></html>", coordinate=(100, 200))
    assert located.found
    assert located.method == "coordinate"
    assert not locate([], "").found


@pytest.mark.REQ_S5_07
def test_fixture_extractors() -> None:
    cards = extract_job_cards(_pages()[0])
    assert len(cards) == 20
    detail = extract_detail((ROOT / "fixtures" / "collect" / "detail-000.html").read_text(encoding="utf-8"))
    assert detail.jd_text and detail.skills
    chats = extract_chat_items((ROOT / "fixtures" / "chat" / "chat.html").read_text(encoding="utf-8"))
    assert len(chats) == 4
    assert chats[0].direction == "in"
