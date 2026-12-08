"""分类题库：按公司 / 岗位 / 轮次 / 标签组合检索（REQ-S8-06）。"""

from __future__ import annotations

import json

from jobpilot.db.base import session_scope
from jobpilot.db.models import QuestionBankItem


def add_question(
    question: str,
    *,
    company: str = "",
    role: str = "",
    round_no: int = 1,
    tags: list[str] | None = None,
    source_ref: str = "",
) -> str:
    with session_scope() as session:
        row = QuestionBankItem(
            company=company,
            role=role,
            round=round_no,
            question=question,
            source_ref=source_ref,
            tags_json=json.dumps(tags or [], ensure_ascii=False),
        )
        session.add(row)
        session.flush()
        return row.id


def search_questions(
    company: str | None = None,
    role: str | None = None,
    round_no: int | None = None,
    tags: list[str] | None = None,
) -> list[dict[str, object]]:
    with session_scope() as session:
        query = session.query(QuestionBankItem)
        if company:
            query = query.filter(QuestionBankItem.company == company)
        if role:
            query = query.filter(QuestionBankItem.role == role)
        if round_no is not None:
            query = query.filter(QuestionBankItem.round == round_no)
        rows = query.all()
        result: list[dict[str, object]] = []
        for row in rows:
            row_tags = json.loads(row.tags_json or "[]")
            if tags and not set(tags).issubset(set(row_tags)):
                continue
            result.append(
                {
                    "id": row.id,
                    "company": row.company,
                    "role": row.role,
                    "round": row.round,
                    "question": row.question,
                    "tags": row_tags,
                    "source_ref": row.source_ref,
                }
            )
        return result
