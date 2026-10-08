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
# "в 10" without "часов": only used when the phrase clearly talks about time (reminders, or a day is named)
RE_HOUR_BARE = re.compile(r"(?<!\w)(?:в|к)\s+(\d{1,2})(?=\s|$|[,.!?;:])(?!\s+(?:числ|раз|чел|шт|мин|%))", re.I)
RE_DAYPART = re.compile(r"(?<!\w)(утром|дн[её]м|вечером|ночью)(?!\w)", re.I)
_DAYPART = {"утром": time(9, 0), "днём": time(13, 0), "днем": time(13, 0), "вечером": time(19, 0),
            "ночью": time(23, 0)}


@dataclass
class DeadlineHit:
    at: datetime  # aware, UTC
    spans: list[tuple[int, int]]


def _find_time(text: str, bare: bool = False):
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
    if bare:
        m = RE_HOUR_BARE.search(text)
        if m and 0 <= int(m[1]) <= 23:
            h = int(m[1])
            if 1 <= h <= 6:  # "в 3" in everyday speech is 15:00; mornings are said explicitly ("в 6 утра")
                h += 12
            return time(h, 0), m.span()
        m = RE_DAYPART.search(text)
        if m:
            return _DAYPART[m[1].lower()], m.span()
    return None


def _weekday(word: str) -> int:
    w = word.lower()
    if w in _SHORT_WD:
        return _SHORT_WD[w]
    return next(n for stem, n in _WEEKDAYS if w.startswith(stem))


def _names_day(text: str) -> bool:
    return any(r.search(text) for r in (RE_REL, RE_WD, RE_DATE, RE_MONTH))


def find_deadline(text: str, tz_name: str, now: datetime, bare_hour: bool = False) -> DeadlineHit | None:
    tz = get_zone(tz_name)
    local_now = now.astimezone(tz)
    today = local_now.date()
    t = _find_time(text, bare=bare_hour or _names_day(text))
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


# ---------------------------------------------------------------- recurring phrases and free-text reminders

REPEATS = ("NONE", "DAILY", "WEEKDAYS", "WEEKLY", "MONTHLY", "YEARLY")
REPEAT_DEFAULT_TIME = time(10, 0)
_WD_WORD = r"(понедельник\w*|вторник\w*|сред\w*|четверг\w*|пятниц\w*|суббот\w*|воскресень\w*)"
RE_EVERY = [
    ("DAILY_MORNING", re.compile(r"(?<!\w)кажд\w*\s+утр\w*(?!\w)", re.I)),
    ("DAILY_EVENING", re.compile(r"(?<!\w)кажд\w*\s+вечер\w*(?!\w)", re.I)),
    ("WEEKDAYS", re.compile(r"(?<!\w)(?:по\s+будн\w*|в\s+будни|кажд\w*\s+будн\w*(?:\s+д\w*)?)(?!\w)", re.I)),
    ("DAILY", re.compile(r"(?<!\w)(?:кажд\w*\s+(?:день|сутки)|ежедневно)(?!\w)", re.I)),
    ("WEEKLY_DAY", re.compile(r"(?<!\w)(?:кажд\w*|по)\s+" + _WD_WORD + r"(?!\w)", re.I)),
    ("WEEKLY", re.compile(r"(?<!\w)(?:кажд\w*\s+недел\w*|еженедельно)(?!\w)", re.I)),
    ("MONTHLY_DAY", re.compile(r"(?<!\w)(?:кажд\w*\s+)?(\d{1,2})(?:-?(?:го|е|ое))?\s+числ\w*(?:\s+кажд\w*\s+месяц\w*)?(?!\w)", re.I)),
    ("MONTHLY", re.compile(r"(?<!\w)(?:кажд\w*\s+месяц\w*|ежемесячно)(?!\w)", re.I)),
    ("YEARLY", re.compile(r"(?<!\w)(?:кажд\w*\s+год\w*|ежегодно)(?!\w)", re.I)),
]


@dataclass
class RepeatHit:
    rule: str          # DAILY | WEEKDAYS | WEEKLY | MONTHLY | YEARLY
    at: datetime       # first occurrence, aware UTC
    anchor_day: int | None
    spans: list[tuple[int, int]]


def _clamp_day(y: int, m: int, d: int) -> date:
    import calendar
    return date(y, m, min(d, calendar.monthrange(y, m)[1]))


def next_occurrence(rule: str, prev: datetime, tz_name: str, anchor_day: int | None = None) -> datetime:
    """The occurrence after `prev` (same local time of day)."""
    tz = get_zone(tz_name)
    loc = prev.astimezone(tz)
    d, tm = loc.date(), loc.time().replace(tzinfo=None)
    if rule == "DAILY":
        d += timedelta(days=1)
    elif rule == "WEEKDAYS":
        d += timedelta(days=1)
        while d.weekday() >= 5:
            d += timedelta(days=1)
    elif rule == "WEEKLY":
        d += timedelta(days=7)
    elif rule == "MONTHLY":
        y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
        d = _clamp_day(y, m, anchor_day or d.day)
    elif rule == "YEARLY":
        d = _clamp_day(d.year + 1, d.month, anchor_day or d.day)
    else:
        raise ValueError(rule)
    return datetime.combine(d, tm, tz).astimezone(timezone.utc)


def find_repeat(text: str, tz_name: str, now: datetime) -> RepeatHit | None:
    tz = get_zone(tz_name)
    local_now = now.astimezone(tz)
    today = local_now.date()
    for kind, rx in RE_EVERY:
        m = rx.search(text)
        if not m:
            continue
        spans = [m.span()]
        rest = text[:m.start()] + " " * (m.end() - m.start()) + text[m.end():]
        t = _find_time(rest, bare=True)
        default = {"DAILY_MORNING": time(9, 0), "DAILY_EVENING": time(20, 0)}.get(kind, REPEAT_DEFAULT_TIME)
        tm = t[0] if t else default
        if t:
            spans.append(t[1])
        rule, anchor = kind, None
        if kind in ("DAILY_MORNING", "DAILY_EVENING", "DAILY"):
            rule, d = "DAILY", today
        elif kind == "WEEKDAYS":
            d = today
            while d.weekday() >= 5:
                d += timedelta(days=1)
        elif kind in ("WEEKLY_DAY", "WEEKLY"):
            wd = _weekday(m[1]) if kind == "WEEKLY_DAY" else None
            if wd is None and (w := RE_WD.search(rest)):
                wd = _weekday(w[1])
                spans.append(w.span())
            wd = today.weekday() if wd is None else wd
            rule, d = "WEEKLY", today + timedelta(days=(wd - today.weekday()) % 7)
        elif kind in ("MONTHLY_DAY", "MONTHLY"):
            anchor = int(m[1]) if kind == "MONTHLY_DAY" else None
            if anchor is None and (dm := RE_DATE.search(rest)):
                anchor = int(dm[1])
                spans.append(dm.span())
            anchor = anchor or today.day
            if not 1 <= anchor <= 31:
                return None
            rule, d = "MONTHLY", _clamp_day(today.year, today.month, anchor)
        else:  # YEARLY
            month, day_n = today.month, today.day
            if (mm := RE_MONTH.search(rest)):
                word = mm[2].lower()
                month, day_n = _MONTHS.get(word[:3]) or _MONTHS["ма"], int(mm[1])
                spans.append(mm.span())
            elif (dm := RE_DATE.search(rest)):
                month, day_n = int(dm[2]), int(dm[1])
                spans.append(dm.span())
            if not (1 <= month <= 12 and 1 <= day_n <= 31):
                return None
            anchor, d = day_n, _clamp_day(today.year, month, day_n)
        for _, other in RE_EVERY:  # "ежемесячно 15 числа": both phrases describe the rule
            for om in other.finditer(text):
                if all(om.end() <= a or om.start() >= b for a, b in spans):
                    spans.append(om.span())
        at = datetime.combine(d, tm, tz).astimezone(timezone.utc)
        if rule == "YEARLY" and d < today:
            at = next_occurrence("YEARLY", at, tz_name, anchor)
        while at <= now:  # first occurrence must be in the future
            at = next_occurrence(rule, at, tz_name, anchor)
        return RepeatHit(rule, at, anchor, spans)
    return None


RE_TRIGGER = re.compile(r"^\s*(?:пожалуйста[,\s]+)?(?:напомн\w*|напоминани\w*)(?:\s+(?:мне|нам))?(?:\s+пожалуйста)?[\s,:\-—]*",
                        re.I)
RE_CONNECTOR = re.compile(r"^\s*(?:о\s+том,?\s+что(?:бы)?|что(?:бы)?|про|об?|насчёт|насчет)(?!\w)[\s,:\-—]*", re.I)


def is_reminder_request(text: str) -> bool:
    return bool(RE_TRIGGER.match(text or ""))


@dataclass
class ReminderPhrase:
    text: str
    at: datetime | None
    repeat: str = "NONE"
    anchor_day: int | None = None


def _strip(text: str, spans: list[tuple[int, int]]) -> str:
    chars = list(text)
    for a, b in spans:
        pre = re.search(r"(?<!\w)(?:в|к|на)\s+$", text[:a], re.I)  # "в 10:00" -> drop the preposition too
        if pre:
            a = pre.start()
        for i in range(a, b):
            chars[i] = " "
    out = re.sub(r"\s+", " ", "".join(chars)).strip(" ,.;:-—")
    out = re.sub(r"\s+([,.!?])", r"\1", out)
    for _ in range(2):
        out = RE_CONNECTOR.sub("", out).strip(" ,.;:-—")
    out = re.sub(r"(?<!\w)(?:в|к|на)\s*$", "", out).strip(" ,.;:-—")  # dangling preposition after cutting the time
    return out[:1].upper() + out[1:]


def parse_reminder_phrase(text: str, tz_name: str, now: datetime) -> ReminderPhrase:
    """'напомни завтра в 10 позвонить маме' -> ('Позвонить маме', tomorrow 10:00).
    'каждый понедельник в 10 отчёт' -> weekly. Time may be missing (at=None)."""
    body = RE_TRIGGER.sub("", text or "", count=1)
    rep = find_repeat(body, tz_name, now)
    if rep:
        return ReminderPhrase(_strip(body, rep.spans), rep.at, rep.rule, rep.anchor_day)
    hit = find_deadline(body, tz_name, now, bare_hour=True)
    if hit is None:
        return ReminderPhrase(_strip(body, []), None)
    return ReminderPhrase(_strip(body, hit.spans), hit.at)
