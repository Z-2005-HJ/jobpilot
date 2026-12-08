"""时间口径：统一 Asia/Shanghai 自然日，只在这里实现一次。"""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")


def now_shanghai() -> datetime:
    return datetime.now(tz=SHANGHAI)


def today_shanghai(now: datetime | None = None) -> date:
    return (now or now_shanghai()).astimezone(SHANGHAI).date()


def date_key(now: datetime | None = None) -> str:
    return today_shanghai(now).isoformat()


def parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def in_window(now: datetime, start: str, end: str) -> bool:
    local = now.astimezone(SHANGHAI)
    return parse_hhmm(start) <= local.time() <= parse_hhmm(end)
