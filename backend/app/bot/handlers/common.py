import functools
import logging
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from app.core.config import get_settings
from app.core.errors import AppError

log = logging.getLogger(__name__)
STATUS = {"TODO": "⚪ К выполнению", "IN_PROGRESS": "🟡 В работе", "DONE": "🟢 Выполнено",
          "OVERDUE": "🔴 Просрочено", "CANCELLED": "⚫ Отменено"}


def handle_errors(fn):
    @functools.wraps(fn)
    async def wrapper(message: Message, *args, **kwargs):
        try:
            return await fn(message, *args, **kwargs)
        except AppError as e:
            await message.answer(e.user_message)
        except Exception:
            log.exception("handler %s failed", fn.__name__)
            await message.answer("Произошла ошибка. Попробуйте позже.")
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
