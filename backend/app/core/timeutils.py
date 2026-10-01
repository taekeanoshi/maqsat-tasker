from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from app.core.errors import InvalidDeadline, InvalidInput

FMT = "%d.%m.%Y %H:%M"
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        raise InvalidInput(f"Неизвестный часовой пояс: {name}")


def parse_local_deadline(text: str, tz_name: str) -> datetime:
    """'05.10.2026 18:00' in group tz -> aware UTC datetime."""
    try:
        naive = datetime.strptime(text.strip(), FMT)
    except ValueError:
        raise InvalidDeadline()
    return naive.replace(tzinfo=get_zone(tz_name)).astimezone(timezone.utc)


def to_local(dt: datetime, tz_name: str) -> datetime:
    return dt.astimezone(get_zone(tz_name))


def fmt_short(dt: datetime | None, tz_name: str) -> str:
    if dt is None:
        return "без дедлайна"
    l = to_local(dt, tz_name)
    return f"{l:%d.%m} • {l:%H:%M}"


def fmt_long(dt: datetime | None, tz_name: str) -> str:
    if dt is None:
        return "без дедлайна"
    l = to_local(dt, tz_name)
    return f"{l.day} {MONTHS[l.month - 1]} • {l:%H:%M}"
