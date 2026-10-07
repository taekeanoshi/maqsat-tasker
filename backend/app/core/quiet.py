"""Quiet hours: automatic bot messages are held inside a local-time window (e.g. 22:30-07:00)."""
from datetime import datetime, time, timedelta, timezone
from app.core.timeutils import get_zone


def window(spec: str) -> tuple[time, time] | None:
    try:
        a, b = (x.strip() for x in (spec or "").split("-"))
        start = time(*map(int, a.split(":")))
        end = time(*map(int, b.split(":")))
    except (ValueError, TypeError):
        return None
    return None if start == end else (start, end)


def is_quiet(at: datetime, tz_name: str, spec: str) -> bool:
    w = window(spec)
    if w is None:
        return False
    t = at.astimezone(get_zone(tz_name)).time()
    start, end = w
    return (start <= t or t < end) if start > end else (start <= t < end)


def quiet_ends(at: datetime, tz_name: str, spec: str) -> datetime:
    """When the current quiet window ends (UTC). Returns `at` itself if not in quiet hours."""
    if not is_quiet(at, tz_name, spec):
        return at
    tz = get_zone(tz_name)
    local = at.astimezone(tz)
    _, end = window(spec)
    day = local.date() if local.time() < end else local.date() + timedelta(days=1)
    return datetime.combine(day, end, tz).astimezone(timezone.utc)
