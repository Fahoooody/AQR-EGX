"""When a daily bar became public: Cairo session close plus the calendar's publish lag, as UTC."""
from datetime import date, datetime, timedelta, timezone

from egxlab.staging.core import CAIRO, EgxCalendar


def bar_available_at(trade_date: date, calendar: EgxCalendar | None = None) -> datetime:
    cal = calendar or EgxCalendar.load()
    close_t = cal.session_hours(trade_date).close_local
    close = datetime.combine(trade_date, close_t, CAIRO) + timedelta(minutes=cal.publish_lag_minutes)
    return close.astimezone(timezone.utc)


def make_available_at(calendar: EgxCalendar | None):
    """Memoised bar_available_at over one calendar (a million rows share a few thousand dates)."""
    cal, memo = calendar or EgxCalendar.load(), {}
    return lambda d: memo.setdefault(d, bar_available_at(d, cal))
