"""Best-effort parsing of Russian deadline phrases typed into the /task wizard."""
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from app.core.errors import InvalidDeadline
from app.core.timeutils import get_zone

DEFAULT_TIME = time(18, 0)
_WEEKDAYS = (("понедельник", 0), ("вторник", 1), ("сред", 2), ("четверг", 3), ("пятниц", 4), ("суббот", 5),
             ("воскресень", 6))
_SHORT_WD = {"пн": 0, "вт": 1, "ср": 2, "чт": 3, "пт": 4, "сб": 5, "вс": 6}

RE_IN = re.compile(r"(?<!\w)через\s+(?:(\d{1,3})\s*)?(полчаса|минут\w*|мин(?!\w)|час\w*|ч(?!\w)|дн\w*|день|недел\w*)", re.I)
RE_DATE = re.compile(r"(?<![\d:.])(\d{1,2})\.(\d{1,2})(?:\.(\d{4}|\d{2}))?(?![\d:])")
RE_REL = re.compile(r"(?<!\w)(сегодня|завтра|послезавтра)(?!\w)", re.I)
RE_WD = re.compile(r"(?<!\w)(понедельник\w*|вторник\w*|сред[аыуе](?!\w)|четверг\w*|пятниц\w*|суббот\w*|"
                   r"воскресень\w*|пн|вт|ср|чт|пт|сб|вс)(?!\w)", re.I)
RE_MONTH = re.compile(r"(?<![\d\w])(\d{1,2})\s+(янв\w*|фев\w*|мар\w*|апр\w*|ма[йяе](?!\w)|июн\w*|июл\w*|авг\w*|"
                      r"сен\w*|окт\w*|ноя\w*|дек\w*)(?:\s+(\d{4})(?:\s*г(?:ода|\.)?)?)?(?!\w)", re.I)
_MONTHS = {"янв": 1, "фев": 2, "мар": 3, "апр": 4, "ма": 5, "июн": 6, "июл": 7, "авг": 8, "сен": 9, "окт": 10,
           "ноя": 11, "дек": 12}
RE_HHMM = re.compile(r"(?<![\d.])([01]?\d|2[0-3]):([0-5]\d)(?!\d)")
RE_HOUR_PERIOD = re.compile(r"(?<!\w)(?:в|к)\s+(\d{1,2})\s*(?:час\w*\s*)?(утра|дня|вечера|ночи)(?!\w)", re.I)
RE_HOUR = re.compile(r"(?<!\w)(?:в|к)\s+(\d{1,2})\s+час\w*(?!\w)", re.I)


@dataclass
class DeadlineHit:
    at: datetime  # aware, UTC
    spans: list[tuple[int, int]]


def _find_time(text: str):
    m = RE_HHMM.search(text)
    if m:
        return time(int(m[1]), int(m[2])), m.span()
    m = RE_HOUR_PERIOD.search(text)
    if m:
        h, period = int(m[1]), m[2].lower()
        if period in ("дня", "вечера") and h < 12:
            h += 12
        if period == "ночи" and h == 12:
            h = 0
        if 0 <= h <= 23:
            return time(h, 0), m.span()
    m = RE_HOUR.search(text)
    if m and 0 <= int(m[1]) <= 23:
        return time(int(m[1]), 0), m.span()
    return None


def _weekday(word: str) -> int:
    w = word.lower()
    if w in _SHORT_WD:
        return _SHORT_WD[w]
    return next(n for stem, n in _WEEKDAYS if w.startswith(stem))


def find_deadline(text: str, tz_name: str, now: datetime) -> DeadlineHit | None:
    tz = get_zone(tz_name)
    local_now = now.astimezone(tz)
    today = local_now.date()
    t = _find_time(text)
    tm, spans = (t[0], [t[1]]) if t else (None, [])

    m = RE_IN.search(text)
    if m:
        n = int(m[1]) if m[1] else 1
        unit = m[2].lower()
        if unit.startswith("полчас"):
            return DeadlineHit(now + timedelta(minutes=30), [m.span()])
        if unit.startswith("мин"):
            return DeadlineHit(now + timedelta(minutes=n), [m.span()])
        if unit.startswith("ч"):
            return DeadlineHit(now + timedelta(hours=n), [m.span()])
        days = n * 7 if unit.startswith("недел") else n
        day = today + timedelta(days=days)
        return DeadlineHit(datetime.combine(day, tm or DEFAULT_TIME, tz).astimezone(timezone.utc), spans + [m.span()])

    day: date | None = None
    m = RE_DATE.search(text)
    if m:
        try:
            year = int(m[3]) if m[3] else today.year
            year = year + 2000 if year < 100 else year
            day = date(year, int(m[2]), int(m[1]))
            if not m[3] and day < today:
                day = date(year + 1, day.month, day.day)
            spans.append(m.span())
        except ValueError:
            day = None
    if day is None and (m := RE_MONTH.search(text)):
        word = m[2].lower()
        month = _MONTHS.get(word[:3]) or _MONTHS["ма"]
        try:
            year = int(m[3]) if m[3] else today.year
            day = date(year, month, int(m[1]))
            if not m[3] and day < today:
                day = date(year + 1, month, int(m[1]))
            spans.append(m.span())
        except ValueError:
            day = None
    if day is None and (m := RE_REL.search(text)):
        day = today + timedelta(days={"сегодня": 0, "завтра": 1, "послезавтра": 2}[m[1].lower()])
        spans.append(m.span())
    if day is None and (m := RE_WD.search(text)):
        wd = _weekday(m[1])
        delta = (wd - today.weekday()) % 7
        day = today + timedelta(days=delta)
        if delta == 0 and datetime.combine(day, tm or DEFAULT_TIME, tz) <= local_now:
            day += timedelta(days=7)
        spans.append(m.span())

    if day is None:
        if tm is None:
            return None
        at = datetime.combine(today, tm, tz)
        if at <= local_now:
            at = datetime.combine(today + timedelta(days=1), tm, tz)
        return DeadlineHit(at.astimezone(timezone.utc), spans)
    return DeadlineHit(datetime.combine(day, tm or DEFAULT_TIME, tz).astimezone(timezone.utc), spans)


def parse_deadline_input(text: str, tz_name: str, now: datetime) -> datetime:
    hit = find_deadline(text or "", tz_name, now)
    if hit is None:
        raise InvalidDeadline("Не понял время. Примеры: 18:00, завтра 10:00, пятница 15:00, 05.10 18:00, 21 октября 11:50, через 2 часа")
    return hit.at
