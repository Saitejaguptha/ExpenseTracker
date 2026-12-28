"""Date parsing, and what "today" and "this month" mean."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y")
MONTH_FORMATS = ("%Y-%m", "%m-%Y", "%Y/%m", "%m/%Y")


def parse_date(value: object) -> date:
    """Read a YYYY-MM-DD or DD-MM-YYYY date."""
    parsed = _parse(value, DATE_FORMATS)
    if parsed is None:
        raise ValueError("Invalid date. Use YYYY-MM-DD or DD-MM-YYYY")
    return parsed


def parse_month(value: object) -> date:
    """Read a YYYY-MM or MM-YYYY month as its first day."""
    parsed = _parse(value, MONTH_FORMATS)
    if parsed is None:
        raise ValueError("Invalid month. Use YYYY-MM, for example 2026-01")
    return parsed


def _parse(value: object, formats: tuple[str, ...]) -> date | None:
    """Try parsing a date or string against the given strptime formats."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        for date_format in formats:
            try:
                return datetime.strptime(value.strip(), date_format).date()
            except ValueError:
                continue
    return None


def today(timezone: str) -> date:
    """Return today's date in the configured timezone."""
    return datetime.now(ZoneInfo(timezone)).date()


def month_start(day: date) -> date:
    """Return the first day of the given date's month."""
    return day.replace(day=1)


def month_end(day: date) -> date:
    """Return the last day of the given date's month."""
    next_month = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    return next_month - timedelta(days=1)
