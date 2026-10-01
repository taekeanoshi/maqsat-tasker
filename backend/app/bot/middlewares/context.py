import logging
from typing import Any, Awaitable, Callable
from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from app.core.config import get_settings
from app.database.models import GroupMember
from app.services.group_service import GroupService

log = logging.getLogger(__name__)


class ContextMiddleware(BaseMiddleware):
    """Per message: DB session, user / group / membership registration, commit on success."""

    def __init__(self, session_factory):
        self.session_factory = session_factory

    @staticmethod
    async def _role(event: Message, telegram_id: int) -> str | None:
        try:
            cm = await event.bot.get_chat_member(event.chat.id, telegram_id)
            return {"creator": "OWNER", "administrator": "ADMIN"}.get(cm.status, "MEMBER")
        except Exception:
            return None

    async def __call__(self, handler: Callable[[Message, dict], Awaitable[Any]], event: Message, data: dict) -> Any:
        if event.from_user is None or event.from_user.is_bot:
            return None
        async with self.session_factory() as session:
            fu = event.from_user
            user = await GroupService.upsert_user(session, fu.id, fu.username, fu.first_name, fu.last_name)
            group = member = None
            if event.chat.type in ("group", "supergroup"):
                group = await GroupService.get_or_create_group(session, event.chat.id, event.chat.title,
                                                               get_settings().default_timezone)
                member = (await session.execute(select(GroupMember).where(
                    GroupMember.group_id == group.id, GroupMember.user_id == user.id))).scalar_one_or_none()
                # Ask Telegram for the role only for new members and commands (not for every chat message).
                if member is None or (event.text or "").startswith("/"):
                    role = await self._role(event, fu.id)
                    if member is None:
                        member = await GroupService.ensure_member(session, group, user, role or "MEMBER")
                    elif role and member.role != role:
                        member.role = role
                rm = event.reply_to_message
                if rm and rm.from_user and not rm.from_user.is_bot:
                    ru = await GroupService.upsert_user(session, rm.from_user.id, rm.from_user.username,
                                                        rm.from_user.first_name, rm.from_user.last_name)
                    await GroupService.ensure_member(session, group, ru)
            data.update(session=session, user=user, group=group, member=member)
            result = await handler(event, data)
            await session.commit()
            return result


class CallbackContextMiddleware(BaseMiddleware):
    """Per button press: DB session + the pressing user (identity comes from Telegram, never from button data)."""

    def __init__(self, session_factory):
        self.session_factory = session_factory

    async def __call__(self, handler, event: CallbackQuery, data: dict) -> Any:
        if event.from_user is None:
            return None
        async with self.session_factory() as session:
            fu = event.from_user
            user = await GroupService.upsert_user(session, fu.id, fu.username, fu.first_name, fu.last_name)
            data.update(session=session, user=user)
            result = await handler(event, data)
            await session.commit()
            return result
