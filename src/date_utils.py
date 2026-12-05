"""Shared date and time utilities used across the project."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

# Standard day-of-week names in order (Monday = 0, Sunday = 6)
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# Mapping from day abbreviation to weekday number (0-6)
DAY_TO_WEEKDAY = {name: i for i, name in enumerate(DAY_NAMES)}

# Event data is for NYC, so "today" means the New York calendar date, not UTC.
EASTERN_TZ = ZoneInfo("America/New_York")


def today_eastern(now: datetime | None = None) -> date:
    """Current calendar date in America/New_York (``now`` is injectable for tests)."""
    moment = now if now is not None else datetime.now(UTC)
    return moment.astimezone(EASTERN_TZ).date()
