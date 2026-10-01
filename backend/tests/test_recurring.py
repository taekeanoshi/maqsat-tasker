from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select
from app.core.errors import Forbidden, TaskNotFound
from app.database.models import GroupMember, RecurringTask, Task
from app.services.recurring_service import RecurringService, next_after

TZ = "Asia/Almaty"


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_next_after_keeps_local_time_and_clamps_month_end():
    base = utc(2026, 1, 31, 13, 0)  # 18:00 Almaty
    assert next_after(base, "DAILY", None, TZ) == utc(2026, 2, 1, 13, 0)
    assert next_after(base, "WEEKLY", None, TZ) == utc(2026, 2, 7, 13, 0)
    feb = next_after(base, "MONTHLY", 31, TZ)
    assert feb == utc(2026, 2, 28, 13, 0)
    assert next_after(feb, "MONTHLY", 31, TZ) == utc(2026, 3, 31, 13, 0)  # back to the 31st
    assert next_after(utc(2026, 12, 15, 13, 0), "MONTHLY", 15, TZ) == utc(2027, 1, 15, 13, 0)


async def rule(session, w, next_deadline, **kw):
    r = RecurringTask(group_id=w["g1"].id, creator_id=w["alice"].id, assignee_id=w["bob"].id, title="Отчёт",
                      priority="MEDIUM", frequency=kw.get("frequency", "DAILY"), month_day=None, lead_hours=24,
                      next_deadline_at=next_deadline, active=True)
    session.add(r)
    await session.commit()
    return r


async def test_spawn_creates_once_and_advances(session, world):
    now = utc(2026, 10, 1, 9, 0)
    r = await rule(session, world, now + timedelta(hours=10))
    assert await RecurringService.spawn_due(session, now) == 1
    assert await RecurringService.spawn_due(session, now) == 0  # no duplicates
    await session.commit()
    tasks = (await session.execute(select(Task))).scalars().all()
    assert len(tasks) == 1 and tasks[0].deadline == now + timedelta(hours=10)
    assert r.next_deadline_at == now + timedelta(hours=34)


async def test_not_due_yet(session, world):
    now = utc(2026, 10, 1, 9, 0)
    await rule(session, world, now + timedelta(hours=30))
    assert await RecurringService.spawn_due(session, now) == 0


async def test_outage_skips_missed_occurrences(session, world):
    now = utc(2026, 10, 10, 9, 0)
    r = await rule(session, world, utc(2026, 10, 5, 13, 0))  # 5 days missed
    assert await RecurringService.spawn_due(session, now) == 1
    t = (await session.execute(select(Task))).scalar_one()
    assert t.deadline > now and t.deadline - now <= timedelta(hours=24) and r.next_deadline_at > t.deadline


async def test_rule_disabled_when_assignee_left(session, world):
    now = utc(2026, 10, 1, 9, 0)
    r = await rule(session, world, now + timedelta(hours=5))
    m = (await session.execute(select(GroupMember).where(GroupMember.user_id == world["bob"].id))).scalar_one()
    await session.delete(m)
    await session.commit()
    assert await RecurringService.spawn_due(session, now) == 0
    assert r.active is False


async def test_stop_permissions(session, world):
    r = await rule(session, world, utc(2026, 10, 2, 13, 0))
    with pytest.raises(TaskNotFound):
        await RecurringService.stop(session, r.id, world["carol"])  # other group
    with pytest.raises(Forbidden):
        await RecurringService.stop(session, r.id, world["bob"])    # not creator, not admin
    await RecurringService.stop(session, r.id, world["alice"])
    assert r.active is False and await RecurringService.list_for_group(session, world["g1"].id) == []
