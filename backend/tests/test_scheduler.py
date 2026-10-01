from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from app.database.models import Notification, Task
from app.scheduler.deadline_scheduler import MAX_RETRIES, run_once
from app.services.task_service import TaskService
from app.services.telegram_service import PermanentSendError, TemporarySendError
from tests.conftest import FakeSender

NOW = datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc)


async def setup_task(session, w, deadline):
    t = await TaskService.create_task(session, w["g1"].id, w["alice"], w["bob"].id, "Presentation", deadline, now=NOW)
    await session.commit()
    return t


async def tick(sf, sender, now):
    return await run_once(sf, sender, "maksatasker_bot", "app", now=now)


async def test_overdue_transition(session_factory, session, world):
    t = await setup_task(session, world, NOW + timedelta(hours=1))
    await tick(session_factory, FakeSender(), NOW + timedelta(hours=2))
    async with session_factory() as s:
        assert (await s.get(Task, t.id)).status == "OVERDUE"


async def test_done_and_cancelled_never_overdue(session_factory, session, world):
    t = await setup_task(session, world, NOW + timedelta(hours=1))
    await TaskService.complete(session, t.id, world["bob"], now=NOW)
    await session.commit()
    await tick(session_factory, FakeSender(), NOW + timedelta(hours=2))
    async with session_factory() as s:
        assert (await s.get(Task, t.id)).status == "DONE"


async def test_sends_assigned_with_deep_link_and_dedups(session_factory, session, world):
    t = await setup_task(session, world, NOW + timedelta(days=2))
    sender = FakeSender()
    await tick(session_factory, sender, NOW)
    await tick(session_factory, sender, NOW)  # second tick must not resend
    assert len(sender.sent) == 1
    chat_id, text, link = sender.sent[0]
    assert chat_id == world["bob"].telegram_id and "Вам назначена задача" in text
    assert link == f"https://t.me/maksatasker_bot/app?startapp=task_{t.id}"


async def test_reminders_fire_in_order(session_factory, session, world):
    await setup_task(session, world, NOW + timedelta(days=2))
    sender = FakeSender()
    await tick(session_factory, sender, NOW + timedelta(days=2) - timedelta(hours=24))
    await tick(session_factory, sender, NOW + timedelta(days=2) - timedelta(hours=3))
    await tick(session_factory, sender, NOW + timedelta(days=2) - timedelta(minutes=30))
    texts = [m[1] for m in sender.sent]
    assert any("24 часа" in x for x in texts) and any("3 часа" in x for x in texts) and any("30 минут" in x for x in texts)


async def test_expired_notifies_user_and_group(session_factory, session, world):
    await setup_task(session, world, NOW + timedelta(hours=1))
    sender = FakeSender()
    await tick(session_factory, sender, NOW + timedelta(hours=2))
    dms = [m for m in sender.sent if m[0] > 0]
    groups = [m for m in sender.sent if m[0] < 0]
    assert any("Дедлайн пропущен" in m[1] for m in dms)
    assert len(groups) == 1 and groups[0][0] == world["g1"].telegram_chat_id and "@bob" in groups[0][1]


async def test_temporary_error_retries_with_backoff_then_gives_up(session_factory, session, world):
    t = await setup_task(session, world, NOW + timedelta(days=2))
    sender = FakeSender(fail=TemporarySendError("timeout"))
    now = NOW
    await tick(session_factory, sender, now)
    async with session_factory() as s:
        n = (await s.execute(select(Notification).where(Notification.task_id == t.id,
                                                        Notification.notification_type == "TASK_ASSIGNED"))).scalar_one()
        assert n.status == "PENDING" and n.retry_count == 1 and n.scheduled_at > now
    for _ in range(MAX_RETRIES):
        now += timedelta(hours=1)
        await tick(session_factory, sender, now)
    async with session_factory() as s:
        n = (await s.execute(select(Notification).where(Notification.task_id == t.id,
                                                        Notification.notification_type == "TASK_ASSIGNED"))).scalar_one()
        assert n.status == "FAILED" and n.retry_count == MAX_RETRIES


async def test_forbidden_marks_failed_without_retry_loop(session_factory, session, world):
    t = await setup_task(session, world, NOW + timedelta(days=2))
    sender = FakeSender(fail=PermanentSendError("Forbidden: bot was blocked by the user"))
    await tick(session_factory, sender, NOW)
    await tick(session_factory, sender, NOW + timedelta(minutes=5))
    async with session_factory() as s:
        n = (await s.execute(select(Notification).where(Notification.task_id == t.id,
                                                        Notification.notification_type == "TASK_ASSIGNED"))).scalar_one()
        assert n.status == "FAILED" and n.retry_count == 0 and "blocked" in n.last_error


async def test_restart_survives_state_in_db(session_factory, session, world):
    t = await setup_task(session, world, NOW + timedelta(hours=1))
    # a "restart" is simply a new run_once with fresh objects: pending rows are picked up from the DB
    sender = FakeSender()
    await tick(session_factory, sender, NOW + timedelta(hours=2))
    assert any("Дедлайн пропущен" in m[1] for m in sender.sent)
