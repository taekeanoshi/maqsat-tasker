import asyncio
import logging
from typing import Protocol
from aiogram import Bot
from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest, TelegramForbiddenError,
                                TelegramNetworkError, TelegramRetryAfter)
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from app.core.timeutils import fmt_long
from app.database.models import Task, User

log = logging.getLogger(__name__)


class PermanentSendError(Exception):
    """Forbidden / chat not found / bad request: retrying will not help."""


class TemporarySendError(Exception):
    """Network / rate limit / server error: retry with backoff."""


class Sender(Protocol):
    async def send(self, chat_id: int, text: str, link: str | None = None, html: bool = False) -> int | None: ...

    async def delete(self, chat_id: int, message_id: int) -> bool: ...


class TelegramSender:
    def __init__(self, bot: Bot):
        self.bot = bot

    async def send(self, chat_id: int, text: str, link: str | None = None, html: bool = False) -> int | None:
        markup = None
        if link:
            markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📋 Открыть задачу", url=link)]])
        try:
            msg = await self.bot.send_message(chat_id, text, reply_markup=markup,
                                              parse_mode="HTML" if html else None)
            return msg.message_id
        except TelegramForbiddenError as e:
            raise PermanentSendError(str(e)) from e
        except TelegramRetryAfter as e:
            raise TemporarySendError(f"rate limited, retry after {e.retry_after}s") from e
        except TelegramBadRequest as e:
            raise PermanentSendError(str(e)) from e
        except (TelegramNetworkError, asyncio.TimeoutError) as e:
            raise TemporarySendError(str(e)) from e
        except TelegramAPIError as e:  # 5xx and other API errors
            raise TemporarySendError(str(e)) from e

    async def delete(self, chat_id: int, message_id: int) -> bool:
        """True when the message is gone (deleted now, already deleted or no longer deletable)."""
        try:
            await self.bot.delete_message(chat_id, message_id)
            return True
        except (TelegramBadRequest, TelegramForbiddenError):
            return True
        except (TelegramAPIError, asyncio.TimeoutError):
            return False


def deep_link(bot_username: str, short_name: str, task_id) -> str:
    return f"https://t.me/{bot_username}/{short_name}?startapp=task_{task_id}"


def display_name(u: User | None) -> str:
    if u is None:
        return "—"
    return f"@{u.username}" if u.username else (u.first_name or str(u.telegram_id))


def format_notification(ntype: str, task: Task, tz: str) -> str:
    dl = fmt_long(task.deadline, tz)
    if ntype == "TASK_ASSIGNED":
        return f"📌 Вам назначена задача\n\n{task.title}\n\nДедлайн:\n{dl}"
    if ntype == "DEADLINE_24H":
        return f"⏰ До дедлайна осталось 24 часа\n\n{task.title}\n\nДедлайн:\n{dl}"
    if ntype == "DEADLINE_3H":
        return f"⚠️ До дедлайна осталось 3 часа\n\n{task.title}\n\nДедлайн:\n{dl}"
    if ntype == "DEADLINE_30M":
        return f"🚨 До дедлайна осталось 30 минут\n\n{task.title}\n\nДедлайн:\n{dl}"
    return f"🔴 Дедлайн пропущен\n\n{task.title}\n\nДедлайн:\n{dl}"


def format_group_overdue(task: Task, assignee: User | None) -> str:
    return f"🔴 Задача просрочена\n\n{task.title}\nОтветственный: {display_name(assignee)}"
