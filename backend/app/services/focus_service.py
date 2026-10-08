"""Focus timer (pomodoro): RUNNING -> BREAK -> WAITING ('one more round?') -> DONE.
The minute cron tick moves sessions forward, so precision is about one minute."""
import html
import logging
from datetime import datetime, timedelta
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.errors import InvalidInput
from app.core.timeutils import get_zone, utcnow
from app.database.models import FocusSession, User
from app.services.telegram_service import PermanentSendError, Sender, TemporarySendError

log = logging.getLogger(__name__)
DEFAULT_MINUTES, MIN_MINUTES, MAX_MINUTES = 25, 5, 180
SHORT_BREAK, LONG_BREAK = 5, 15          # every 4th round gets a long break
STALE_WAITING = timedelta(hours=3)       # nobody answered "one more?" -> close the session

STOP_BTN = ("⏹ Закончить", "fc:stop")


def fmt_duration(seconds: int) -> str:
    m = max(0, round(seconds / 60))
    h, m = divmod(m, 60)
    return f"{h} ч {m} мин" if h else f"{m} мин"


def parse_focus_args(args: str) -> tuple[int, str | None]:
    """'/focus', '/focus 50', '/focus 45 отчёт', '/focus отчёт' -> (minutes, label)."""
    parts = (args or "").split(maxsplit=1)
    if parts and parts[0].rstrip("мин").isdigit():
        minutes = int(parts[0].rstrip("мин"))
        label = parts[1] if len(parts) > 1 else None
    else:
        minutes, label = DEFAULT_MINUTES, (args or "").strip() or None
    if not MIN_MINUTES <= minutes <= MAX_MINUTES:
        raise InvalidInput(f"Длительность фокуса — от {MIN_MINUTES} до {MAX_MINUTES} минут.")
    return minutes, (label or "")[:200] or None


class FocusService:
    @staticmethod
    async def active(session: AsyncSession, user_id) -> FocusSession | None:
        return (await session.execute(select(FocusSession).where(
            FocusSession.user_id == user_id, FocusSession.status.in_(("RUNNING", "BREAK", "WAITING")))
            .order_by(FocusSession.started_at.desc()))).scalars().first()

    @classmethod
    async def start(cls, session: AsyncSession, user_id, chat_id: int, minutes: int, label: str | None,
                    now: datetime | None = None) -> FocusSession:
        now = now or utcnow()
        prev = await cls.active(session, user_id)
        rnd = 1
        if prev is not None:
            if prev.status in ("WAITING", "BREAK"):
                rnd = prev.round + 1  # "one more round" continues the series
                label = label or prev.label
            cls._close(prev, now)
        f = FocusSession(user_id=user_id, chat_id=chat_id, label=label, minutes=minutes, round=rnd,
                         break_minutes=LONG_BREAK if rnd % 4 == 0 else SHORT_BREAK, status="RUNNING",
                         started_at=now, ends_at=now + timedelta(minutes=minutes), focused_seconds=0)
        session.add(f)
        await session.flush()
        return f

    @staticmethod
    def _close(f: FocusSession, now: datetime) -> None:
        if f.status == "RUNNING":  # stopped early: count what was actually done
            f.focused_seconds = int(min((now - f.started_at).total_seconds(), f.minutes * 60))
        f.status, f.ends_at = "DONE", None

    @classmethod
    async def stop(cls, session: AsyncSession, user_id, now: datetime | None = None) -> FocusSession | None:
        f = await cls.active(session, user_id)
        if f is not None:
            cls._close(f, now or utcnow())
            await session.flush()
        return f

    @staticmethod
    async def seconds_between(session: AsyncSession, user_id, start: datetime, end: datetime,
                              now: datetime | None = None) -> int:
        now = now or utcnow()
        done = (await session.execute(select(func.coalesce(func.sum(FocusSession.focused_seconds), 0)).where(
            FocusSession.user_id == user_id, FocusSession.started_at >= start,
            FocusSession.started_at < end))).scalar_one()
        running = (await session.execute(select(FocusSession).where(
            FocusSession.user_id == user_id, FocusSession.status == "RUNNING",
            FocusSession.started_at >= start, FocusSession.started_at < end))).scalars().first()
        extra = int(min((now - running.started_at).total_seconds(), running.minutes * 60)) if running else 0
        return int(done) + max(extra, 0)


def started_text(f: FocusSession, tz: str) -> str:
    until = f.ends_at.astimezone(get_zone(tz))
    lines = [f"🎯 <b>Фокус {f.minutes} мин</b> · раунд {f.round}", f"До {until:%H:%M} — не отвлекайтесь, я напишу."]
    if f.label:
        lines.insert(1, f"✍️ {html.escape(f.label)}")
    return "\n".join(lines)


async def _advance_one(session, sender: Sender, now: datetime, tz: str) -> bool:
    f = (await session.execute(select(FocusSession).where(
        FocusSession.status.in_(("RUNNING", "BREAK")), FocusSession.ends_at <= now)
        .order_by(FocusSession.ends_at).limit(1).with_for_update(skip_locked=True))).scalar_one_or_none()
    if f is None:
        return False
    user = await session.get(User, f.user_id)
    if f.status == "RUNNING":
        f.focused_seconds = f.minutes * 60
        f.status, f.ends_at = "BREAK", now + timedelta(minutes=f.break_minutes)
        today = await FocusService.seconds_between(session, f.user_id, *_day_bounds(now, tz), now=now)
        text = (f"☕ <b>Раунд {f.round} готов!</b> Перерыв {f.break_minutes} мин.\n"
                f"Встаньте, разомнитесь, попейте воды.\n\n🎯 Сегодня в фокусе: {fmt_duration(today)}")
        buttons = [("▶️ Пропустить перерыв", "fc:next"), STOP_BTN]
    else:
        f.status, f.ends_at = "WAITING", None
        text = f"⏰ <b>Перерыв окончен.</b> Ещё раунд {f.minutes} мин?"
        buttons = [(f"▶️ Ещё {f.minutes} мин", "fc:next"), STOP_BTN]
    try:
        await sender.send(user.telegram_id, text, html=True, buttons=buttons)
    except (PermanentSendError, TemporarySendError) as e:
        log.info("focus message to %s not sent: %s", user.telegram_id, e)
    await session.commit()
    return True


def _day_bounds(now: datetime, tz: str):
    from app.services.digest_service import _local_day_bounds
    return _local_day_bounds(now.astimezone(get_zone(tz)).date(), tz)


async def advance_focus(session_factory, sender: Sender, now: datetime, tz: str, limit: int = 100) -> int:
    n = 0
    while n < limit:
        async with session_factory() as s:
            if not await _advance_one(s, sender, now, tz):
                break
        n += 1
    async with session_factory() as s:  # forgotten "one more?" questions
        for f in (await s.execute(select(FocusSession).where(
                FocusSession.status == "WAITING", FocusSession.started_at < now - STALE_WAITING))).scalars():
            f.status = "DONE"
        await s.commit()
    return n
