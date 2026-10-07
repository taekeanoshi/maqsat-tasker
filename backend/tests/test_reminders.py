from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo
import pytest
from aiogram import Bot
from aiogram.methods import DeleteMessage, EditMessageText, SendMessage
from sqlalchemy import select
from app.core import quiet
from app.core.config import get_settings
from app.core.errors import DeadlineInPast
from app.core.nlp import parse_deadline_input
from app.database.models import DigestLog, Notification, Reminder, ReminderDraft, ScheduledDeletion, TaskDraft
from app.scheduler.deadline_scheduler import run_once
from app.services.digest_service import send_due_digests
from app.services.reminder_service import ReminderService, available_leads, deliver_due_reminders
from app.services.task_service import TaskService
from app.services.telegram_service import PermanentSendError, gcal_link, task_gcal_link
from tests.conftest import FakeSender
from tests.test_bot_wizard_flow import GROUP, FakeTelegram, cb, feed, make_dp, msg

TZ = ZoneInfo("Asia/Almaty")


def local(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=TZ).astimezone(timezone.utc)


# --- parsing ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("21 октября 11:50", local(2026, 10, 21, 11, 50)),
    ("21 окт", local(2026, 10, 21, 18)),
    ("3 марта в 9 утра", local(2027, 3, 3, 9)),           # already past this year -> next year
    ("5 мая 10:00", local(2027, 5, 5, 10)),
    ("1 января 2027 08:15", local(2027, 1, 1, 8, 15)),
    ("25 декабря 2026 года 15:00", local(2026, 12, 25, 15)),
])
def test_month_names(text, expected):
    now = local(2026, 10, 8, 12)
    assert parse_deadline_input(text, "Asia/Almaty", now) == expected


# --- quiet hours -----------------------------------------------------------------------------------------

def test_quiet_window_crosses_midnight():
    spec = "22:30-07:00"
    assert quiet.is_quiet(local(2026, 10, 8, 23), "Asia/Almaty", spec)
    assert quiet.is_quiet(local(2026, 10, 8, 3), "Asia/Almaty", spec)
    assert not quiet.is_quiet(local(2026, 10, 8, 7), "Asia/Almaty", spec)
    assert not quiet.is_quiet(local(2026, 10, 8, 22, 29), "Asia/Almaty", spec)
    assert quiet.quiet_ends(local(2026, 10, 8, 23), "Asia/Almaty", spec) == local(2026, 10, 9, 7)
    assert quiet.quiet_ends(local(2026, 10, 9, 2), "Asia/Almaty", spec) == local(2026, 10, 9, 7)
    assert not quiet.is_quiet(local(2026, 10, 8, 23), "Asia/Almaty", "")


async def test_quiet_hours_hold_automatic_notifications(session_factory, session, world, monkeypatch):
    monkeypatch.setattr(get_settings(), "quiet_hours", "22:30-07:00")
    night = local(2026, 10, 8, 23)
    await TaskService.create_task(session, world["g1"].id, world["alice"], world["bob"].id, "Отчёт",
                                  night + timedelta(days=2), now=night)
    await session.commit()
    sender = FakeSender()
    await run_once(session_factory, sender, "maksatasker_bot", now=night)
    assert sender.sent == []                                        # nothing at night
    async with session_factory() as s:
        n = (await s.execute(select(Notification).where(Notification.notification_type == "TASK_ASSIGNED"))).scalar_one()
        assert n.status == "PENDING" and n.scheduled_at == local(2026, 10, 9, 7)
    await run_once(session_factory, sender, "maksatasker_bot", now=local(2026, 10, 9, 7, 1))
    assert any("Вам назначена задача" in t for _, t, _ in sender.sent)
    assert sender.buttons[0][0][0].startswith("📅")                 # Google Calendar button on the assignment


async def test_user_reminders_ignore_quiet_hours(session_factory, session, world, monkeypatch):
    monkeypatch.setattr(get_settings(), "quiet_hours", "22:30-07:00")
    night = local(2026, 10, 8, 23, 30)
    await ReminderService.create_direct(session, world["bob"].id, "Позвонить маме", night, "AT",
                                        now=night - timedelta(hours=2))
    await session.commit()
    sender = FakeSender()
    assert await deliver_due_reminders(session_factory, sender, night, "Asia/Almaty") == 1
    chat, text, _ = sender.sent[0]
    assert chat == 2 and "Позвонить маме" in text
    assert "calendar.google.com" in sender.buttons[0][0][1]


# --- service ---------------------------------------------------------------------------------------------

def test_available_leads():
    now = local(2026, 10, 8, 12)
    assert available_leads(now + timedelta(days=2), now) == ["AT", "H1", "D1"]
    assert available_leads(now + timedelta(hours=3), now) == ["AT", "H1"]
    assert available_leads(now + timedelta(minutes=30), now) == ["AT"]


async def test_create_and_deliver_once(session_factory, session, world):
    now = local(2026, 10, 8, 12)
    r = await ReminderService.create_direct(session, world["alice"].id, "Встреча", now + timedelta(days=1), "H1",
                                            now=now)
    await session.commit()
    assert r.remind_at == now + timedelta(hours=23)
    sender = FakeSender()
    assert await deliver_due_reminders(session_factory, sender, now + timedelta(hours=22), "Asia/Almaty") == 0
    assert await deliver_due_reminders(session_factory, sender, now + timedelta(hours=23), "Asia/Almaty") == 1
    assert await deliver_due_reminders(session_factory, sender, now + timedelta(hours=23, minutes=1), "Asia/Almaty") == 0
    assert len(sender.sent) == 1 and "через 1 час" in sender.sent[0][1]
    with pytest.raises(DeadlineInPast):
        await ReminderService.create_direct(session, world["alice"].id, "x", now + timedelta(minutes=10), "H1", now=now)


async def test_never_started_bot_marks_failed(session_factory, session, world):
    now = local(2026, 10, 8, 12)
    await ReminderService.create_direct(session, world["alice"].id, "x", now + timedelta(hours=1), "AT", now=now)
    await session.commit()
    await deliver_due_reminders(session_factory, FakeSender(fail=PermanentSendError("Forbidden")),
                                now + timedelta(hours=1), "Asia/Almaty")
    async with session_factory() as s:
        assert (await s.execute(select(Reminder))).scalar_one().status == "FAILED"


async def test_cancel_is_owner_only(session, world):
    now = local(2026, 10, 8, 12)
    r = await ReminderService.create_direct(session, world["alice"].id, "x", now + timedelta(hours=5), "AT", now=now)
    from app.core.errors import NotFound
    with pytest.raises(NotFound):
        await ReminderService.cancel(session, r.id, world["bob"].id)
    assert (await ReminderService.cancel(session, r.id, world["alice"].id)).status == "CANCELLED"


# --- digest plaque ---------------------------------------------------------------------------------------

async def test_personal_morning_digest_has_reminders_plaque(session_factory, session, world):
    day = date(2026, 10, 9)
    morning = local(2026, 10, 9, 7, 5)
    await ReminderService.create_direct(session, world["carol"].id, "Забрать документы", local(2026, 10, 9, 15),
                                        "H1", now=morning - timedelta(days=1))
    await session.commit()
    sender = FakeSender()
    await send_due_digests(session_factory, sender, morning)
    personal = [t for chat, t, _ in sender.sent if chat == 3]
    assert len(personal) == 1                                         # carol has no tasks, only a reminder
    assert "🔔 <b>Напоминания на сегодня</b>" in personal[0] and "15:00 Забрать документы" in personal[0]
    assert all(chat != 2 for chat, _, _ in sender.sent)               # bob has nothing today: no DM
    async with session_factory() as s:
        assert (await s.execute(select(DigestLog).where(DigestLog.chat_id == 3, DigestLog.for_date == day))).scalar()


# --- Google Calendar -------------------------------------------------------------------------------------

def test_gcal_template_link():
    start = datetime(2026, 10, 21, 6, 50, tzinfo=timezone.utc)
    q = parse_qs(urlsplit(gcal_link("Встреча", start, details="d")).query)
    assert q["action"] == ["TEMPLATE"] and q["text"] == ["Встреча"]
    assert q["dates"] == ["20261021T065000Z/20261021T072000Z"]


async def test_task_gcal_link_ends_at_deadline(session, world):
    dl = datetime(2026, 10, 21, 13, 0, tzinfo=timezone.utc)
    t = await TaskService.create_task(session, world["g1"].id, world["alice"], world["bob"].id, "Отчёт", dl,
                                      now=dl - timedelta(days=3))
    q = parse_qs(urlsplit(task_gcal_link(t)).query)
    assert q["dates"] == ["20261021T123000Z/20261021T130000Z"]


# --- bot flow --------------------------------------------------------------------------------------------

async def test_remind_wizard_end_to_end(session_factory, world):
    tg = FakeTelegram()
    bot = Bot("123456:TEST_TOKEN", session=tg)
    dp = make_dp(session_factory)

    await feed(dp, bot, msg(1, "/remind", 1))
    assert "Когда?" in tg.texts(SendMessage)[-1]
    mid = tg._mid
    await feed(dp, bot, msg(2, "завтра 10:00", 2))                   # someone else's message is ignored
    assert tg.texts(EditMessageText) == []
    year = datetime.now(TZ).year + 1
    await feed(dp, bot, msg(1, f"21 октября {year} 11:50", 3))
    assert "Что напомнить" in tg.texts(EditMessageText)[-1]
    await feed(dp, bot, msg(1, "Сдать отчёт", 4))
    edit = [c for c in tg.calls if isinstance(c, EditMessageText)][-1]
    assert "Когда прислать" in edit.text
    labels = [b.text for row in edit.reply_markup.inline_keyboard for b in row]
    assert {"В это время", "За 1 час", "За 1 день", "✏️ Своё время"} <= set(labels)
    deleted = {c.message_id for c in tg.calls if isinstance(c, DeleteMessage)}
    assert {1, 3, 4} <= deleted and 2 not in deleted                  # the author's messages are removed

    await feed(dp, bot, cb(1, "rm:ld:CUSTOM", mid, 5))
    assert "Напишите, когда прислать" in tg.texts(EditMessageText)[-1]
    await feed(dp, bot, msg(1, f"20 октября {year} 9:00", 6))
    final = [c for c in tg.calls if isinstance(c, EditMessageText)][-1]
    assert "Напоминание создано" in final.text
    assert any("calendar.google.com" in (b.url or "") for row in final.reply_markup.inline_keyboard for b in row)
    async with session_factory() as s:
        r = (await s.execute(select(Reminder))).scalar_one()
        assert r.text == "Сдать отчёт" and r.lead == "CUSTOM"
        assert r.event_at == local(year, 10, 21, 11, 50) and r.remind_at == local(year, 10, 20, 9)
        assert (await s.execute(select(ReminderDraft))).scalars().all() == []
        assert (await s.execute(select(ScheduledDeletion).where(ScheduledDeletion.chat_id == GROUP))).scalars().all()


async def test_remind_lead_button_and_list_cancel(session_factory, world):
    tg = FakeTelegram()
    bot = Bot("123456:TEST_TOKEN", session=tg)
    dp = make_dp(session_factory)
    await feed(dp, bot, msg(1, "/remind Купить подарок", 1))          # text given with the command
    mid = tg._mid
    await feed(dp, bot, msg(1, "через 3 дня 12:00", 2))
    assert "Когда прислать" in tg.texts(EditMessageText)[-1]          # TEXT step skipped
    await feed(dp, bot, cb(2, "rm:ld:D1", mid, 3))                    # not the author
    async with session_factory() as s:
        assert (await s.execute(select(Reminder))).scalars().all() == []
    await feed(dp, bot, cb(1, "rm:ld:D1", mid, 4))
    async with session_factory() as s:
        r = (await s.execute(select(Reminder))).scalar_one()
        assert r.remind_at == r.event_at - timedelta(days=1)
    await feed(dp, bot, msg(1, "/reminders", 5))
    listing = [c for c in tg.calls if isinstance(c, SendMessage)][-1]
    assert "Купить подарок" in listing.text
    await feed(dp, bot, cb(2, f"rm:c:{r.id}", tg._mid, 6))           # bob cannot delete alice's reminder
    await feed(dp, bot, cb(1, f"rm:c:{r.id}", tg._mid, 7))
    async with session_factory() as s:
        assert (await s.get(Reminder, r.id)).status == "CANCELLED"


async def test_task_and_remind_wizards_do_not_mix(session_factory, world):
    tg = FakeTelegram()
    bot = Bot("123456:TEST_TOKEN", session=tg)
    dp = make_dp(session_factory)
    await feed(dp, bot, msg(1, "/task", 1))
    await feed(dp, bot, msg(1, "/remind", 2))
    async with session_factory() as s:
        assert (await s.execute(select(TaskDraft))).scalars().all() == []
    await feed(dp, bot, msg(1, "/task", 3))
    async with session_factory() as s:
        assert (await s.execute(select(ReminderDraft))).scalars().all() == []
    await feed(dp, bot, msg(1, "завтра 18:00", 4))
    assert "Кто ответственный" in tg.texts(EditMessageText)[-1]


async def test_today_command(session_factory, session, world):
    now = datetime.now(timezone.utc)
    await TaskService.create_task(session, world["g1"].id, world["alice"], world["bob"].id, "Сегодняшняя задача",
                                  now + timedelta(minutes=5), now=now)
    await session.commit()
    tg = FakeTelegram()
    bot = Bot("123456:TEST_TOKEN", session=tg)
    dp = make_dp(session_factory)
    await feed(dp, bot, msg(1, "/today", 1))
    out = tg.texts(SendMessage)[-1]
    assert "Сегодня" in out
    if datetime.now(TZ).date() == (datetime.now(TZ) + timedelta(minutes=5)).date():
        assert "Сегодняшняя задача" in out
