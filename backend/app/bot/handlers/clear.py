from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from app.bot.handlers.common import handle_cb_errors, handle_errors, try_delete
from app.core.timeutils import utcnow
from app.database.models import ScheduledDeletion
from app.services import clear_service
from app.services.permission_service import PermissionService
from app.services.telegram_service import TelegramSender
from datetime import timedelta

router = Router()
RESULT_TTL = timedelta(seconds=20)


async def _is_admin(bot, chat_id: int, user_id: int) -> bool:
    try:
        return (await bot.get_chat_member(chat_id, user_id)).status in ("creator", "administrator")
    except Exception:
        return False


@router.message(Command("clear"))
@handle_errors
async def clear_cmd(message: Message, session, group, member):
    if group is None:
        await message.answer("Команда /clear работает в группе: она убирает сообщения бота из чата.")
        return
    PermissionService.ensure_group_admin(member)
    n = await clear_service.count(session, message.chat.id)
    await try_delete(message)
    if n == 0:
        sent = await message.answer("🧹 Убирать нечего: бот помнит только сообщения, отправленные после "
                                    "включения этой команды.")
        session.add(ScheduledDeletion(chat_id=message.chat.id, message_id=sent.message_id,
                                      delete_at=utcnow() + RESULT_TTL))
        return
    markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"🧹 Удалить ({n})", callback_data="clr:go"),
        InlineKeyboardButton(text="Отмена", callback_data="clr:no")]])
    await message.answer(f"Удалить сообщения бота из этого чата: {n} шт.?\n"
                         "Задачи и данные не пострадают, исчезнут только сообщения. "
                         "Сообщения старше 48 часов Telegram может не дать удалить.", reply_markup=markup)


@router.callback_query(F.data.in_({"clr:go", "clr:no"}))
@handle_cb_errors
async def clear_cb(cb: CallbackQuery, session, session_factory):
    chat_id = cb.message.chat.id
    if not await _is_admin(cb.bot, chat_id, cb.from_user.id):
        await cb.answer("Только админы группы могут очищать чат.", show_alert=True)
        return
    if cb.data == "clr:no":
        await cb.answer("Отменено")
        await cb.message.delete()
        return
    await cb.answer("Удаляю…")
    await session.commit()  # release the connection before the slow part
    done, left = await clear_service.clear_chat(session_factory, TelegramSender(cb.bot), chat_id)
    try:
        await cb.message.delete()
    except Exception:
        pass
    text = f"🧹 Готово: удалено {done} сообщ." + (f"\nОсталось ещё {left}: повторите /clear." if left else "")
    sent = await cb.message.answer(text)
    session.add(ScheduledDeletion(chat_id=chat_id, message_id=sent.message_id, delete_at=utcnow() + RESULT_TTL))

