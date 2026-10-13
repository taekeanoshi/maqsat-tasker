import os
os.environ.setdefault("BOT_TOKEN", "123456:TEST_TOKEN")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite://")
os.environ.setdefault("QUIET_HOURS", "")  # tests run at any time of day; quiet hours have their own tests

import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from app.database.models import Base
from app.services.group_service import GroupService


@pytest_asyncio.fixture
async def session_factory():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool,
                                 connect_args={"check_same_thread": False})
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest_asyncio.fixture
async def session(session_factory):
    async with session_factory() as s:
        yield s


@pytest_asyncio.fixture
async def world(session):
    """Two groups: G1 (alice owner, bob member), G2 (carol)."""
    alice = await GroupService.upsert_user(session, 1, "alice", "Alice", None, True)
    bob = await GroupService.upsert_user(session, 2, "bob", "Bob", None, True)
    carol = await GroupService.upsert_user(session, 3, "carol", "Carol", None, True)
    g1 = await GroupService.get_or_create_group(session, -100, "G1", "Asia/Almaty")
    g2 = await GroupService.get_or_create_group(session, -200, "G2", "Asia/Almaty")
    await GroupService.ensure_member(session, g1, alice, "OWNER")
    await GroupService.ensure_member(session, g1, bob)
    await GroupService.ensure_member(session, g2, carol, "OWNER")
    await session.commit()
    return dict(alice=alice, bob=bob, carol=carol, g1=g1, g2=g2)


class FakeSender:
    def __init__(self, fail=None):
        self.sent, self.fail, self.deleted, self.buttons = [], fail, [], []  # fail: exception instance to raise for DMs

    async def send(self, chat_id, text, link=None, html=False, buttons=None):
        if self.fail and chat_id > 0:
            raise self.fail
        self.sent.append((chat_id, text, link))
        self.buttons.append(buttons)
        return 1000 + len(self.sent)

    async def delete(self, chat_id, message_id):
        self.deleted.append((chat_id, message_id))
        return True

    async def delete_many(self, chat_id, message_ids):
        self.deleted.extend((chat_id, m) for m in message_ids)
        return True
