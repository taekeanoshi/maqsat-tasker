"""/report dialog in the group: what was done today -> what is planned tomorrow. Each person has their own session."""
import uuid
from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from app.bot.handlers.common import args_of, handle_cb_errors, handle_errors, try_delete
from app.core.timeutils import utcnow
from app.database.models import Group, ScheduledDeletion
from app.services import report_service as rs
from app.services.telegram_service import display_name

router = Router()
ASK_DONE = "📝 {who}, что ты сделал сегодня?\nНапиши одним сообщением."
ASK_PLAN = "➡️ {who}, что будешь делать завтра?\nСледующее твоё сообщение я приму как план."


class ActiveReport(BaseFilter):
    """True only for plain text from a person who has an open /report dialog in this chat."""

    async def __call__(self, message: Message, session=None, group=None, user=None) -> bool | dict:
        if group is None or user is None or not message.text or message.text.startswith("/"):
            return False
        try:  # a savepoint keeps the message transaction usable if the reports tables are missing
            async with session.begin_nested():
                row = await rs.get_session(session, group.id, user.id, utcnow())
        except Exception:
            return False
        return {"rsession": row} if row is not None else False


async def _ask(bot, chat_id: int, user, text: str, row) -> None:
    sent = await bot.send_message(chat_id, text.format(who=display_name(user)))
    rs.add_id(row, sent.message_id)


async def _cleanup(bot, chat_id: int, ids: list[int]) -> None:
    for mid in ids:
        try:
            await bot.delete_message(chat_id, mid)
        except Exception:
            pass


@router.message(Command("report"))
@handle_errors
async def report_cmd(message: Message, session, user, group):
    if group is None:
        await message.answer("Отчёты сдаются в группе: напишите /report там, где работает команда.")
        return
    await try_delete(message)
    row = await rs.open_session(session, group, user, message.chat.id, utcnow())
    await _ask(message.bot, message.chat.id, user, ASK_DONE, row)


@router.message(Command("reportoff"))
@handle_errors
async def reportoff_cmd(message: Message, session, user, group):
    if group is None:
        return
    ok = await rs.unsubscribe(session, group.id, user.id)
    await message.answer("🔕 Больше не напоминаю тебе об отчётах. Вернуться можно командой /report." if ok
                         else "Ты и так не в списке напоминаний об отчётах.")


@router.message(ActiveReport())
@handle_errors
async def report_text(message: Message, session, user, group, rsession):
    text = rs.clean(message.text)
    if not text:
        return
    rs.add_id(rsession, message.message_id)
    if rsession.stage == "DONE":
        rsession.done_text, rsession.stage = text, "PLAN"
        rsession.expires_at = utcnow() + rs.SESSION_TTL
        await _ask(message.bot, message.chat.id, user, ASK_PLAN, rsession)
        return
    await rs.save_report(session, group.id, user.id, rsession.for_date, rsession.done_text, text)
    ids = rs.ids_of(rsession)
    day, done = rsession.for_date, rsession.done_text
    await session.delete(rsession)
    await session.flush()
    await message.answer(rs.format_report(user, day, done, text), parse_mode="HTML")
    await _cleanup(message.bot, message.chat.id, ids)
    from app.services.sheets_service import push_report
    await push_report(day, display_name(user), done)


async def _group_of(session, chat_id: int) -> Group | None:
    return (await session.execute(select(Group).where(Group.telegram_chat_id == chat_id))).scalar_one_or_none()


@router.callback_query(F.data == "rep:go")
@handle_cb_errors
async def rep_go(cb: CallbackQuery, session, user):
    g = await _group_of(session, cb.message.chat.id)
    if g is None:
        await cb.answer()
        return
    row = await rs.open_session(session, g, user, cb.message.chat.id, utcnow())
    await cb.answer("Пишу вопрос")
    await _ask(cb.bot, cb.message.chat.id, user, ASK_DONE, row)


@router.callback_query(F.data == "rep:skip")
@handle_cb_errors
async def rep_skip(cb: CallbackQuery, session, user):
    g = await _group_of(session, cb.message.chat.id)
    if g is None:
        await cb.answer()
        return
    await rs.subscribe(session, g.id, user.id)
    await rs.save_report(session, g.id, user.id, rs.local_report_date(utcnow(), g.timezone), None, None, "SKIP")
    await cb.answer("Ок, сегодня без отчёта")
    sent = await cb.message.answer(f"🙅 {display_name(user)} сегодня без отчёта.")
    session.add(ScheduledDeletion(chat_id=sent.chat.id, message_id=sent.message_id,
                                  delete_at=utcnow() + rs.REMIND_TTL / 4))


def _kb(page: int, pages: int, key: str) -> InlineKeyboardMarkup | None:
    if pages <= 1:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="◀ Назад", callback_data=f"rp:{max(page - 1, 0)}:{key}"),
        InlineKeyboardButton(text=f"{page + 1}/{pages}", callback_data="rp:noop"),
        InlineKeyboardButton(text="Вперёд ▶", callback_data=f"rp:{min(page + 1, pages - 1)}:{key}")]])


async def _render(session, group_id, key: str, page: int):
    person = None
    if key != "0":
        from app.database.models import User
        person = await session.get(User, uuid.UUID(key))
    rows, total = await rs.page_reports(session, group_id, person.id if person else None, page)
    pages = max(1, -(-total // rs.PAGE))
    page = min(max(page, 0), pages - 1)
    title = f"Отчёты: {display_name(person)}" if person else "Последние отчёты команды"
    return rs.table(rows, person is None, title, page, total), _kb(page, pages, key)


@router.message(Command("reports"))
@handle_errors
async def reports_cmd(message: Message, session, user, group):
    if group is None:
        await message.answer("Отчёты смотрят в группе: /reports или /reports @username.")
        return
    arg = args_of(message)
    key = "0"
    if arg:
        person = user if arg.lower() in ("me", "я") else await rs.find_person(session, group.id, arg)
        if person is None:
            await message.answer("Не нашёл такого участника. Пример: /reports @username или /reports me")
            return
        key = person.id.hex
    text, kb = await _render(session, group.id, key, 0)
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data.startswith("rp:"))
@handle_cb_errors
async def reports_page(cb: CallbackQuery, session):
    parts = cb.data.split(":")
    if len(parts) != 3:
        await cb.answer()
        return
    g = await _group_of(session, cb.message.chat.id)
    if g is None:
        await cb.answer()
        return
    text, kb = await _render(session, g.id, parts[2], int(parts[1]))
    try:
        await cb.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass
    await cb.answer()
