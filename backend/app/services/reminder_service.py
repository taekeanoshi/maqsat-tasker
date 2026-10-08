"""Personal reminders: /remind wizard (when -> what -> when to send) and delivery to the private chat."""
import html
import logging
from datetime import date, datetime, timedelta
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.errors import DeadlineInPast, InvalidInput, NotFound
from app.core.nlp import find_repeat, next_occurrence, parse_deadline_input
from app.core.timeutils import fmt_long, get_zone, utcnow
from app.database.models import Group, Reminder, ReminderDraft, TaskDraft, User
from app.services.telegram_service import (GCAL_BUTTON, PermanentSendError, Sender, TemporarySendError,
                                           gcal_link)

log = logging.getLogger(__name__)
TTL = timedelta(minutes=15)
INPUT_STEPS = ("WHEN", "TEXT", "CUSTOM")
LEADS = {"AT": timedelta(0), "H1": timedelta(hours=1), "D1": timedelta(days=1)}
LEAD_LABEL = {"AT": "В это время", "H1": "За 1 час", "D1": "За 1 день"}
MAX_RETRIES = 5
MAX_ACTIVE = 100


def available_leads(event_at: datetime, now: datetime) -> list[str]:
    return [k for k, d in LEADS.items() if event_at - d > now]


WD_ACC = ["каждый понедельник", "каждый вторник", "каждую среду", "каждый четверг", "каждую пятницу",
          "каждую субботу", "каждое воскресенье"]
MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
              "ноября", "декабря"]


def repeat_label(repeat: str, event_at: datetime | None = None, tz: str = "Asia/Almaty",
                 anchor_day: int | None = None) -> str:
    """'каждый понедельник в 10:00', 'по будням в 09:00', 'каждое 1 число в 10:00'..."""
    if repeat == "NONE" or event_at is None:
        return ""
    loc = event_at.astimezone(get_zone(tz))
    at = f"в {loc:%H:%M}"
    return {
        "DAILY": f"каждый день {at}",
        "WEEKDAYS": f"по будням {at}",
        "WEEKLY": f"{WD_ACC[loc.weekday()]} {at}",
        "MONTHLY": f"каждое {anchor_day or loc.day} число {at}",
        "YEARLY": f"каждый год {anchor_day or loc.day} {MONTHS_GEN[loc.month - 1]} {at}",
    }.get(repeat, "")


def reminder_text(r: Reminder, tz: str) -> str:
    head = "🔔 <b>Напоминание</b>"
    if r.lead == "H1":
        head = "🔔 <b>Напоминание</b> · через 1 час"
    elif r.lead == "D1":
        head = "🔔 <b>Напоминание</b> · завтра"
    elif r.lead == "PLAN":
        head = "🗓 <b>По плану дня</b> · пора начинать"
    out = f"{head}\n\n{html.escape(r.text)}\n\n🗓 {fmt_long(r.event_at, tz)}"
    if r.repeat != "NONE":
        out += f"\n🔁 {repeat_label(r.repeat, r.event_at, tz, r.anchor_day)}"
    return out


class ReminderService:
    @staticmethod
    async def tz_for_chat(session: AsyncSession, chat_id: int | None, default_tz: str) -> str:
        if chat_id is None:
            return default_tz
        g = (await session.execute(select(Group.timezone).where(Group.telegram_chat_id == chat_id))).scalar()
        return g or default_tz

    @staticmethod
    async def get_draft(session: AsyncSession, chat_id: int, user_id, now: datetime | None = None):
        d = (await session.execute(select(ReminderDraft).where(ReminderDraft.chat_id == chat_id,
                                                               ReminderDraft.user_id == user_id))).scalar_one_or_none()
        if d is not None and d.expires_at <= (now or utcnow()):
            await session.delete(d)
            await session.flush()
            return None
        return d

    @staticmethod
    async def start(session: AsyncSession, chat_id: int, user: User, text: str | None = None,
                    now: datetime | None = None) -> tuple[ReminderDraft, list[int]]:
        """(Re)starts the wizard; also drops the user's /task wizard in this chat (one wizard at a time).
        Returns the draft and ids of bot messages of replaced wizards."""
        now = now or utcnow()
        old_ids: list[int] = []
        for model in (ReminderDraft, TaskDraft):
            old = (await session.execute(select(model).where(model.chat_id == chat_id,
                                                             model.user_id == user.id))).scalar_one_or_none()
            if old is not None:
                if old.message_id:
                    old_ids.append(old.message_id)
                await session.delete(old)
        await session.flush()
        d = ReminderDraft(chat_id=chat_id, user_id=user.id, step="WHEN", text=(text or "").strip()[:1000] or None,
                          expires_at=now + TTL)
        session.add(d)
        await session.flush()
        return d, old_ids

    @staticmethod
    def set_when(d: ReminderDraft, text: str, tz: str, now: datetime | None = None) -> None:
        now = now or utcnow()
        rep = find_repeat(text, tz, now)  # "каждый понедельник в 10:00" also works here
        if rep:
            d.event_at, d.repeat, d.anchor_day = rep.at, rep.rule, rep.anchor_day
            d.step = "LEAD" if d.text else "TEXT"
            d.expires_at = now + TTL
            return
        at = parse_deadline_input(text, tz, now)
        d.repeat, d.anchor_day = "NONE", None
        if at <= now:
            raise DeadlineInPast("Это время уже прошло. Напишите время в будущем.")
        d.event_at = at
        d.step = "LEAD" if d.text else "TEXT"
        d.expires_at = now + TTL

    @staticmethod
    def set_text(d: ReminderDraft, text: str, now: datetime | None = None) -> None:
        text = (text or "").strip()
        if not text:
            raise InvalidInput("Напишите текст напоминания.")
        d.text = text[:1000]
        d.step = "LEAD"
        d.expires_at = (now or utcnow()) + TTL

    @staticmethod
    def set_custom(d: ReminderDraft, text: str, tz: str, now: datetime | None = None) -> datetime:
        now = now or utcnow()
        at = parse_deadline_input(text, tz, now)
        if at <= now:
            raise DeadlineInPast("Это время уже прошло. Напишите время в будущем.")
        return at

    @staticmethod
    async def create_direct(session: AsyncSession, user_id, text: str, event_at: datetime, lead: str,
                            remind_at: datetime | None = None, origin_chat_id: int | None = None,
                            now: datetime | None = None, repeat: str = "NONE", anchor_day: int | None = None,
                            tz: str | None = None) -> Reminder:
        now = now or utcnow()
        if repeat not in ("NONE", "DAILY", "WEEKDAYS", "WEEKLY", "MONTHLY", "YEARLY"):
            raise InvalidInput("Неизвестный повтор.")
        if repeat != "NONE" and lead == "CUSTOM":
            raise InvalidInput("Для повторяющихся напоминаний выберите: в это время, за 1 час или за 1 день.")
        text = (text or "").strip()
        if not text:
            raise InvalidInput("Напишите текст напоминания.")
        if lead in LEADS:
            remind_at = event_at - LEADS[lead]
        elif lead == "PLAN":
            remind_at = event_at
        elif lead != "CUSTOM" or remind_at is None:
            raise InvalidInput("Неизвестный вариант.")
        if repeat == "WEEKDAYS" and event_at.astimezone(get_zone(tz or "Asia/Almaty")).weekday() >= 5:
            nxt = next_occurrence("WEEKDAYS", event_at, tz or "Asia/Almaty")  # first one must be a weekday too
            remind_at, event_at = remind_at + (nxt - event_at), nxt
        while repeat != "NONE" and remind_at <= now:  # e.g. "за 1 день" for tomorrow's first occurrence
            nxt = next_occurrence(repeat, event_at, tz or "Asia/Almaty", anchor_day)
            remind_at, event_at = remind_at + (nxt - event_at), nxt
        if remind_at <= now:
            raise DeadlineInPast("Это время уже прошло — выберите другой вариант.")
        active = len((await session.execute(select(Reminder.id).where(
            Reminder.user_id == user_id, Reminder.status == "PENDING"))).all())
        if active >= MAX_ACTIVE:
            raise InvalidInput(f"Слишком много активных напоминаний (больше {MAX_ACTIVE}). Удалите лишние: /reminders")
        r = Reminder(user_id=user_id, origin_chat_id=origin_chat_id, text=text[:1000], event_at=event_at,
                     remind_at=remind_at, lead=lead, status="PENDING", retry_count=0, repeat=repeat,
                     anchor_day=anchor_day, tz=tz, occurrences=0)
        session.add(r)
        await session.flush()
        return r

    @classmethod
    async def create(cls, session: AsyncSession, d: ReminderDraft, lead: str, remind_at: datetime | None = None,
                     now: datetime | None = None) -> Reminder:
        if d.event_at is None or not d.text:
            raise InvalidInput("Мастер устарел. Начните заново: /remind")
        from app.core.config import get_settings
        tz = await cls.tz_for_chat(session, d.chat_id, get_settings().default_timezone)
        r = await cls.create_direct(session, d.user_id, d.text, d.event_at, lead, remind_at, d.chat_id, now,
                                    repeat=d.repeat or "NONE", anchor_day=d.anchor_day, tz=tz)
        await session.delete(d)
        await session.flush()
        return r

    @staticmethod
    async def cancel_draft(session: AsyncSession, d: ReminderDraft) -> None:
        await session.delete(d)
        await session.flush()

    @staticmethod
    async def list_recent(session: AsyncSession, user_id, since: datetime) -> list[Reminder]:
        return list((await session.execute(select(Reminder).where(
            Reminder.user_id == user_id, Reminder.status.in_(("SENT", "FAILED")), Reminder.event_at >= since)
            .order_by(Reminder.event_at.desc()).limit(20))).scalars())

    @staticmethod
    async def list_active(session: AsyncSession, user_id) -> list[Reminder]:
        return list((await session.execute(select(Reminder).where(
            Reminder.user_id == user_id, Reminder.status == "PENDING").order_by(Reminder.remind_at))).scalars())

    @staticmethod
    async def get_own(session: AsyncSession, reminder_id, user_id) -> Reminder:
        r = await session.get(Reminder, reminder_id)
        if r is None or r.user_id != user_id:  # IDOR-safe: someone else's reminder looks like a missing one
            raise NotFound("Напоминание не найдено.")
        return r

    @classmethod
    async def cancel(cls, session: AsyncSession, reminder_id, user_id) -> Reminder:
        r = await cls.get_own(session, reminder_id, user_id)
        if r.status == "PENDING":
            r.status = "CANCELLED"
        await session.flush()
        return r

    @staticmethod
    async def for_day(session: AsyncSession, user_id, start: datetime, end: datetime) -> list[Reminder]:
        """Reminders whose event happens in [start, end) — for /today and the morning digest."""
        return list((await session.execute(select(Reminder).where(
            Reminder.user_id == user_id, Reminder.status.in_(("PENDING", "SENT")),
            Reminder.event_at >= start, Reminder.event_at < end).order_by(Reminder.event_at))).scalars())

    @staticmethod
    async def purge_expired_drafts(session: AsyncSession, now: datetime) -> None:
        await session.execute(delete(ReminderDraft).where(ReminderDraft.expires_at <= now))


async def _deliver_next(session, sender: Sender, now: datetime, default_tz: str) -> bool:
    r = (await session.execute(select(Reminder).where(Reminder.status == "PENDING", Reminder.remind_at <= now)
                               .order_by(Reminder.remind_at).limit(1).with_for_update(skip_locked=True))
         ).scalar_one_or_none()
    if r is None:
        return False
    user = await session.get(User, r.user_id)
    tz = r.tz or await ReminderService.tz_for_chat(session, r.origin_chat_id, default_tz)
    try:
        await sender.send(user.telegram_id, reminder_text(r, tz), html=True,
                          buttons=[(GCAL_BUTTON, gcal_link(r.text, r.event_at, details="Напоминание из Maqsat Tasker",
                                                           repeat=r.repeat))])
        r.sent_at, r.last_error, r.retry_count = now, None, 0
        if r.repeat != "NONE":  # schedule the next occurrence in the same row; the series stays PENDING
            nxt = next_occurrence(r.repeat, r.event_at, tz, r.anchor_day)
            while nxt - (r.event_at - r.remind_at) <= now:
                nxt = next_occurrence(r.repeat, nxt, tz, r.anchor_day)
            r.remind_at, r.event_at = nxt - (r.event_at - r.remind_at), nxt
            r.occurrences += 1
        else:
            r.status = "SENT"
    except PermanentSendError as e:  # the user never opened a private chat with the bot / blocked it
        r.status, r.last_error = "FAILED", str(e)[:500]
        log.info("reminder %s not delivered: %s", r.id, e)
    except TemporarySendError as e:
        r.retry_count += 1
        r.last_error = str(e)[:500]
        if r.retry_count >= MAX_RETRIES:
            r.status = "FAILED"
        else:
            r.remind_at = now + timedelta(seconds=min(30 * 2 ** r.retry_count, 1800))
    await session.commit()
    return True


async def deliver_due_reminders(session_factory, sender: Sender, now: datetime, default_tz: str,
                                limit: int = 100) -> int:
    """User-set reminders are delivered on time, quiet hours do not apply to them."""
    n = 0
    while n < limit:
        async with session_factory() as s:
            if not await _deliver_next(s, sender, now, default_tz):
                break
        n += 1
    return n


def today_bounds(day: date, tz: str):
    from app.services.digest_service import _local_day_bounds
    return _local_day_bounds(day, tz)
