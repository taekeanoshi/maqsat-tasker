from aiogram import Bot
from aiogram.methods import DeleteMessages, GetChatMember
from aiogram.types import ChatMemberMember, ChatMemberOwner, User as TgUser
from sqlalchemy import select
from app.database.models import BotMessage, ScheduledDeletion
from app.services import clear_service
from app.services.clear_service import JournalMiddleware
from tests.test_bot_wizard_flow import FakeTelegram, GROUP, cb, feed, make_dp, msg


class AdminTelegram(FakeTelegram):
    """uid 1 is the group owner, everybody else is a plain member."""

    async def make_request(self, bot, method, timeout=None):
        if isinstance(method, GetChatMember):
            u = TgUser(id=method.user_id, is_bot=False, first_name="U")
            return ChatMemberOwner(user=u, is_anonymous=False) if method.user_id == 1 else ChatMemberMember(user=u)
        return await super().make_request(bot, method, timeout)


async def test_journal_records_group_messages_only(session_factory):
    tg = AdminTelegram()
    bot = Bot("123456:TEST_TOKEN", session=tg)
    bot.session.middleware(JournalMiddleware(session_factory))
    await bot.send_message(GROUP, "в группу")
    await bot.send_message(777, "в личку")
    async with session_factory() as s:
        rows = (await s.execute(select(BotMessage))).scalars().all()
    assert [(r.chat_id) for r in rows] == [GROUP]


async def test_clear_flow_admin_confirms(session_factory, world):
    tg = AdminTelegram()
    bot = Bot("123456:TEST_TOKEN", session=tg)
    bot.session.middleware(JournalMiddleware(session_factory))
    dp = make_dp(session_factory)
    async with session_factory() as s:
        s.add_all([BotMessage(chat_id=GROUP, message_id=i) for i in (10, 11, 12)])
        s.add(BotMessage(chat_id=-999, message_id=5))
        await s.commit()
    await feed(dp, bot, msg(1, "/clear", 1))
    assert any("3 шт." in t for t in tg.texts(__import__("aiogram").methods.SendMessage))
    await feed(dp, bot, cb(1, "clr:go", 501, 2))
    deletes = [c for c in tg.calls if isinstance(c, DeleteMessages)]
    assert deletes and {10, 11, 12} <= set(deletes[0].message_ids)
    async with session_factory() as s:
        left = (await s.execute(select(BotMessage.chat_id, BotMessage.message_id)
                                .where(BotMessage.chat_id == GROUP))).all()
        other = (await s.execute(select(BotMessage).where(BotMessage.chat_id == -999))).scalars().all()
        sched = (await s.execute(select(ScheduledDeletion))).scalars().all()
    assert all(m >= 500 for _, m in left)  # only fresh messages sent after the clear remain
    assert len(other) == 1 and sched  # other chats untouched, the result message is scheduled for deletion


async def test_clear_forbidden_for_member(session_factory, world):
    tg = AdminTelegram()
    bot = Bot("123456:TEST_TOKEN", session=tg)
    dp = make_dp(session_factory)
    await feed(dp, bot, msg(2, "/clear", 1))
    assert not any(isinstance(c, DeleteMessages) for c in tg.calls)
    await feed(dp, bot, cb(2, "clr:go", 501, 2))  # a member cannot press the button either
    assert not any(isinstance(c, DeleteMessages) for c in tg.calls)


async def test_clear_chat_chunks(session_factory):
    from tests.conftest import FakeSender
    async with session_factory() as s:
        s.add_all([BotMessage(chat_id=GROUP, message_id=i) for i in range(1, 251)])
        await s.commit()
    sender = FakeSender()
    done, left = await clear_service.clear_chat(session_factory, sender, GROUP, max_total=200)
    assert (done, left) == (200, 50) and len(sender.deleted) == 200
