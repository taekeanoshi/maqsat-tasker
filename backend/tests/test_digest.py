from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy import select
from app.database.models import ScheduledDeletion, Task
from app.services.digest_service import DUA_AR, run_deletions, send_due_digests
from app.services.telegram_service import TemporarySendError
from tests.conftest import FakeSender

TZ = ZoneInfo("Asia/Almaty")


def friday() -> date:
    d = date(2026, 10, 1)
    while d.weekday() != 4:
        d += timedelta(days=1)
    return d


def at(day: date, h: int, m: int = 0) -> datetime:
    return datetime.combine(day, time(h, m), TZ).astimezone(timezone.utc)


async def add_task(session, w, deadline, assignee="bob", status="TODO", **kw):
    t = Task(group_id=w["g1"].id, creator_id=w["alice"].id, assignee_id=w[assignee].id, title=kw.get("title", "Отчёт"),
             status=status, priority="MEDIUM", deadline=deadline, completed_at=kw.get("completed_at"))
    session.add(t)
    await session.commit()
    return t


async def test_group_morning_digest_with_dua_and_cleanup_at_noon(session_factory, session, world):
    day = date(2026, 10, 5)
    world["g1"].digest_enabled = True
    await add_task(session, world, at(day, 15), title="Сделать презентацию")
    sender = FakeSender()
    await send_due_digests(session_factory, sender, at(day, 7, 5))
    group_msgs = [m for m in sender.sent if m[0] == world["g1"].telegram_chat_id]
    assert len(group_msgs) == 1
    text = group_msgs[0][1]
    assert "Доброе утро" in text and "Сделать презентацию" in text and DUA_AR[:20] in text
    assert "<blockquote>" in text and "Хорошего" in text
    await send_due_digests(session_factory, sender, at(day, 8, 0))  # second tick: no duplicate
    assert len([m for m in sender.sent if m[0] == world["g1"].telegram_chat_id]) == 1
    row = (await session.execute(select(ScheduledDeletion))).scalar_one()
    assert row.delete_at == at(day, 12, 0)
    assert await run_deletions(session_factory, sender, at(day, 11, 59)) == 0
    assert await run_deletions(session_factory, sender, at(day, 12, 1)) == 1
    assert sender.deleted == [(world["g1"].telegram_chat_id, 1001)]


async def test_personal_digest_only_for_people_with_tasks_today(session_factory, session, world):
    day = date(2026, 10, 5)
    await add_task(session, world, at(day, 15))                 # bob has a task today
    await add_task(session, world, at(day + timedelta(days=3), 15), assignee="alice")  # alice: not today
    sender = FakeSender()
    await send_due_digests(session_factory, sender, at(day, 7, 30))
    chats = [m[0] for m in sender.sent]
    assert world["bob"].telegram_id in chats and world["alice"].telegram_id not in chats
    assert world["g1"].telegram_chat_id not in chats  # group digest is off by default
    assert "Хорошего дня" in next(m[1] for m in sender.sent if m[0] == world["bob"].telegram_id)


async def test_opt_out_and_outside_window(session_factory, session, world):
    day = date(2026, 10, 5)
    await add_task(session, world, at(day, 15))
    sender = FakeSender()
    await send_due_digests(session_factory, sender, at(day, 13, 0))  # after 12:00 -> nothing
    assert sender.sent == []
    world["bob"].digest_dm = False
    await session.commit()
    await send_due_digests(session_factory, sender, at(day, 7, 10))
    assert sender.sent == []


async def test_temporary_error_is_retried(session_factory, session, world):
    day = date(2026, 10, 5)
    await add_task(session, world, at(day, 15))
    await send_due_digests(session_factory, FakeSender(fail=TemporarySendError("timeout")), at(day, 7, 0))
    ok = FakeSender()
    await send_due_digests(session_factory, ok, at(day, 7, 1))
    assert any(m[0] == world["bob"].telegram_id for m in ok.sent)


async def test_weekly_digest_friday_evening(session_factory, session, world):
    fri = friday()
    world["g1"].digest_enabled = True
    await add_task(session, world, at(fri, 10), status="DONE", completed_at=at(fri, 9))
    await add_task(session, world, at(fri + timedelta(days=2), 10))
    sender = FakeSender()
    await send_due_digests(session_factory, sender, at(fri, 18, 10))
    group_text = next(m[1] for m in sender.sent if m[0] == world["g1"].telegram_chat_id)
    assert "Итоги недели" in group_text and "Закрыто: 1" in group_text and "выходных" in group_text
    assert any(m[0] == world["bob"].telegram_id and "Ваша неделя" in m[1] for m in sender.sent)
    row = (await session.execute(select(ScheduledDeletion))).scalar_one()
    assert row.delete_at == at(fri, 19, 10)
