"""Personal assistant in the private chat: plain-text reminders, inbox and checklists, day plan, focus timer."""
import html
import uuid
from datetime import datetime
from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from app.bot.handlers.common import args_of, handle_cb_errors, handle_errors, try_delete
from app.bot.handlers.reminders import start_wizard
from app.core.config import get_settings
from app.core.errors import InvalidInput
from app.core.nlp import _strip as strip_spans, find_deadline, is_reminder_request, parse_reminder_phrase
from app.core.timeutils import fmt_long, get_zone, utcnow
from app.database.models import PersonalList
from app.services.focus_service import FocusService, fmt_duration, parse_focus_args, started_text
from app.services.personal_service import PersonalService, list_label
from app.services.plan_service import accept_plan, build_plan, render_plan, save_plan
from app.services.reminder_service import ReminderService, repeat_label
from app.services.telegram_service import GCAL_BUTTON, gcal_link

router = Router()
e = html.escape
SHOW_ITEMS = 40
PRIVATE_ONLY = "🔒 Это личная функция — она работает в личных сообщениях с ботом."


def btn(text: str, data: str | None = None, url: str | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, url=url) if url else InlineKeyboardButton(text=text, callback_data=data)


def _tz() -> str:
    return get_settings().default_timezone


def _app_link(startapp: str) -> str:
    s = get_settings()
    return f"https://t.me/{s.bot_username}/{s.miniapp_short_name}?startapp={startapp}"


async def _private(message: Message) -> bool:
    if message.chat.type == "private":
        return True
    s = get_settings()
    await message.answer(PRIVATE_ONLY, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
        btn("🤖 Открыть бота", url=f"https://t.me/{s.bot_username}?start=assistant")]]))
    return False


def _short_due(dt: datetime | None, now: datetime) -> str:
    if dt is None:
        return ""
    zone = get_zone(_tz())
    loc, today = dt.astimezone(zone), now.astimezone(zone).date()
    if loc.date() == today:
        return f"{loc:%H:%M}"
    return f"{loc:%d.%m %H:%M}"


# ------------------------------------------------------------------------------------------ lists

async def render_list(session, lst: PersonalList):
    items = await PersonalService.items(session, lst.id)
    now = utcnow()
    done = sum(1 for i in items if i.done)
    lines = [f"{e(list_label(lst))} · <b>{done}/{len(items)}</b>" if items else f"{e(list_label(lst))}"]
    if not items:
        lines += ["", "Пока пусто."]
    lines += ["", "Тапните пункт — отметить. Добавить: <b>ответьте на это сообщение</b>, каждый пункт с новой строки."]
    rows = []
    for it in items[:SHOW_ITEMS]:
        due = _short_due(it.due_at, now)
        label = ("✅ " if it.done else "⬜ ") + it.title[:48] + (f" · {due}" if due and not it.done else "")
        rows.append([btn(label, f"pl:t:{it.id}")])
    if len(items) > SHOW_ITEMS:
        lines.append(f"\n…и ещё {len(items) - SHOW_ITEMS} в приложении")
    tail = []
    if done:
        tail.append(btn("🧹 Убрать выполненные", f"pl:c:{lst.id}"))
    tail.append(btn("📱 В приложении", url=_app_link("personal")))
    rows.append(tail)
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


async def send_list(bot, session, chat_id: int, lst: PersonalList) -> None:
    text, markup = await render_list(session, lst)
    msg = await bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")
    lst.chat_id, lst.message_id = chat_id, msg.message_id  # replies to this message add items


async def _refresh(cb_or_bot, session, lst: PersonalList, chat_id: int | None = None, message_id: int | None = None):
    text, markup = await render_list(session, lst)
    try:
        if isinstance(cb_or_bot, CallbackQuery):
            await cb_or_bot.message.edit_text(text, reply_markup=markup, parse_mode="HTML")
        else:
            await cb_or_bot.edit_message_text(text, chat_id=chat_id, message_id=message_id, reply_markup=markup,
                                              parse_mode="HTML")
    except TelegramBadRequest as ex:
        if "not modified" not in str(ex):
            raise


@router.message(Command("inbox"))
@handle_errors
async def inbox_cmd(message: Message, session, user):
    if not await _private(message):
        return
    await send_list(message.bot, session, message.chat.id, await PersonalService.inbox(session, user.id))


@router.message(Command("list"))
@handle_errors
async def list_cmd(message: Message, session, user):
    if not await _private(message):
        return
    name = args_of(message)
    if not name:
        await lists_cmd(message, session, user)
        return
    lst, _ = await PersonalService.get_or_create(session, user.id, name)
    await send_list(message.bot, session, message.chat.id, lst)


@router.message(Command("lists"))
@handle_errors
async def lists_cmd(message: Message, session, user):
    if not await _private(message):
        return
    rows = []
    for lst in await PersonalService.lists(session, user.id):
        items = await PersonalService.items(session, lst.id)
        open_n = sum(1 for i in items if not i.done)
        rows.append([btn(f"{list_label(lst)} · {open_n}", f"pl:o:{lst.id}")])
    await message.answer("🗂 <b>Ваши списки</b>\n\nНовый список: <code>/list покупки</code>",
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML")


def _split_due(text: str, now: datetime) -> tuple[str, datetime | None]:
    hit = find_deadline(text, _tz(), now)
    if hit is None:
        return text.strip(), None
    title = strip_spans(text, hit.spans)
    return (title or text.strip()), hit.at


async def _added_reply(message_or_cb, item, lst: PersonalList, edit: bool = False):
    now = utcnow()
    lines = [f"{e(list_label(lst))} ← <b>{e(item.title)}</b>"]
    rows = []
    if item.due_at:
        lines.append(f"⏰ {e(fmt_long(item.due_at, _tz()))}")
        if item.due_at > now:
            rows.append([btn("🔔 Напомнить в это время", f"pi:rm:{item.id}")])
    rows.append([btn("↩️ Отменить", f"pi:u:{item.id}"), btn("📂 Открыть список", f"pl:o:{lst.id}")])
    markup = InlineKeyboardMarkup(inline_keyboard=rows)
    if edit:
        await message_or_cb.message.edit_text("\n".join(lines), reply_markup=markup, parse_mode="HTML")
    else:
        await message_or_cb.answer("\n".join(lines), reply_markup=markup, parse_mode="HTML")


@router.message(Command("add"))
@handle_errors
async def add_cmd(message: Message, session, user):
    if not await _private(message):
        return
    text = args_of(message)
    if not text:
        await message.answer("Напишите, что добавить во «Входящие»:\n<code>/add купить воды</code>\n"
                             "<code>/add сдать справку завтра в 11</code>", parse_mode="HTML")
        return
    title, due = _split_due(text, utcnow())
    lst = await PersonalService.inbox(session, user.id)
    item = (await PersonalService.add(session, lst, [title], due))[0]
    await _added_reply(message, item, lst)


@router.callback_query(F.data.startswith("pl:"))
@handle_cb_errors
async def list_cb(cb: CallbackQuery, session, user):
    _, action, arg = cb.data.split(":", 2)
    if action == "t":
        item = await PersonalService.get_item(session, uuid.UUID(arg), user.id)
        PersonalService.set_done(item, not item.done)
        await session.flush()
        lst = await PersonalService.get_list(session, item.list_id, user.id)
        await _refresh(cb, session, lst)
        await cb.answer("Готово ✅" if item.done else "Вернул в список")
    elif action == "c":
        lst = await PersonalService.get_list(session, uuid.UUID(arg), user.id)
        n = await PersonalService.clear_done(session, lst)
        await _refresh(cb, session, lst)
        await cb.answer(f"Убрано: {n}")
    elif action == "o":
        lst = await PersonalService.get_list(session, uuid.UUID(arg), user.id)
        await send_list(cb.bot, session, cb.message.chat.id, lst)
        await cb.answer()
    else:
        await cb.answer()


@router.callback_query(F.data.startswith("pi:"))
@handle_cb_errors
async def item_cb(cb: CallbackQuery, session, user):
    _, action, arg = cb.data.split(":", 2)
    item = await PersonalService.get_item(session, uuid.UUID(arg), user.id)
    if action == "u":
        await session.delete(item)
        await cb.message.edit_text(f"↩️ Отменено: {e(item.title)}", parse_mode="HTML")
        await cb.answer()
    elif action == "rm":
        if item.due_at is None:
            raise InvalidInput("У пункта нет времени.")
        r = await ReminderService.create_direct(session, user.id, item.title, item.due_at, "AT", tz=_tz())
        await cb.message.edit_text(f"🔔 Напомню {e(fmt_long(r.event_at, _tz()))}: <b>{e(r.text)}</b>",
                                   parse_mode="HTML")
        await cb.answer("Напоминание поставлено")


async def _is_list_reply(message: Message, session=None, user=None) -> bool:
    rm = message.reply_to_message
    if message.chat.type != "private" or rm is None or rm.from_user is None or not rm.from_user.is_bot:
        return False
    if session is None or user is None or not message.text or message.text.startswith("/"):
        return False
    lst = (await session.execute(select(PersonalList).where(
        PersonalList.user_id == user.id, PersonalList.chat_id == message.chat.id,
        PersonalList.message_id == rm.message_id))).scalar_one_or_none()
    return lst is not None


@router.message(F.text, _is_list_reply)
@handle_errors
async def list_reply(message: Message, session, user):
    lst = (await session.execute(select(PersonalList).where(
        PersonalList.user_id == user.id, PersonalList.chat_id == message.chat.id,
        PersonalList.message_id == message.reply_to_message.message_id))).scalar_one()
    lines = [ln.strip(" -•*\t") for ln in message.text.splitlines()]
    await PersonalService.add(session, lst, [ln for ln in lines if ln])
    await try_delete(message)
    await _refresh(message.bot, session, lst, message.chat.id, lst.message_id)


# ------------------------------------------------------------------------------------------ plan

@router.message(Command("plan"))
@handle_errors
async def plan_cmd(message: Message, session, user):
    if not await _private(message):
        return
    await _send_plan(message, session, user)


async def _send_plan(message_or_cb, session, user, edit: bool = False):
    tz, now = _tz(), utcnow()
    plan = await build_plan(session, user.id, tz, now)
    await save_plan(session, user.id, plan, tz, now)
    work = [b for b in plan.blocks if b.kind != "reminder"]
    rows = [[btn("✅ Принять", "pn:ok"), btn("🔄 Пересобрать", "pn:re")]] if work else []
    markup = InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
    text = render_plan(plan, tz, now)
    if edit:
        try:
            await message_or_cb.message.edit_text(text, reply_markup=markup, parse_mode="HTML")
        except TelegramBadRequest as ex:
            if "not modified" not in str(ex):
                raise
    else:
        await message_or_cb.answer(text, reply_markup=markup, parse_mode="HTML")


@router.callback_query(F.data.startswith("pn:"))
@handle_cb_errors
async def plan_cb(cb: CallbackQuery, session, user):
    action = cb.data.split(":", 1)[1]
    if action == "re":
        await _send_plan(cb, session, user, edit=True)
        await cb.answer("Пересобрал")
        return
    tz, now = _tz(), utcnow()
    n = await accept_plan(session, user.id, tz, now)
    plan = await build_plan(session, user.id, tz, now)  # same rules -> same blocks; shown as accepted
    await cb.message.edit_text(render_plan(plan, tz, now, accepted=True), parse_mode="HTML")
    await cb.answer(f"Принято: напоминаний {n}")


# ------------------------------------------------------------------------------------------ focus

FOCUS_BUTTONS = [("⏹ Стоп", "fc:stop")]


@router.message(Command("focus"))
@handle_errors
async def focus_cmd(message: Message, session, user):
    if not await _private(message):
        return
    arg = args_of(message)
    if arg.lower() in ("stop", "стоп", "off"):
        await _stop_focus(message, session, user)
        return
    minutes, label = parse_focus_args(arg)
    f = await FocusService.start(session, user.id, message.chat.id, minutes, label)
    await message.answer(started_text(f, _tz()), parse_mode="HTML",
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("⏹ Стоп", "fc:stop")]]))


async def _today_focus(session, user_id) -> int:
    from app.services.digest_service import _local_day_bounds
    tz = _tz()
    start, end = _local_day_bounds(utcnow().astimezone(get_zone(tz)).date(), tz)
    return await FocusService.seconds_between(session, user_id, start, end)


async def _stop_focus(message: Message, session, user):
    f = await FocusService.stop(session, user.id)
    total = await _today_focus(session, user.id)
    if f is None:
        await message.answer(f"Таймер не запущен. Начать: /focus 25\n🎯 Сегодня в фокусе: {fmt_duration(total)}")
    else:
        await message.answer(f"⏹ Фокус завершён.\n🎯 Сегодня в фокусе: <b>{fmt_duration(total)}</b>", parse_mode="HTML")


@router.callback_query(F.data.startswith("fc:"))
@handle_cb_errors
async def focus_cb(cb: CallbackQuery, session, user):
    action = cb.data.split(":", 1)[1]
    if action == "stop":
        f = await FocusService.stop(session, user.id)
        total = await _today_focus(session, user.id)
        await cb.message.edit_text(("⏹ Фокус завершён." if f else "Таймер уже остановлен.")
                                   + f"\n🎯 Сегодня в фокусе: <b>{fmt_duration(total)}</b>", parse_mode="HTML")
        await cb.answer()
        return
    prev = await FocusService.active(session, user.id)
    minutes = prev.minutes if prev else 25
    f = await FocusService.start(session, user.id, cb.message.chat.id, minutes, None)
    await cb.message.edit_text(started_text(f, _tz()), parse_mode="HTML",
                               reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("⏹ Стоп", "fc:stop")]]))
    await cb.answer("Поехали 🎯")


# ------------------------------------------------------------------------------------------ plain text

def _quick_markup(r) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("✏️ Изменить время", f"rq:e:{r.id}"), btn("✖️ Отменить", f"rq:x:{r.id}")],
        [btn(GCAL_BUTTON, url=gcal_link(r.text, r.event_at, details="Напоминание из Maqsat Tasker",
                                        repeat=r.repeat))]])


def _quick_text(r, tz: str) -> str:
    lines = [f"✅ Напомню {e(fmt_long(r.event_at, tz))}", f"<b>{e(r.text)}</b>"]
    if r.repeat != "NONE":
        lines.append(f"🔁 {e(repeat_label(r.repeat, r.event_at, tz, r.anchor_day))}")
    return "\n".join(lines)


async def _create_reminder_from_phrase(message: Message, session, user, text: str) -> None:
    tz, now = _tz(), utcnow()
    ph = parse_reminder_phrase(text, tz, now)
    if not ph.text:
        await start_wizard(message.bot, session, message.chat.id, user, None)
        return
    if ph.at is None or ph.at <= now:
        await start_wizard(message.bot, session, message.chat.id, user, ph.text)  # asks "when?"
        return
    r = await ReminderService.create_direct(session, user.id, ph.text, ph.at, "AT", origin_chat_id=message.chat.id,
                                            now=now, repeat=ph.repeat, anchor_day=ph.anchor_day, tz=tz)
    await message.answer(_quick_text(r, tz), parse_mode="HTML", reply_markup=_quick_markup(r))


@router.callback_query(F.data.startswith("rq:"))
@handle_cb_errors
async def quick_cb(cb: CallbackQuery, session, user):
    _, action, arg = cb.data.split(":", 2)
    r = await ReminderService.cancel(session, uuid.UUID(arg), user.id)
    if action == "x":
        await cb.message.edit_text(f"✖️ Напоминание отменено: {e(r.text)}", parse_mode="HTML")
    else:
        await cb.message.edit_text(f"✏️ Меняем время: {e(r.text)}", parse_mode="HTML")
        await start_wizard(cb.bot, session, cb.message.chat.id, user, r.text)
    await cb.answer()


def _source_text(m: Message | None) -> str:
    return ((m.text or m.caption or "") if m else "").strip()


@router.message(F.chat.type == "private", F.text | F.caption)
@handle_errors
async def plain_text(message: Message, session, user):
    """Anything typed (or forwarded) to the bot in private: 'напомни ...' -> reminder; otherwise ask what to do."""
    text = _source_text(message)
    if not text or (message.text or "").startswith("/"):
        return
    user.notifications_enabled = True  # the user writes to the bot, so the bot may write back
    if is_reminder_request(text) and not message.forward_origin:
        await _create_reminder_from_phrase(message, session, user, text)
        return
    now = utcnow()
    hit = find_deadline(text, _tz(), now)
    rows = []
    if hit and hit.at > now:
        rows.append([btn(f"🔔 Напомнить {fmt_long(hit.at, _tz())}", "as:r")])
    rows.append([btn("🔔 Напоминание", "as:R"), btn("📥 Во «Входящие»", "as:i")])
    lists = [l for l in await PersonalService.lists(session, user.id) if l.kind == "LIST"][-3:]
    if lists:
        rows.append([btn(list_label(l)[:24], f"as:l:{l.id}") for l in lists])
    rows.append([btn("✖️ Ничего", "as:x")])
    await message.reply("Что сделать с этим?", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("as:"))
@handle_cb_errors
async def assist_cb(cb: CallbackQuery, session, user):
    parts = cb.data.split(":")
    action = parts[1]
    if action == "x":
        await try_delete(cb.message)
        await cb.answer()
        return
    text = _source_text(cb.message.reply_to_message)
    if not text:
        await cb.answer("Не вижу исходное сообщение — пришлите его ещё раз.", show_alert=True)
        return
    now = utcnow()
    if action == "r":
        hit = find_deadline(text, _tz(), now)
        if hit is None or hit.at <= now:
            raise InvalidInput("Время уже прошло — выберите «Напоминание».")
        title = strip_spans(text, hit.spans) or text
        r = await ReminderService.create_direct(session, user.id, title[:1000], hit.at, "AT",
                                                origin_chat_id=cb.message.chat.id, now=now, tz=_tz())
        await cb.message.edit_text(_quick_text(r, _tz()), parse_mode="HTML", reply_markup=_quick_markup(r))
    elif action == "R":
        await try_delete(cb.message)
        if find_deadline(text, _tz(), now, bare_hour=True):
            await _create_reminder_from_phrase(cb.message, session, user, "напомни " + text)
        else:
            await start_wizard(cb.bot, session, cb.message.chat.id, user, text[:1000])
    elif action == "i":
        title, due = _split_due(text, now)
        lst = await PersonalService.inbox(session, user.id)
        item = (await PersonalService.add(session, lst, [title], due))[0]
        await _added_reply(cb, item, lst, edit=True)
    elif action == "l":
        lst = await PersonalService.get_list(session, uuid.UUID(parts[2]), user.id)
        lines = [ln.strip(" -•*\t") for ln in text.splitlines()]
        added = await PersonalService.add(session, lst, [ln for ln in lines if ln])
        await cb.message.edit_text(f"{e(list_label(lst))} ← добавлено: {len(added)}",
                                   reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                                       btn("📂 Открыть список", f"pl:o:{lst.id}")]]), parse_mode="HTML")
    await cb.answer()

