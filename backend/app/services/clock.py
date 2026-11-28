"""Time helpers. Store UTC; compute Facility-local dates for queues and tokens."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo


def utcnow() -> datetime:
    return datetime.now(UTC)


def local_today(timezone: str) -> date:
    return datetime.now(ZoneInfo(timezone)).date()


def as_utc(value: datetime) -> datetime:
    """Database values come back timezone-aware; guard against naive values in tests."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)
