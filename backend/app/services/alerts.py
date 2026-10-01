"""Failure alerts to the owner's Telegram (ADMIN_CHAT_ID). Never includes secrets or URLs."""
import html
import logging
import re
import time
from app.core.config import get_settings

log = logging.getLogger(__name__)
THROTTLE_SECONDS = 600
_last_sent: dict[str, float] = {}


def sanitize(text: str) -> str:
    text = re.sub(r"[\w+.-]+://\S+", "<url>", text)                       # connection strings / urls
    text = re.sub(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b", "<token>", text)      # bot tokens
    text = re.sub(r"(password|secret|token|key)=\S+", r"\1=<hidden>", text, flags=re.I)
    return text[:300]


async def notify_admin(bot, where: str, exc: BaseException | None = None, text: str | None = None) -> bool:
    chat = get_settings().admin_chat_id.strip()
    if not chat or bot is None:
        return False
    kind = type(exc).__name__ if exc else "notice"
    key = f"{where}:{kind}:{(text or '')[:40]}"
    now = time.monotonic()
    if key in _last_sent and now - _last_sent[key] < THROTTLE_SECONDS:
        return False
    _last_sent[key] = now
    details = sanitize(text if text is not None else str(exc or ""))
    body = (f"🚨 <b>Maqsat Tasker</b>\nГде: <code>{html.escape(where)}</code>\n"
            f"Что: <code>{html.escape(kind)}</code>\n{html.escape(details)}")
    try:
        await bot.send_message(int(chat), body, parse_mode="HTML")
        return True
    except Exception as e:  # alerts must never break the app
        log.warning("admin alert not delivered: %s", type(e).__name__)
        return False
