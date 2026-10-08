"""/remind wizard (when -> what -> when to send), /reminders list and /today."""
import html
import uuid
from datetime import timedelta
from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from app.bot.handlers.common import args_of, handle_cb_errors, handle_errors, try_delete
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.timeutils import fmt_long, fmt_short, get_zone, utcnow
from app.database.models import Group, GroupMember, ReminderDraft, ScheduledDeletion, Task
from app.services.digest_service import _lines, _local_day_bounds, _users_map
from app.services.reminder_service import INPUT_STEPS, LEAD_LABEL, ReminderService, available_leads, repeat_label
from app.services.telegram_service import GCAL_BUTTON, gcal_link

router = Router()
e = html.escape
GROUP_MSG_TTL = timedelta(minutes=1)     # confirmations in groups disappear
LIST_TTL = timedelta(minutes=3)
EXAMPLES = ("Например: <code>21 октября 11:50</code>, <code>завтра в 10</code>, <code>пятница 15:00</code>, "
            "<code>через 2 часа</code>\nПовтор: <code>каждый понедельник в 10:00</code>, <code>по будням в 9</code>, "
            "<code>1-го числа</code>, <code>каждый год 5 мая</code>")


def btn(text: str, data: str | None = None, url: str | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, url=url) if url else InlineKeyboardButton(text=text, callback_data=data)


CANCEL = btn("✖️ Отмена", "rm:x")


async def _tz(session, chat_id: int) -> str:
    return await ReminderService.tz_for_chat(session, chat_id, get_settings().default_timezone)


def render(d: ReminderDraft, tz: str, error: str | None = None):
    lines = ["🔔 <b>Новое напоминание</b>"]
    if d.event_at:
        lines.append(f"🗓 {e(fmt_long(d.event_at, tz))}")
        if d.repeat and d.repeat != "NONE":
            lines.append(f"🔁 {e(repeat_label(d.repeat, d.event_at, tz, d.anchor_day))}")
    if d.text:
        lines.append(f"✍️ {e(d.text)}")
    lines.append("")
    rows = [[CANCEL]]
    if d.step == "WHEN":
        lines += ["⏰ <b>Когда?</b> Напишите дату и время сообщением", EXAMPLES]
    elif d.step == "TEXT":
        lines.append("✍️ <b>Что напомнить?</b> Напишите одним сообщением")
    elif d.step == "LEAD":
        lines.append("📨 <b>Когда прислать напоминание?</b> Оно придёт вам в личку.")
        leads = available_leads(d.event_at, utcnow())
        if d.repeat and d.repeat != "NONE":
            leads = list(LEAD_LABEL)  # every occurrence: the first one that fits is chosen automatically
        rows = [[btn(LEAD_LABEL[k], f"rm:ld:{k}") for k in leads]] if leads else []
        if not d.repeat or d.repeat == "NONE":
            rows.append([btn("✏️ Своё время", "rm:ld:CUSTOM")])
        rows.append([CANCEL])
    else:  # CUSTOM
        lines += ["📨 <b>Напишите, когда прислать напоминание</b>", EXAMPLES]
        rows = [[btn("↩️ Назад", "rm:bk"), CANCEL]]
    if error:
        lines.append(f"\n⚠️ {e(error)}")
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


async def show(bot, d: ReminderDraft, tz: str, error: str | None = None) -> None:
    text, markup = render(d, tz, error)
    if d.message_id:
        try:
            await bot.edit_message_text(text, chat_id=d.chat_id, message_id=d.message_id, reply_markup=markup,
                                        parse_mode="HTML")
            return
        except TelegramBadRequest as ex:
            if "not modified" in str(ex):
                return
    msg = await bot.send_message(d.chat_id, text, reply_markup=markup, parse_mode="HTML")
    d.message_id = msg.message_id


def _schedule_delete(session, chat_id: int, message_id: int | None, ttl: timedelta) -> None:
    if message_id and chat_id < 0:  # only in groups; private chats keep the confirmation
        session.add(ScheduledDeletion(chat_id=chat_id, message_id=message_id, delete_at=utcnow() + ttl, attempts=0))


async def start_wizard(bot, session, chat_id: int, user, text: str | None) -> None:
    """Used by the private assistant when a reminder phrase has no time: asks 'when?'."""
    d, _ = await ReminderService.start(session, chat_id, user, text)
    await show(bot, d, await _tz(session, chat_id))


@router.message(Command("remind"))
@handle_errors
async def remind_cmd(message: Message, session, user):
    d, old_ids = await ReminderService.start(session, message.chat.id, user, args_of(message) or None)
    for mid in old_ids:
        try:
            await message.bot.edit_message_text("⏹ Отменено: начат новый мастер.", chat_id=message.chat.id,
                                                message_id=mid)
        except Exception:
            pass
    await show(message.bot, d, await _tz(session, message.chat.id))
    await try_delete(message)


async def _has_reminder_input(message: Message, session=None, user=None) -> bool:
    if session is None or user is None or not message.text or message.text.startswith("/"):
        return False
    d = await ReminderService.get_draft(session, message.chat.id, user.id)
    return d is not None and d.step in INPUT_STEPS


@router.message(F.text, _has_reminder_input)
@handle_errors
async def remind_text(message: Message, session, user):
    """While the author's reminder wizard waits for input, the author's next message is the answer."""
    d = await ReminderService.get_draft(session, message.chat.id, user.id)
    tz = await _tz(session, message.chat.id)
    error = None
    try:
        if d.step == "WHEN":
            ReminderService.set_when(d, message.text, tz)
        elif d.step == "TEXT":
            ReminderService.set_text(d, message.text)
        else:  # CUSTOM
            at = ReminderService.set_custom(d, message.text, tz)
            await try_delete(message)
            await _finish(message.bot, session, d, user, "CUSTOM", at, tz)
            return
    except AppError as ex:
        error = ex.user_message
    await try_delete(message)
    await show(message.bot, d, tz, error=error)


async def _finish(bot, session, d: ReminderDraft, user, lead: str, remind_at, tz: str) -> None:
    chat_id, mid = d.chat_id, d.message_id
    r = await ReminderService.create(session, d, lead, remind_at)
    s = get_settings()
    lines = ["✅ <b>Напоминание создано</b>", "", e(r.text), f"🗓 {e(fmt_long(r.event_at, tz))}"]
    if r.repeat != "NONE":
        lines.append(f"🔁 {e(repeat_label(r.repeat, r.event_at, tz, r.anchor_day))}")
    lines.append(f"📨 Пришлю в личку: {e(fmt_long(r.remind_at, tz))}")
    rows = [[btn(GCAL_BUTTON, url=gcal_link(r.text, r.event_at, details="Напоминание из Maqsat Tasker",
                                            repeat=r.repeat))]]
    if not user.notifications_enabled:
        lines += ["", "⚠️ Чтобы я смог написать вам в личку, откройте бота и нажмите «Старт»."]
        rows.append([btn("🤖 Открыть бота", url=f"https://t.me/{s.bot_username}?start=remind")])
    markup = InlineKeyboardMarkup(inline_keyboard=rows)
    text = "\n".join(lines)
    try:
        await bot.edit_message_text(text, chat_id=chat_id, message_id=mid, reply_markup=markup, parse_mode="HTML")
    except TelegramBadRequest:
        mid = (await bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")).message_id
    _schedule_delete(session, chat_id, mid, GROUP_MSG_TTL)


@router.callback_query(F.data.startswith("rm:"))
@handle_cb_errors
async def remind_cb(cb: CallbackQuery, session, user):
    if cb.message is None:
        await cb.answer()
        return
    _, action, *rest = cb.data.split(":")
    arg = rest[0] if rest else None
    if action == "c":  # cancel a saved reminder from /reminders
        r = await ReminderService.cancel(session, uuid.UUID(arg), user.id)
        await session.flush()
        text, markup = await _list_view(session, user, await _tz(session, cb.message.chat.id))
        try:
            await cb.message.edit_text(text, reply_markup=markup, parse_mode="HTML")
        except TelegramBadRequest:
            pass
        await cb.answer(f"Удалено: {r.text[:40]}")
        return
    d = await ReminderService.get_draft(session, cb.message.chat.id, user.id)
    if d is None or d.message_id != cb.message.message_id:
        await cb.answer("Эти кнопки не для вас или мастер устарел. Начните заново: /remind", show_alert=True)
        return
    tz = await _tz(session, cb.message.chat.id)
    if action == "x":
        await ReminderService.cancel_draft(session, d)
        await cb.message.edit_text("⏹ Напоминание отменено.")
        _schedule_delete(session, cb.message.chat.id, cb.message.message_id, GROUP_MSG_TTL)
        await cb.answer()
        return
    if action == "ld" and arg == "CUSTOM":
        d.step = "CUSTOM"
    elif action == "ld":
        await _finish(cb.bot, session, d, user, arg, None, tz)
        await cb.answer("Готово ✅")
        return
    elif action == "bk":
        d.step = "LEAD"
    await show(cb.bot, d, tz)
    await cb.answer()


async def _list_view(session, user, tz: str):
    items = await ReminderService.list_active(session, user.id)
    if not items:
        return "🔔 Активных напоминаний нет.\nСоздать: /remind", None
    lines = ["🔔 <b>Ваши напоминания</b>", ""]
    rows = []
    for i, r in enumerate(items[:20], 1):
        lines.append(f"{i}. {e(r.text[:80])}\n    🗓 {e(fmt_short(r.event_at, tz))} · 📨 {e(fmt_short(r.remind_at, tz))}"
                     + (f"\n    🔁 {e(repeat_label(r.repeat, r.event_at, tz, r.anchor_day))}" if r.repeat != "NONE" else ""))
        rows.append(btn(f"✖️ {i}", f"rm:c:{r.id}"))
    if len(items) > 20:
        lines.append(f"…и ещё {len(items) - 20}")
    lines += ["", "Нажмите ✖️ с номером, чтобы удалить."]
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=[rows[i:i + 5] for i in range(0, len(rows), 5)])


@router.message(Command("reminders"))
@handle_errors
async def reminders_cmd(message: Message, session, user):
    text, markup = await _list_view(session, user, await _tz(session, message.chat.id))
    sent = await message.answer(text, reply_markup=markup, parse_mode="HTML")
    _schedule_delete(session, message.chat.id, sent.message_id, LIST_TTL)
    await try_delete(message)


async def build_today(session, user, group: Group | None, now=None) -> str:
    now = now or utcnow()
    s = get_settings()
    tz = group.timezone if group else s.default_timezone
    day = now.astimezone(get_zone(tz)).date()
    start, end = _local_day_bounds(day, tz)
    from app.services.digest_service import _date_ru
    if group is not None:
        today = list((await session.execute(select(Task).where(
            Task.group_id == group.id, Task.status.in_(("TODO", "IN_PROGRESS")), Task.deadline >= start,
            Task.deadline < end).order_by(Task.deadline))).scalars())
        overdue = list((await session.execute(select(Task).where(
            Task.group_id == group.id, Task.status == "OVERDUE").order_by(Task.deadline))).scalars())
        users = await _users_map(session, [t.assignee_id for t in today + overdue])
        parts = [f"📅 <b>Сегодня, {_date_ru(day)}</b> · {e(group.title or 'группа')}"]
        parts += ["", *_lines(today, users, tz)] if today else ["", "Задач с дедлайном на сегодня нет."]
        if overdue:
            parts += ["", "🔴 <b>Просрочено</b>", *_lines(overdue, users, tz)]
        parts += ["", "Ваши личные дела и напоминания: /today в личке у бота"]
        return "\n".join(parts)
    gids = [g for (g,) in (await session.execute(select(GroupMember.group_id).where(
        GroupMember.user_id == user.id))).all()]
    mine = list((await session.execute(select(Task).where(
        Task.assignee_id == user.id, Task.group_id.in_(gids),
        Task.status.in_(("TODO", "IN_PROGRESS", "OVERDUE"))).order_by(Task.deadline))).scalars()) if gids else []
    today = [t for t in mine if t.status != "OVERDUE" and t.deadline and start <= t.deadline < end]
    overdue = [t for t in mine if t.status == "OVERDUE"]
    groups = {g.id: g.title or "Группа" for g in (await session.execute(
        select(Group).where(Group.id.in_(gids)))).scalars()} if gids else {}
    rems = [r for r in await ReminderService.for_day(session, user.id, start, end) if r.lead != "PLAN"]
    from app.services.focus_service import FocusService, fmt_duration
    from app.services.personal_service import PersonalService
    personal = await PersonalService.due_between(session, [user.id], start, end)
    focus = await FocusService.seconds_between(session, user.id, start, end, now=now)
    parts = [f"📅 <b>Ваш день, {_date_ru(day)}</b>"]
    if today:
        parts += ["", "📋 <b>Задачи</b>", *_lines(today, {}, tz, with_who=False, groups=groups)]
    if personal:
        parts += ["", "📥 <b>Личные дела</b>",
                  *[f"• {fmt_short(i.due_at, tz).split(' • ')[-1]} {e(i.title)}"
                    + (" <i>(просрочено)</i>" if i.due_at < now else "") for i in personal[:15]]]
    if rems:
        parts += ["", "🔔 <b>Напоминания на сегодня</b>",
                  *[f"• {fmt_short(r.event_at, tz).split(' • ')[-1]} {e(r.text)}" for r in rems]]
    if overdue:
        parts += ["", "🔴 <b>Просрочено</b>", *_lines(overdue, {}, tz, with_who=False, groups=groups)]
    if focus:
        parts += ["", f"🎯 В фокусе сегодня: {fmt_duration(focus)}"]
    if not (today or rems or overdue or personal):
        parts += ["", "На сегодня ничего нет — свободный день ✨"]
    parts += ["", "Собрать расписание: /plan"]
    return "\n".join(parts)


@router.message(Command("today"))
@handle_errors
async def today_cmd(message: Message, session, user, group):
    sent = await message.answer(await build_today(session, user, group), parse_mode="HTML")
    _schedule_delete(session, message.chat.id, sent.message_id, LIST_TTL)
    if group is not None:
        await try_delete(message)
