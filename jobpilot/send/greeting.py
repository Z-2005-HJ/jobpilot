"""招呼语九条硬约束（REQ-S6-07）。"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from jobpilot.domain.types import JobView

SENSITIVE_WORDS = ("保证", "百分百", "内定", "包过", "绝对", "稳进", "代写")
BAD_CHAR_RE = re.compile(r"[\ufffd\ue000-\uf8ff]")
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?%?")
PLACEHOLDER_RE = re.compile(r"\{[^}]*\}|TODO|XXX")


class GreetingCheck(BaseModel):
    passed: bool = True
    violations: list[str] = Field(default_factory=list)
    checks: dict[str, bool] = Field(default_factory=dict)


def _fact_texts(facts: list[dict[str, Any]]) -> str:
    return " ".join(
        str(fact.get(key, ""))
        for fact in facts
        for key in ("action", "object", "scale", "period", "result", "metric")
    )


def validate_greeting(text: str, job: JobView, facts: list[dict[str, Any]]) -> GreetingCheck:
    fact_text = _fact_texts(facts)
    highlights = 0
    for fact in facts:
        fragment = str(fact.get("result", ""))[:12]
        if fragment and fragment in text:
            highlights += 1
    numbers_in_text = NUMBER_RE.findall(text)
    fact_numbers = set(NUMBER_RE.findall(fact_text + " " + job.salary_raw))
    checks = {
        "company_name": bool(job.company) and job.company in text,
        "job_keyword": bool(job.title) and (job.title[:2] in text or job.title in text),
        "match_highlight": highlights > 0,
        "no_fabricated_number": all(number in fact_numbers for number in numbers_in_text),
        "length_limit": 0 < len(text) <= 120,
        "no_sensitive_words": not any(word in text for word in SENSITIVE_WORDS),
        "no_placeholder": not PLACEHOLDER_RE.search(text),
        "no_bad_chars": not BAD_CHAR_RE.search(text),
        "has_punctuation": text.strip().endswith(("。", "！", "~", "…")) or len(text.strip()) > 20,
    }
    violations = [name for name, passed in checks.items() if not passed]
    return GreetingCheck(passed=not violations, violations=violations, checks=checks)
