"""/clear for groups: deletes the messages the bot sent earlier. Telegram gives no chat history, so every group
message the bot sends is journaled (see JournalMiddleware) and deleted from that journal."""
import logging
from datetime import datetime, timedelta
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.types import Message
from sqlalchemy import delete, func, select
from app.database.models import BotMessage

log = logging.getLogger(__name__)
CHUNK = 100          # deleteMessages accepts up to 100 ids
MAX_PER_RUN = 500    # keeps one /clear inside the serverless time limit
KEEP_DAYS = 30


class JournalMiddleware(BaseRequestMiddleware):
    """Records every message the bot sends into a group; never allowed to break sending."""

    def __init__(self, session_factory):
        self.session_factory = session_factory

    async def __call__(self, make_request, bot, method):
        result = await make_request(bot, method)
        if isinstance(result, Message) and result.chat.id < 0:
            try:
                async with self.session_factory() as s:
                    await s.merge(BotMessage(chat_id=result.chat.id, message_id=result.message_id))
                    await s.commit()
            except Exception:
                log.warning("bot message journal write failed", exc_info=True)
        return result


async def count(session, chat_id: int) -> int:
    return (await session.execute(select(func.count()).select_from(BotMessage)
                                  .where(BotMessage.chat_id == chat_id))).scalar_one()


async def clear_chat(session_factory, sender, chat_id: int, max_total: int = MAX_PER_RUN) -> tuple[int, int]:
    """Deletes journaled messages in batches. Returns (processed, left)."""
    processed = 0
    while processed < max_total:
        async with session_factory() as s:
            ids = [m for (m,) in (await s.execute(
                select(BotMessage.message_id).where(BotMessage.chat_id == chat_id)
                .order_by(BotMessage.message_id).limit(min(CHUNK, max_total - processed)))).all()]
            if not ids:
                break
            if not await sender.delete_many(chat_id, ids):
                break  # temporary Telegram failure: keep the rows, the admin can repeat the command
            await s.execute(delete(BotMessage).where(BotMessage.chat_id == chat_id,
                                                      BotMessage.message_id.in_(ids)))
            await s.commit()
            processed += len(ids)
    async with session_factory() as s:
        return processed, await count(s, chat_id)


async def purge_old(session, now: datetime) -> None:
    await session.execute(delete(BotMessage).where(BotMessage.created_at < now - timedelta(days=KEEP_DAYS)))
