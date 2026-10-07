import functools
import logging
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from app.core.config import get_settings
from app.core.errors import AppError
from app.services import alerts

log = logging.getLogger(__name__)
STATUS = {"TODO": "⚪ К выполнению", "IN_PROGRESS": "🟡 В работе", "DONE": "🟢 Выполнено",
          "OVERDUE": "🔴 Просрочено", "CANCELLED": "⚫ Отменено"}
GROUP_ONLY = "Эта команда работает в группе, где подключён бот."


def handle_errors(fn):
    @functools.wraps(fn)
    async def wrapper(message: Message, *args, **kwargs):
        try:
            return await fn(message, *args, **kwargs)
        except AppError as e:
            await message.answer(e.user_message)
        except Exception as e:
            log.exception("handler %s failed", fn.__name__)
            await alerts.notify_admin(message.bot, f"bot:{fn.__name__}", e)
            await message.answer("Произошла ошибка. Попробуйте позже.")
    return wrapper


def handle_cb_errors(fn):
    @functools.wraps(fn)
    async def wrapper(cb: CallbackQuery, *args, **kwargs):
        try:
            return await fn(cb, *args, **kwargs)
        except AppError as e:
            await cb.answer(e.user_message, show_alert=True)
        except Exception as e:
            log.exception("callback %s failed", fn.__name__)
            await alerts.notify_admin(cb.bot, f"bot:{fn.__name__}", e)
            await cb.answer("Произошла ошибка. Попробуйте позже.", show_alert=True)
    return wrapper


def app_button(text: str, private: bool, startapp: str | None = None) -> InlineKeyboardMarkup | None:
    s = get_settings()
    if private and s.mini_app_url and not startapp:
        from aiogram.types import WebAppInfo
        btn = InlineKeyboardButton(text=text, web_app=WebAppInfo(url=s.mini_app_url))
    else:
        link = f"https://t.me/{s.bot_username}/{s.miniapp_short_name}"
        if startapp:
            link += f"?startapp={startapp}"
        btn = InlineKeyboardButton(text=text, url=link)
    return InlineKeyboardMarkup(inline_keyboard=[[btn]])


def args_of(message: Message) -> str:
    parts = (message.text or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


async def try_delete(message: Message) -> None:
    """Deleting other people's messages needs the bot to be a group admin with 'Delete messages'."""
    try:
        await message.delete()
    except Exception:
        pass


async def kick_delivery(session_factory, bot) -> None:
    """Deliver fresh notifications right away instead of waiting for the next cron tick (delivery only)."""
    from app.scheduler.deadline_scheduler import deliver_pending
    from app.services.telegram_service import TelegramSender
    s = get_settings()
    try:
        await deliver_pending(session_factory, TelegramSender(bot), s.bot_username, s.miniapp_short_name,
                              default_tz=s.default_timezone)
    except Exception as e:
        log.exception("immediate delivery failed (cron will retry)")
        await alerts.notify_admin(bot, "kick_delivery", e)
