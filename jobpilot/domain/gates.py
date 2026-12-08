"""四道闸门：风险锁 → 休息日 → 时间窗 → 日额度。顺序固定、不可配置调换（INV-05）。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from jobpilot.config import SendSettings
from jobpilot.domain.clock import SHANGHAI, in_window
from jobpilot.domain.types import GateDecision

GATE_SEQUENCE: tuple[str, ...] = ("risk_lock", "rest_day", "time_window", "daily_quota")

CheckFn = Callable[[], str | None]


def check_risk_lock(locked_until: datetime | None, now: datetime) -> str | None:
    if locked_until is None:
        return None
    lock_until = locked_until
    if lock_until.tzinfo is None:
        lock_until = lock_until.replace(tzinfo=SHANGHAI)
    if lock_until > now:
        return f"risk_locked_until={lock_until.isoformat()}"
    return None


def check_rest_day(now: datetime, rest_days: list[int]) -> str | None:
    weekday = now.astimezone(SHANGHAI).weekday()
    if weekday in rest_days:
        return f"rest_day={weekday}"
    return None


def check_time_window(now: datetime, start: str, end: str) -> str | None:
    if not in_window(now, start, end):
        return f"out_of_window={start}-{end}"
    return None


def check_daily_quota(sent_today: int, cap: int, hard_limit: int = 100) -> str | None:
    effective = min(cap, hard_limit)
    if sent_today >= effective:
        return f"quota_exhausted={sent_today}/{effective}"
    return None


def gate(
    now: datetime,
    cfg: SendSettings,
    sent_today: int,
    *,
    locked_until: datetime | None = None,
    hard_limit: int = 100,
    hooks: dict[str, CheckFn] | None = None,
) -> GateDecision:
    """按固定顺序执行四道闸门；任一未过立即返回。"""
    hooks = hooks or {}
    decision = GateDecision()
    checks: dict[str, CheckFn] = {
        "risk_lock": lambda: check_risk_lock(locked_until, now),
        "rest_day": lambda: check_rest_day(now, cfg.rest_days),
        "time_window": lambda: check_time_window(now, cfg.window_start, cfg.window_end),
        "daily_quota": lambda: check_daily_quota(sent_today, cfg.daily_cap, hard_limit),
    }
    for name in GATE_SEQUENCE:
        decision.checked.append(name)
        reason = hooks.get(name, checks[name])()
        if reason is not None:
            decision.allowed = False
            decision.gate = name
            decision.reason = reason
            decision.risk_locked = name == "risk_lock"
            return decision
    decision.allowed = True
    return decision
