"""逐句事实校验：任何无法回溯到 facts 的句子必须拦截（INV-01 / REQ-S4-02）。"""

from __future__ import annotations

import re

from jobpilot.domain.errors import UnconfirmedFactError
from jobpilot.domain.types import FactCheckIssue, FactCheckReport, ResumeSpec

DIGIT_RE = re.compile(r"\d")
SENTENCE_SPLIT = re.compile(r"[。！？；\n]+")


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in SENTENCE_SPLIT.split(text) if part.strip()]


def _bigrams(text: str) -> set[str]:
    cleaned = re.sub(r"\s+", "", text)
    return {cleaned[idx : idx + 2] for idx in range(max(0, len(cleaned) - 1))}


def overlap_ratio(a: str, b: str) -> float:
    ga, gb = _bigrams(a), _bigrams(b)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga)


def verify_facts(spec: ResumeSpec, facts: list[dict[str, object]]) -> FactCheckReport:
    """bullet 级切句回溯；未确认事实、无事实编号、低重合度均拦截。"""
    fact_map = {str(fact.get("id")): fact for fact in facts}
    issues: list[FactCheckIssue] = []
    total = 0
    for section in spec.sections:
        for bullet in section.bullets:
            for sentence in split_sentences(bullet.text):
                total += 1
                if not bullet.fact_ids:
                    issues.append(
                        FactCheckIssue(sentence=sentence, reason="没有关联任何 fact_id", severity="block")
                    )
                    continue
                confirmed = []
                for fid in bullet.fact_ids:
                    fact = fact_map.get(fid)
                    if fact is None or not bool(fact.get("confirmed", False)):
                        issues.append(
                            FactCheckIssue(sentence=sentence, reason=f"事实不存在或未确认：{fid}", severity="block")
                        )
                        continue
                    confirmed.append(fact)
                if not confirmed:
                    continue
                fact_text = " ".join(
                    str(fact.get(key, "")) for fact in confirmed for key in ("action", "object", "result", "metric", "scale", "period")
                )
                if len(sentence) >= 8 and overlap_ratio(sentence, fact_text) < 0.12:
                    issues.append(
                        FactCheckIssue(
                            sentence=sentence,
                            reason="与关联事实文本重合度过低，疑似新增事实",
                            severity="block",
                        )
                    )
                sentence_numbers = set(re.findall(r"\d+(?:\.\d+)?%?", sentence))
                fact_numbers = set(re.findall(r"\d+(?:\.\d+)?%?", fact_text))
                if sentence_numbers and not sentence_numbers.issubset(fact_numbers):
                    issues.append(
                        FactCheckIssue(
                            sentence=sentence,
                            reason=f"句子含事实中不存在的数字：{sorted(sentence_numbers - fact_numbers)}",
                            severity="block",
                        )
                    )
    unverified = [issue for issue in issues if issue.severity == "block"]
    total = max(total, 1)
    return FactCheckReport(
        passed=not unverified,
        total_sentences=total,
        unverified=unverified,
        pass_rate=1.0 if not unverified else 1 - len(unverified) / total,
    )


def assert_no_new_facts(spec: ResumeSpec, allowed_fact_ids: set[str]) -> None:
    """定制稿只允许重排/改写，不得新增事实（REQ-S4-01）。"""
    for section in spec.sections:
        for bullet in section.bullets:
            extra = [fid for fid in bullet.fact_ids if fid not in allowed_fact_ids]
            if extra:
                raise UnconfirmedFactError(f"generated resume references unknown facts: {extra}")
