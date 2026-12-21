"""Stand-up reports: /report dialog state, reminders, Friday summary (Claude, else Gemini, else plain), paging."""
import html
import logging
import textwrap
import uuid
from datetime import date, datetime, time, timedelta, timezone
import httpx
from sqlalchemy import delete, func, select
from app.core.config import get_settings
from app.core.timeutils import get_zone
from app.database.models import (Group, Report, ReportSession, ReportSubscriber, ScheduledDeletion, User)
from app.services.digest_service import MONTHS, _e, claim, unclaim
from app.services.telegram_service import PermanentSendError, Sender, TemporarySendError, display_name

log = logging.getLogger(__name__)
SESSION_TTL = timedelta(minutes=30)
REMIND_AT = ((21, 0, "REPORT1"), (21, 30, "REPORT2"), (22, 0, "REPORT3"))  # weekdays, group local time
REMIND_TTL = timedelta(hours=2)
WEEKLY_HOUR = 22
PAGE = 5
MAX_TEXT = 1000
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def local_report_date(now: datetime, tz: str) -> date:
    """The working day a report belongs to (a report written at 01:00 still counts for the evening before)."""
    local = now.astimezone(get_zone(tz))
    return (local - timedelta(hours=5)).date()


def date_ru(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]}"


def clean(text: str) -> str:
    return " ".join((text or "").split())[:MAX_TEXT]


def ids_of(s: ReportSession) -> list[int]:
    return [int(x) for x in s.msg_ids.split(",") if x]


def add_id(s: ReportSession, mid: int | None) -> None:
    if mid:
        s.msg_ids = ",".join([x for x in s.msg_ids.split(",") if x] + [str(mid)])


async def get_session(session, group_id, user_id, now: datetime) -> ReportSession | None:
    row = (await session.execute(select(ReportSession).where(
        ReportSession.group_id == group_id, ReportSession.user_id == user_id))).scalar_one_or_none()
    if row is not None and row.expires_at <= now:
        await session.delete(row)
        return None
    return row


async def open_session(session, group: Group, user: User, chat_id: int, now: datetime) -> ReportSession:
    """(Re)starts the dialog for this person only: other people's dialogs in the same chat stay untouched."""
    await subscribe(session, group.id, user.id)
    old = (await session.execute(select(ReportSession).where(
        ReportSession.group_id == group.id, ReportSession.user_id == user.id))).scalar_one_or_none()
    if old is not None:
        await session.delete(old)
        await session.flush()
    row = ReportSession(group_id=group.id, user_id=user.id, chat_id=chat_id, stage="DONE", msg_ids="",
                        for_date=local_report_date(now, group.timezone), expires_at=now + SESSION_TTL)
    session.add(row)
    await session.flush()
    return row


async def subscribe(session, group_id, user_id) -> None:
    sub = (await session.execute(select(ReportSubscriber).where(
        ReportSubscriber.group_id == group_id, ReportSubscriber.user_id == user_id))).scalar_one_or_none()
    if sub is None:
        session.add(ReportSubscriber(group_id=group_id, user_id=user_id, active=True))
    else:
        sub.active = True


async def unsubscribe(session, group_id, user_id) -> bool:
    sub = (await session.execute(select(ReportSubscriber).where(
        ReportSubscriber.group_id == group_id, ReportSubscriber.user_id == user_id))).scalar_one_or_none()
    if sub is None or not sub.active:
        return False
    sub.active = False
    return True


async def save_report(session, group_id, user_id, day: date, done: str | None, plan: str | None,
                      status: str = "DONE") -> Report:
    row = (await session.execute(select(Report).where(
        Report.group_id == group_id, Report.user_id == user_id, Report.for_date == day))).scalar_one_or_none()
    if row is None:
        row = Report(group_id=group_id, user_id=user_id, for_date=day)
        session.add(row)
    row.done_text, row.plan_text, row.status = done, plan, status
    await session.flush()
    return row


def format_report(user: User, day: date, done: str, plan: str) -> str:
    return (f"📝 <b>Отчёт — {_e(display_name(user))}, {date_ru(day)}</b>\n\n"
            f"✅ <b>Сделал(а):</b> {_e(done)}\n\n➡️ <b>Завтра:</b> {_e(plan)}")


async def morning_plans(session, group_id, today: date) -> list[tuple[User, str]]:
    """Latest tomorrow-plan of each person from the last few days (Monday looks back to Friday)."""
    rows = (await session.execute(select(Report).where(
        Report.group_id == group_id, Report.status == "DONE", Report.plan_text.is_not(None),
        Report.for_date < today, Report.for_date >= today - timedelta(days=4))
        .order_by(Report.for_date.desc()))).scalars().all()
    seen, out = set(), []
    for r in rows:
        if r.user_id in seen:
            continue
        seen.add(r.user_id)
        u = await session.get(User, r.user_id)
        out.append((u, r.plan_text))
    return out


def plans_block(plans: list[tuple[User, str]]) -> list[str]:
    if not plans:
        return []
    return ["", "🗒 <b>Что планировали на сегодня</b>",
            *[f"• {_e(display_name(u))}: {_e(t[:200])}" for u, t in plans[:15]]]


# ---------- reminders ----------
async def missing_today(session, group: Group, day: date) -> list[User]:
    subs = (await session.execute(select(ReportSubscriber.user_id).where(
        ReportSubscriber.group_id == group.id, ReportSubscriber.active.is_(True)))).scalars().all()
    done = set((await session.execute(select(Report.user_id).where(
        Report.group_id == group.id, Report.for_date == day))).scalars())
    ids = [u for u in subs if u not in done]
    if not ids:
        return []
    return list((await session.execute(select(User).where(User.id.in_(ids)))).scalars())


async def send_report_reminders(session_factory, sender: Sender, now: datetime) -> int:
    sent = 0
    async with session_factory() as s:
        groups = list((await s.execute(select(Group).join(ReportSubscriber, ReportSubscriber.group_id == Group.id)
                                       .where(ReportSubscriber.active.is_(True)).distinct())).scalars())
    for g in groups:
        local = now.astimezone(get_zone(g.timezone))
        if local.weekday() > 4:
            continue
        slot = next((k for h, m, k in reversed(REMIND_AT) if (local.hour, local.minute) >= (h, m)), None)
        if slot is None or local.hour >= 23:
            continue
        if not await claim(session_factory, g.telegram_chat_id, slot, local.date()):
            continue
        async with session_factory() as s:
            missing = await missing_today(s, g, local.date())
        if not missing:
            await unclaim(session_factory, g.telegram_chat_id, slot, local.date())  # allow a later slot
            continue
        names = ", ".join(_e(display_name(u)) for u in missing)
        text = f"🕘 <b>Время отчётов!</b>\nЖдём: {names}\nЧто сделал сегодня и что будешь делать завтра?"
        try:
            mid = await sender.send(g.telegram_chat_id, text, html=True,
                                    buttons=[("📝 Сдать отчёт", "rep:go"), ("🙅 Сегодня без отчёта", "rep:skip")])
        except TemporarySendError:
            await unclaim(session_factory, g.telegram_chat_id, slot, local.date())
            continue
        except PermanentSendError:
            continue
        if mid:
            async with session_factory() as s:
                s.add(ScheduledDeletion(chat_id=g.telegram_chat_id, message_id=mid, delete_at=now + REMIND_TTL))
                await s.commit()
        sent += 1
    return sent


async def purge_sessions(session, now: datetime) -> None:
    await session.execute(delete(ReportSession).where(ReportSession.expires_at <= now))


# ---------- weekly summary ----------
def plain_week(rows: list[tuple[User, list[Report]]], skipped: int = 0) -> str:
    out = []
    for u, reps in rows:
        out.append(f"<b>{_e(display_name(u))}</b> — отчётов: {len(reps)}")
        out += [f"• {date_ru(r.for_date)}: {_e((r.done_text or '')[:160])}" for r in reps[-5:]]
    return "\n".join(out)


WEEK_SYSTEM = ("Ты помощник тимлида команды, которая делает учебные видео в Synthesia. По ежедневным отчётам "
               "пишешь короткий итог недели на русском. Только по данным отчётов, ничего не выдумывай. "
               "Без markdown и HTML, пункты через «•». До 1200 символов.")


async def ai_week_summary(rows: list[tuple[User, list[Report]]], session_factory=None) -> str | None:
    s = get_settings()
    if not rows:
        return None
    if s.anthropic_api_key and session_factory is not None:
        from app.services import ai_service
        data = "\n".join(f"{display_name(u)} | {r.for_date:%d.%m} | сделал: {r.done_text} | планировал: {r.plan_text}"
                         for u, reps in rows for r in reps)[:40000]
        text = await ai_service.simple_text(session_factory, WEEK_SYSTEM, (
            "Отчёты сотрудников за неделю. Напиши: 1) главные результаты команды (2-4 пункта), 2) по каждому "
            "сотруднику одна строка с главным, 3) что перешло на следующую неделю или осталось без результата."
            "\n\n" + data), kind="smart", max_tokens=3000)
        if text:
            return text[:3500]
    if not s.gemini_api_key:
        return None
    data = "\n".join(f"{display_name(u)} | {r.for_date:%d.%m} | сделал: {r.done_text} | планировал: {r.plan_text}"
                     for u, reps in rows for r in reps)[:12000]
    prompt = ("Ты помощник тимлида. Ниже ежедневные отчёты сотрудников за неделю. Напиши короткий итог недели "
              "на русском: 1) главные результаты команды (2-4 пункта), 2) по каждому сотруднику одна строка "
              "с главным, 3) что перешло на следующую неделю или осталось без результата. Только по данным "
              "отчётов, ничего не выдумывай. Без markdown и HTML, пункты через «•». До 1200 символов.\n\n" + data)
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.3}}
    try:
        async with httpx.AsyncClient(timeout=25) as c:
            r = await c.post(API.format(model=s.gemini_model), json=body, headers={"x-goog-api-key": s.gemini_api_key})
        if r.status_code != 200:
            log.warning("week summary AI HTTP %s", r.status_code)
            return None
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        return text[:3000] or None
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        log.warning("week summary AI failed: %s", type(e).__name__)
        return None


async def send_weekly_reports(session_factory, sender: Sender, now: datetime) -> int:
    sent = 0
    async with session_factory() as s:
        groups = list((await s.execute(select(Group).where(Group.id.in_(select(Report.group_id).distinct())))).scalars())
    for g in groups:
        local = now.astimezone(get_zone(g.timezone))
        if local.weekday() != 4 or local.hour != WEEKLY_HOUR:
            continue
        if not await claim(session_factory, g.telegram_chat_id, "REPORTW", local.date()):
            continue
        monday = local.date() - timedelta(days=4)
        async with session_factory() as s:
            reps = list((await s.execute(select(Report).where(
                Report.group_id == g.id, Report.status == "DONE", Report.for_date >= monday,
                Report.for_date <= local.date()).order_by(Report.for_date))).scalars())
            users = {u.id: u for u in (await s.execute(select(User).where(
                User.id.in_({r.user_id for r in reps} or {uuid.uuid4()})))).scalars()}
        if not reps:
            continue
        by: dict = {}
        for r in reps:
            by.setdefault(r.user_id, []).append(r)
        rows = [(users[uid], rs) for uid, rs in by.items() if uid in users]
        ai = await ai_week_summary(rows, session_factory)
        head = f"📈 <b>Итоги недели по отчётам</b> ({date_ru(monday)} – {date_ru(local.date())})\n\n"
        body = _e(ai) if ai else plain_week(rows)
        foot = "\n\n<i>Итог подготовлен ИИ по отчётам команды.</i>" if ai else ""
        try:
            await sender.send(g.telegram_chat_id, head + body + foot, html=True)
            sent += 1
        except TemporarySendError:
            await unclaim(session_factory, g.telegram_chat_id, "REPORTW", local.date())
        except PermanentSendError:
            pass
    return sent


# ---------- /reports table ----------
async def find_person(session, group_id, query: str) -> User | None:
    q = query.strip().lstrip("@").lower()
    if not q:
        return None
    from app.database.models import GroupMember
    users = (await session.execute(select(User).join(GroupMember, GroupMember.user_id == User.id)
                                   .where(GroupMember.group_id == group_id))).scalars().all()
    for u in users:
        if q in ((u.username or "").lower(), (u.first_name or "").lower()):
            return u
    for u in users:
        if q in f"{u.username or ''} {u.first_name or ''} {u.last_name or ''}".lower():
            return u
    return None


async def page_reports(session, group_id, user_id, page: int) -> tuple[list[tuple[Report, User]], int]:
    cond = [Report.group_id == group_id]
    if user_id is not None:
        cond.append(Report.user_id == user_id)
    total = (await session.execute(select(func.count()).select_from(Report).where(*cond))).scalar_one()
    pages = max(1, -(-total // PAGE))
    page = min(max(page, 0), pages - 1)
    rows = (await session.execute(select(Report, User).join(User, User.id == Report.user_id).where(*cond)
                                  .order_by(Report.for_date.desc(), Report.created_at.desc())
                                  .limit(PAGE).offset(page * PAGE))).all()
    return [(r, u) for r, u in rows], total


def table(rows: list[tuple[Report, User]], with_name: bool, title: str, page: int, total: int) -> str:
    pages = max(1, -(-total // PAGE))
    if not rows:
        return f"📋 <b>{_e(title)}</b>\n\nОтчётов пока нет."
    lines = []
    for r, u in rows:
        who = f" {display_name(u)}" if with_name else ""
        lines.append(f"{r.for_date:%d.%m}{who}")
        if r.status == "SKIP":
            lines.append("  — пропуск")
        else:
            for tag, txt in (("✓", r.done_text), ("→", r.plan_text)):
                wrapped = textwrap.wrap(txt or "—", 34) or ["—"]
                lines.append(f" {tag} {wrapped[0]}")
                lines += [f"   {w}" for w in wrapped[1:4]]
        lines.append("─" * 20)
    return (f"📋 <b>{_e(title)}</b> · стр. {page + 1}/{pages}\n<pre>{html.escape(chr(10).join(lines[:-1]))}</pre>")


async def count_done(session, group_id) -> int:
    return (await session.execute(select(func.count()).select_from(Report).where(
        Report.group_id == group_id, Report.status == "DONE", Report.done_text.is_not(None)))).scalar_one()


async def done_rows(session, group_id, limit: int) -> list[tuple[date, str, str]]:
    rows = (await session.execute(select(Report, User).join(User, User.id == Report.user_id).where(
        Report.group_id == group_id, Report.status == "DONE", Report.done_text.is_not(None))
        .order_by(Report.for_date, Report.created_at).limit(limit))).all()
    return [(r.for_date, display_name(u), r.done_text) for r, u in rows]
