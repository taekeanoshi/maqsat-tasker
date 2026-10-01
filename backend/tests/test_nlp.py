from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import pytest
from app.core.errors import InvalidDeadline
from app.core.nlp import parse_deadline_input

TZ = "Asia/Almaty"
Z = ZoneInfo(TZ)
NOW = datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc)  # 14:00 in Almaty


def local(days, h, m=0):
    d = NOW.astimezone(Z).date() + timedelta(days=days)
    return datetime(d.year, d.month, d.day, h, m, tzinfo=Z).astimezone(timezone.utc)


@pytest.mark.parametrize("text,expected", [
    ("18:00", local(0, 18)),
    ("10:00", local(1, 10)),            # already passed today -> tomorrow
    ("завтра 10:00", local(1, 10)),
    ("завтра в 10 утра", local(1, 10)),
    ("послезавтра", local(2, 18)),      # no time -> 18:00
    ("в 6 вечера", local(0, 18)),
    ("сегодня в 20 часов", local(0, 20)),
    ("через 3 дня", local(3, 18)),
])
def test_relative_phrases(text, expected):
    assert parse_deadline_input(text, TZ, NOW) == expected


def test_explicit_dates():
    assert parse_deadline_input("05.10 18:00", TZ, NOW) == datetime(2026, 10, 5, 13, 0, tzinfo=timezone.utc)
    assert parse_deadline_input("05.10.2026 18:00", TZ, NOW) == datetime(2026, 10, 5, 13, 0, tzinfo=timezone.utc)
    assert parse_deadline_input("01.01 09:00", TZ, NOW).year == 2027  # past date without a year -> next year


def test_durations():
    assert parse_deadline_input("через 2 часа", TZ, NOW) == NOW + timedelta(hours=2)
    assert parse_deadline_input("через полчаса", TZ, NOW) == NOW + timedelta(minutes=30)


def test_weekday_is_next_occurrence():
    at = parse_deadline_input("пятница 15:00", TZ, NOW).astimezone(Z)
    assert at.weekday() == 4 and at.hour == 15 and 0 < (at.date() - NOW.astimezone(Z).date()).days <= 7
    assert parse_deadline_input("до пятницы", TZ, NOW).astimezone(Z).hour == 18


def test_garbage_is_rejected():
    with pytest.raises(InvalidDeadline):
        parse_deadline_input("когда-нибудь потом", TZ, NOW)
