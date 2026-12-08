"""事实台账：确认/引用校验（INV-01、INV-02）。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from jobpilot.db.base import session_scope
from jobpilot.db.models import Fact
from jobpilot.domain.errors import FactNotFoundError, UnconfirmedFactError
from jobpilot.domain.events import record


def confirm_fact(fact_id: str, trace_id: str = "", *, session: Session | None = None) -> None:
    """只允许 unconfirmed → confirmed；重复确认幂等。"""

    def _apply(own: Session) -> None:
        fact = own.get(Fact, fact_id)
        if fact is None:
            raise FactNotFoundError(f"fact not found: {fact_id}")
        if fact.confirmed:
            return
        fact.confirmed = True
        own.flush()
        record(fact_id, "fact_confirmed", {"fact_id": fact_id}, trace_id, session=own)

    if session is not None:
        _apply(session)
        return
    with session_scope() as own:
        _apply(own)


def assert_citable(fact_ids: list[str], *, session: Session | None = None) -> None:
    """任一未确认/不存在的事实 → UnconfirmedFactError。"""
    if not fact_ids:
        return
    with (session_scope() if session is None else _NullScope(session)) as own:
        rows = own.query(Fact).filter(Fact.id.in_(fact_ids)).all()
        found = {row.id: row for row in rows}
        missing = [fid for fid in fact_ids if fid not in found]
        if missing:
            raise UnconfirmedFactError(f"fact not found: {missing}")
        bad = [fid for fid, row in found.items() if not row.confirmed]
        if bad:
            raise UnconfirmedFactError(f"unconfirmed facts: {bad}")


class _NullScope:
    def __init__(self, session: Session) -> None:
        self.session = session

    def __enter__(self) -> Session:
        return self.session

    def __exit__(self, *args: object) -> None:
        return None
