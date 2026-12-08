"""HTML fixture 抽取：列表卡片 / 详情 / 会话列表。"""

from __future__ import annotations

import hashlib
from html.parser import HTMLParser

from pydantic import BaseModel, Field


class JobCard(BaseModel):
    job_id: str = ""
    title: str = ""
    company: str = ""
    city: str = ""
    salary_raw: str = ""
    url: str = ""
    hr_name: str = ""
    hr_title: str = ""
    hr_active: bool = True


class DetailCard(JobCard):
    jd_text: str = ""
    skills: list[str] = Field(default_factory=list)


class ChatItem(BaseModel):
    conversation_id: str = ""
    company: str = ""
    hr_name: str = ""
    text: str = ""
    direction: str = "in"
    received_at: str = ""


class _AttrParser(HTMLParser):
    def __init__(self, class_name: str) -> None:
        super().__init__(convert_charrefs=True)
        self.class_name = class_name
        self.items: list[dict[str, str]] = []
        self._current: dict[str, str] | None = None
        self._depth = 0
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key: value or "" for key, value in attrs}
        if self._current is None:
            classes = attr.get("class", "").split()
            if self.class_name in classes:
                self._current = dict(attr)
                self._depth = 1
                self._text = []
                return
            return
        self._depth += 1

    def handle_endtag(self, tag: str) -> None:
        if self._current is None:
            return
        self._depth -= 1
        if self._depth == 0:
            self._current["text"] = "".join(self._text).strip()
            self.items.append(self._current)
            self._current = None

    def handle_data(self, data: str) -> None:
        if self._current is not None:
            self._text.append(data)


def _parse(html: str, class_name: str) -> list[dict[str, str]]:
    parser = _AttrParser(class_name)
    parser.feed(html)
    return parser.items


def url_fingerprint(url: str, company: str = "", title: str = "", city: str = "") -> str:
    raw = f"{company}|{title}|{city}|{url}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def extract_job_cards(html: str) -> list[JobCard]:
    cards: list[JobCard] = []
    for item in _parse(html, "job-card"):
        cards.append(
            JobCard(
                job_id=item.get("data-job-id", ""),
                title=item.get("data-title", ""),
                company=item.get("data-company", ""),
                city=item.get("data-city", ""),
                salary_raw=item.get("data-salary", ""),
                url=item.get("data-url", ""),
                hr_name=item.get("data-hr", ""),
                hr_title=item.get("data-hr-title", ""),
                hr_active=item.get("data-hr-active", "true") != "false",
            )
        )
    return cards


def extract_detail(html: str) -> DetailCard:
    parsed = _parse(html, "job-detail")
    if not parsed:
        return DetailCard()
    item = parsed[0]
    skills = [skill.strip() for skill in item.get("data-skills", "").split(",") if skill.strip()]
    return DetailCard(
        job_id=item.get("data-job-id", ""),
        title=item.get("data-title", ""),
        company=item.get("data-company", ""),
        city=item.get("data-city", ""),
        salary_raw=item.get("data-salary", ""),
        url=item.get("data-url", ""),
        hr_name=item.get("data-hr", ""),
        hr_title=item.get("data-hr-title", ""),
        jd_text=item.get("text", ""),
        skills=skills,
    )


def extract_chat_items(html: str) -> list[ChatItem]:
    items: list[ChatItem] = []
    for item in _parse(html, "chat-item"):
        items.append(
            ChatItem(
                conversation_id=item.get("data-conversation", ""),
                company=item.get("data-company", ""),
                hr_name=item.get("data-hr", ""),
                text=item.get("data-text", "") or item.get("text", ""),
                direction=item.get("data-direction", "in"),
                received_at=item.get("data-time", ""),
            )
        )
    return items
