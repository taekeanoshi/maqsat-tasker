"""Morning/weekly digests. Group digests are deleted automatically; personal ones only go to people with tasks."""
import html
import logging
from datetime import date, datetime, time, timedelta, timezone
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from app.core.timeutils import fmt_short, get_zone
from app.database.models import (DigestLog, Group, GroupMember, PersonalItem, Reminder, ScheduledDeletion, Task,
                                 User)
from app.services.telegram_service import PermanentSendError, Sender, TemporarySendError, display_name

log = logging.getLogger(__name__)
MORNING_FROM, MORNING_UNTIL = 7, 12           # group morning digest lives 07:00 -> 12:00
WEEKLY_WEEKDAY, WEEKLY_FROM, WEEKLY_UNTIL = 4, 18, 22   # Friday evening
WEEKLY_TTL = timedelta(hours=1)
ACTIVE = ("TODO", "IN_PROGRESS", "OVERDUE")
LIST_LIMIT = 15

DUA_AR = ("أَصْبَحْنَا وَأَصْبَحَ الْمُلْكُ لِلَّهِ، وَالْحَمْدُ لِلَّهِ، لَا إِلَهَ إِلَّا اللهُ وَحْدَهُ لَا شَرِيكَ لَهُ، "
          "لَهُ الْمُلْكُ وَلَهُ الْحَمْدُ وَهُوَ عَلَى كُلِّ شَيْءٍ قَدِيرٌ. رَبِّ أَسْأَلُكَ خَيْرَ مَا فِي هَذَا الصَّبَاحِ "
          "وَخَيْرَ مَا بَعْدَهُ، وَأَعُوذُ بِكَ مِنْ شَرِّ مَا فِي هَذَا الصَّبَاحِ وَشَرِّ مَا بَعْدَهُ. رَبِّ أَعُوذُ بِكَ مِنَ "
          "الْكَسَلِ وَسُوءِ الْكِبَرِ، رَبِّ أَعُوذُ بِكَ مِنْ عَذَابٍ فِي النَّارِ وَعَذَابٍ فِي الْقَبْرِ")
DUA_TR = ("«Асбахна ва асбахал мулку лиллаахи, валь-хамду лиллаахи, лаа илааха иллаллоху вахдаху лаа шарийка лаху, "
          "лахул мулку ва лахул хамду ва хува алаа кулли шайъин кодийр. Рабби, асъалука хойра маа фии хаазихил-сабахи "
          "ва хойра маа баъдахаа, ва аъуузу бика мин шарри маа фии хаазихил-сабахи ва шарри маа баъдахаа. Роббии, "
          "аъуузу бика минал-касали ва суъил-кибари. Роббии, аъуузу бика мин азабин финнари ва азабин фил-кабри»")
DUA_BLOCK = f"<blockquote>{DUA_AR}\n\n{DUA_TR}</blockquote>"
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
          "ноября", "декабря"]


def _e(s) -> str:
    return html.escape(str(s or ""))


def _date_ru(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]}"


def _local_day_bounds(day: date, tz_name: str) -> tuple[datetime, datetime]:
    tz = get_zone(tz_name)
    start = datetime.combine(day, time(0, 0), tz).astimezone(timezone.utc)
    return start, start + timedelta(days=1)


def _lines(tasks: list[Task], users: dict, tz: str, with_who: bool = True, groups: dict | None = None) -> list[str]:
    out = []
    for t in tasks[:LIST_LIMIT]:
        when = fmt_short(t.deadline, tz).split(" • ")[-1] if t.deadline else "—"
        extra = f" — {_e(display_name(users.get(t.assignee_id)))}" if with_who else ""
        where = f" <i>({_e(groups[t.group_id])})</i>" if groups else ""
        out.append(f"• {when} {_e(t.title)}{extra}{where}")
    if len(tasks) > LIST_LIMIT:
        out.append(f"…и ещё {len(tasks) - LIST_LIMIT}")
    return out


def build_group_morning(group: Group, today_tasks: list[Task], overdue: list[Task], users: dict, today: date,
                        plans: list | None = None) -> str:
    parts = [f"🌅 <b>Доброе утро, {_e(group.title or 'команда')}!</b>", f"Сводка на {_date_ru(today)}"]
    if today_tasks:
        parts += ["", "📅 <b>Задачи на сегодня</b>", *_lines(today_tasks, users, group.timezone)]
    else:
        parts += ["", "📅 На сегодня задач с дедлайном нет."]
    if overdue:
        parts += ["", "🔴 <b>Просрочено</b>", *_lines(overdue, users, group.timezone)]
    if plans:
        from app.services.report_service import plans_block
        parts += plans_block(plans)
    parts += ["", DUA_BLOCK, "", "Хорошего и продуктивного дня! ✨"]
    return "\n".join(parts)


def build_personal_morning(user: User, today_tasks: list[Task], overdue: list[Task], groups: dict, tz: str,
                           today: date, reminders: list[Reminder] | None = None,
                           personal: list[PersonalItem] | None = None) -> str:
    parts = [f"🌅 <b>Доброе утро, {_e(user.first_name or display_name(user))}!</b>"]
    if today_tasks:
        parts += [f"Ваши задачи на {_date_ru(today)}:", *_lines(today_tasks, {}, tz, with_who=False, groups=groups)]
    else:
        parts.append(f"Ваш день, {_date_ru(today)}")
    if personal:
        parts += ["", "📥 <b>Личные дела</b>",
                  *[f"• {fmt_short(i.due_at, tz).split(' • ')[-1]} {_e(i.title)}" for i in personal[:LIST_LIMIT]]]
    if reminders:
        parts += ["", "🔔 <b>Напоминания на сегодня</b>",
                  *[f"• {fmt_short(r.event_at, tz).split(' • ')[-1]} {_e(r.text)}" for r in reminders[:LIST_LIMIT]]]
    if overdue:
        parts += ["", "🔴 <b>Просрочено</b>", *_lines(overdue, {}, tz, with_who=False, groups=groups)]
    parts += ["", DUA_BLOCK, "", "Хорошего дня! Пусть всё получится 🤲"]
    return "\n".join(parts)


def build_group_weekly(group: Group, done: list[Task], created: int, overdue: int, active: int, users: dict) -> str:
    by_user: dict = {}
    for t in done:
        by_user[t.assignee_id] = by_user.get(t.assignee_id, 0) + 1
    parts = [f"🌇 <b>Добрый вечер, {_e(group.title or 'команда')}!</b>", "📊 <b>Итоги недели</b>",
             f"✅ Закрыто: {len(done)} · 🆕 Создано: {created}",
             f"🟡 В работе: {active} · 🔴 Просрочено: {overdue}"]
    if by_user:
        top = sorted(by_user.items(), key=lambda kv: -kv[1])
        best_id, best_n = top[0]
        parts += ["", f"🏆 Больше всех закрыл(а): {_e(display_name(users.get(best_id)))} — {best_n}"]
        parts += [f"• {_e(display_name(users.get(uid)))} — {n}" for uid, n in top[1:5]]
    parts += ["", "Спасибо за неделю! Хороших выходных 🌿"]
    return "\n".join(parts)


def build_personal_weekly(user: User, done: int, active: int, overdue: int) -> str:
    return "\n".join([f"🌇 <b>Добрый вечер, {_e(user.first_name or display_name(user))}!</b>",
                      "📊 <b>Ваша неделя</b>", f"✅ Закрыто: {done}", f"🟡 В работе: {active}",
                      f"🔴 Просрочено: {overdue}", "", "Отличной вам пятницы и хороших выходных! 🌿"])


async def claim(session_factory, chat_id: int, kind: str, for_date: date) -> bool:
    """Atomically marks 'sent'; returns False if another tick/worker already sent it."""
    async with session_factory() as s:
        s.add(DigestLog(chat_id=chat_id, kind=kind, for_date=for_date))
        try:
            await s.commit()
            return True
        except IntegrityError:
            await s.rollback()
            return False


async def unclaim(session_factory, chat_id: int, kind: str, for_date: date) -> None:
    async with session_factory() as s:
        await s.execute(delete(DigestLog).where(DigestLog.chat_id == chat_id, DigestLog.kind == kind,
                                                DigestLog.for_date == for_date))
        await s.commit()


async def _send(session_factory, sender: Sender, chat_id: int, kind: str, day: date, text: str,
                delete_at: datetime | None) -> bool:
    try:
        mid = await sender.send(chat_id, text, html=True)
    except TemporarySendError as e:
        log.warning("digest %s to %s postponed: %s", kind, chat_id, e)
        await unclaim(session_factory, chat_id, kind, day)  # retry on the next tick within the window
        return False
    except PermanentSendError as e:
        log.info("digest %s to %s not delivered: %s", kind, chat_id, e)
        return False
    if delete_at is not None and mid:
        async with session_factory() as s:
            s.add(ScheduledDeletion(chat_id=chat_id, message_id=mid, delete_at=delete_at, attempts=0))
            await s.commit()
    return True


async def _users_map(s, ids) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u for u in (await s.execute(select(User).where(User.id.in_(ids)))).scalars()}


async def send_due_digests(session_factory, sender: Sender, now: datetime, default_tz: str = "Asia/Almaty") -> int:
    sent = 0
    async with session_factory() as s:
        groups = list((await s.execute(select(Group).where(Group.digest_enabled.is_(True)))).scalars())
    for g in groups:
        local = now.astimezone(get_zone(g.timezone))
        if MORNING_FROM <= local.hour < MORNING_UNTIL and await claim(session_factory, g.telegram_chat_id, "DAILY",
                                                                       local.date()):
            start, end = _local_day_bounds(local.date(), g.timezone)
            async with session_factory() as s:
                today_tasks = list((await s.execute(select(Task).where(
                    Task.group_id == g.id, Task.status.in_(("TODO", "IN_PROGRESS")), Task.deadline >= start,
                    Task.deadline < end).order_by(Task.deadline))).scalars())
                overdue = list((await s.execute(select(Task).where(Task.group_id == g.id, Task.status == "OVERDUE")
                                                .order_by(Task.deadline))).scalars())
                users = await _users_map(s, [t.assignee_id for t in today_tasks + overdue])
                from app.services.report_service import morning_plans
                try:
                    plans = await morning_plans(s, g.id, local.date())
                except Exception:
                    await s.rollback()
                    plans = []
            delete_at = datetime.combine(local.date(), time(MORNING_UNTIL, 0), get_zone(g.timezone)).astimezone(timezone.utc)
            sent += await _send(session_factory, sender, g.telegram_chat_id, "DAILY", local.date(),
                                build_group_morning(g, today_tasks, overdue, users, local.date(), plans), delete_at)
        if (local.weekday() == WEEKLY_WEEKDAY and WEEKLY_FROM <= local.hour < WEEKLY_UNTIL
                and await claim(session_factory, g.telegram_chat_id, "WEEKLY", local.date())):
            week_ago = now - timedelta(days=7)
            async with session_factory() as s:
                done = list((await s.execute(select(Task).where(Task.group_id == g.id, Task.status == "DONE",
                                                                Task.completed_at >= week_ago))).scalars())
                created = len((await s.execute(select(Task.id).where(Task.group_id == g.id,
                                                                     Task.created_at >= week_ago))).all())
                states = [st for (st,) in (await s.execute(select(Task.status).where(
                    Task.group_id == g.id, Task.status.in_(ACTIVE)))).all()]
                users = await _users_map(s, [t.assignee_id for t in done])
            sent += await _send(session_factory, sender, g.telegram_chat_id, "WEEKLY", local.date(),
                                build_group_weekly(g, done, created, states.count("OVERDUE"),
                                                   len(states) - states.count("OVERDUE"), users), now + WEEKLY_TTL)
    sent += await _send_personal(session_factory, sender, now, default_tz)
    return sent


async def _send_personal(session_factory, sender: Sender, now: datetime, tz: str) -> int:
    local = now.astimezone(get_zone(tz))
    morning = MORNING_FROM <= local.hour < MORNING_UNTIL
    weekly = local.weekday() == WEEKLY_WEEKDAY and WEEKLY_FROM <= local.hour < WEEKLY_UNTIL
    if not (morning or weekly):
        return 0
    sent = 0
    async with session_factory() as s:
        users = list((await s.execute(select(User).where(User.notifications_enabled.is_(True),
                                                         User.digest_dm.is_(True)))).scalars())
        if not users:
            return 0
        uids = [u.id for u in users]
        # only tasks of groups the user is still a member of
        member_rows = (await s.execute(select(GroupMember.user_id, GroupMember.group_id)
                                       .where(GroupMember.user_id.in_(uids)))).all()
        member_of = {(u, g) for u, g in member_rows}
        tasks = [t for t in (await s.execute(select(Task).where(Task.assignee_id.in_(uids)))).scalars()
                 if (t.assignee_id, t.group_id) in member_of]
        groups = {g.id: g.title or "Группа" for g in (await s.execute(select(Group))).scalars()}
        start, end = _local_day_bounds(local.date(), tz)
        reminders = list((await s.execute(select(Reminder).where(
            Reminder.user_id.in_(uids), Reminder.status.in_(("PENDING", "SENT")), Reminder.event_at >= start,
            Reminder.event_at < end).order_by(Reminder.event_at))).scalars()) if morning else []
        personal = list((await s.execute(select(PersonalItem).where(
            PersonalItem.user_id.in_(uids), PersonalItem.done.is_(False), PersonalItem.due_at.is_not(None),
            PersonalItem.due_at < end).order_by(PersonalItem.due_at))).scalars()) if morning else []
    week_ago = now - timedelta(days=7)
    for u in users:
        mine = [t for t in tasks if t.assignee_id == u.id]
        if morning:
            today_tasks = sorted([t for t in mine if t.status in ("TODO", "IN_PROGRESS") and t.deadline
                                  and start <= t.deadline < end], key=lambda t: t.deadline)
            my_rem = [r for r in reminders if r.user_id == u.id and r.lead != "PLAN"]
            my_items = [i for i in personal if i.user_id == u.id]
            if (today_tasks or my_rem or my_items) and await claim(session_factory, u.telegram_id, "DAILY",
                                                                   local.date()):
                overdue = [t for t in mine if t.status == "OVERDUE"]
                sent += await _send(session_factory, sender, u.telegram_id, "DAILY", local.date(),
                                    build_personal_morning(u, today_tasks, overdue, groups, tz, local.date(), my_rem,
                                                           my_items), None)
        if weekly:
            done = sum(1 for t in mine if t.status == "DONE" and t.completed_at and t.completed_at >= week_ago)
            active = sum(1 for t in mine if t.status in ("TODO", "IN_PROGRESS"))
            overdue_n = sum(1 for t in mine if t.status == "OVERDUE")
            if (done or active or overdue_n) and await claim(session_factory, u.telegram_id, "WEEKLY", local.date()):
                sent += await _send(session_factory, sender, u.telegram_id, "WEEKLY", local.date(),
                                    build_personal_weekly(u, done, active, overdue_n), None)
    return sent


async def run_deletions(session_factory, sender: Sender, now: datetime, limit: int = 50) -> int:
    done = 0
    async with session_factory() as s:
        due = list((await s.execute(select(ScheduledDeletion).where(ScheduledDeletion.delete_at <= now)
                                    .order_by(ScheduledDeletion.delete_at).limit(limit)
                                    .with_for_update(skip_locked=True))).scalars())
        for row in due:
            if await sender.delete(row.chat_id, row.message_id) or row.attempts >= 4:
                await s.delete(row)
                done += 1
            else:
                row.attempts += 1
        await s.commit()
    return done
