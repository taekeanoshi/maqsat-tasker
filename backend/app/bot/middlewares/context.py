import logging
from typing import Any, Awaitable, Callable
from aiogram import BaseMiddleware
from aiogram.types import Message
from app.core.config import get_settings
from app.services.group_service import GroupService

log = logging.getLogger(__name__)


class ContextMiddleware(BaseMiddleware):
    """Opens a DB session per message, registers user / group / membership, commits on success."""

    def __init__(self, session_factory):
        self.session_factory = session_factory

    async def __call__(self, handler: Callable[[Message, dict], Awaitable[Any]], event: Message, data: dict) -> Any:
        if event.from_user is None or event.from_user.is_bot:
            return None
        s = get_settings()
        async with self.session_factory() as session:
            fu = event.from_user
            user = await GroupService.upsert_user(session, fu.id, fu.username, fu.first_name, fu.last_name)
            group = None
            member = None
            if event.chat.type in ("group", "supergroup"):
                group = await GroupService.get_or_create_group(session, event.chat.id, event.chat.title,
                                                               s.default_timezone)
                role = "MEMBER"
                try:
                    cm = await event.bot.get_chat_member(event.chat.id, fu.id)
                    role = {"creator": "OWNER", "administrator": "ADMIN"}.get(cm.status, "MEMBER")
                except Exception:
                    pass
                member = await GroupService.ensure_member(session, group, user, role)
                # remember the author of a replied-to message too (needed for reply-assign)
                rm = event.reply_to_message
                if rm and rm.from_user and not rm.from_user.is_bot:
                    ru = await GroupService.upsert_user(session, rm.from_user.id, rm.from_user.username,
                                                        rm.from_user.first_name, rm.from_user.last_name)
                    await GroupService.ensure_member(session, group, ru)
            data.update(session=session, user=user, group=group, member=member)
            result = await handler(event, data)
            await session.commit()
            return result
