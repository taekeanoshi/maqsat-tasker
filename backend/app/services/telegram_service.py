import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Protocol
from urllib.parse import urlencode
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


GCAL_BUTTON = "📅 В Google Calendar"


class Sender(Protocol):
    async def send(self, chat_id: int, text: str, link: str | None = None, html: bool = False,
                   buttons: list[tuple[str, str]] | None = None) -> int | None: ...

    async def delete(self, chat_id: int, message_id: int) -> bool: ...

    async def delete_many(self, chat_id: int, message_ids: list[int]) -> bool: ...


class TelegramSender:
    def __init__(self, bot: Bot):
        self.bot = bot

    async def send(self, chat_id: int, text: str, link: str | None = None, html: bool = False,
                   buttons: list[tuple[str, str]] | None = None) -> int | None:
        rows = [[InlineKeyboardButton(text="📋 Открыть задачу", url=link)]] if link else []
        # (text, "https://...") -> link button, (text, "prefix:...") -> callback button
        rows += [[InlineKeyboardButton(text=t, url=v) if v.startswith("http") else
                  InlineKeyboardButton(text=t, callback_data=v)] for t, v in (buttons or [])]
        markup = InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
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


    async def delete_many(self, chat_id: int, message_ids: list[int]) -> bool:
        """Batch delete (<=100). Messages Telegram cannot delete are skipped by Telegram itself."""
        try:
            await self.bot.delete_messages(chat_id, message_ids)
            return True
        except TelegramBadRequest:
            for mid in message_ids:  # one bad id fails the batch: fall back to one by one
                if not await self.delete(chat_id, mid):
                    return False
            return True
        except (TelegramAPIError, asyncio.TimeoutError):
            return False


def _gcal_ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


RRULE = {"DAILY": "FREQ=DAILY", "WEEKDAYS": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "WEEKLY": "FREQ=WEEKLY",
         "MONTHLY": "FREQ=MONTHLY", "YEARLY": "FREQ=YEARLY"}


def gcal_link(title: str, start: datetime, end: datetime | None = None, details: str = "",
              repeat: str = "NONE") -> str:
    """Google Calendar 'new event' template: opens the app/site with fields filled, the user only taps Save."""
    end = end or start + timedelta(minutes=30)
    q = {"action": "TEMPLATE", "text": title[:200], "dates": f"{_gcal_ts(start)}/{_gcal_ts(end)}"}
    if details:
        q["details"] = details[:1000]
    if repeat in RRULE:
        q["recur"] = f"RRULE:{RRULE[repeat]}"
    return "https://calendar.google.com/calendar/render?" + urlencode(q)


def task_gcal_link(task: Task, link: str | None = None) -> str | None:
    """Event that ends at the deadline (30-minute slot before it)."""
    if task.deadline is None:
        return None
    details = "Задача из Maqsat Tasker" + (f"\n{link}" if link else "")
    return gcal_link(f"⏰ {task.title}", task.deadline - timedelta(minutes=30), task.deadline, details)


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
