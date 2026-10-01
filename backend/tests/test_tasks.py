from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select
from app.core.errors import (DeadlineInPast, Forbidden, NotMember, TaskAlreadyDone, TaskCancelled,
                             TaskNotFound, UserNotRegistered)
from app.database.models import Notification
from app.services.task_service import TaskService

NOW = datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc)
DL = NOW + timedelta(days=2)


async def mk(session, w, assignee="bob", deadline=DL):
    t = await TaskService.create_task(session, w["g1"].id, w["alice"], w[assignee].id, "Presentation", deadline, now=NOW)
    await session.commit()
    return t


async def notif_types(session, task):
    return sorted((await session.execute(select(Notification.notification_type).where(
        Notification.task_id == task.id))).scalars())


async def test_create_task_and_notifications(session, world):
    t = await mk(session, world)
    assert t.status == "TODO" and t.assignee_id == world["bob"].id
    assert await notif_types(session, t) == ["DEADLINE_24H", "DEADLINE_30M", "DEADLINE_3H",
                                             "DEADLINE_EXPIRED", "TASK_ASSIGNED"]


async def test_deadline_in_past_rejected(session, world):
    with pytest.raises(DeadlineInPast):
        await TaskService.create_task(session, world["g1"].id, world["alice"], world["bob"].id, "x",
                                      NOW - timedelta(hours=1), now=NOW)


async def test_assignee_must_be_group_member(session, world):
    with pytest.raises(UserNotRegistered):
        await TaskService.create_task(session, world["g1"].id, world["alice"], world["carol"].id, "x", DL, now=NOW)


async def test_creator_must_be_member(session, world):
    with pytest.raises(NotMember):
        await TaskService.create_task(session, world["g1"].id, world["carol"], world["bob"].id, "x", DL, now=NOW)


async def test_notification_deduplication(session, world):
    t = await mk(session, world)
    from app.services.notification_service import NotificationService
    again = await NotificationService.schedule_for_task(session, t, NOW)
    assert again == [] and len(await notif_types(session, t)) == 5


async def test_complete_cancels_future_notifications(session, world):
    t = await mk(session, world)
    done = await TaskService.complete(session, t.id, world["bob"], now=NOW)
    await session.commit()
    assert done.status == "DONE" and done.completed_at == NOW
    assert await notif_types(session, t) == []


async def test_complete_twice_and_cancelled(session, world):
    t = await mk(session, world)
    await TaskService.complete(session, t.id, world["bob"], now=NOW)
    with pytest.raises(TaskAlreadyDone):
        await TaskService.complete(session, t.id, world["bob"], now=NOW)
    t2 = await mk(session, world)
    await TaskService.cancel(session, t2.id, world["alice"])
    with pytest.raises(TaskCancelled):
        await TaskService.complete(session, t2.id, world["bob"], now=NOW)


async def test_permissions_member_cannot_cancel_or_reassign(session, world):
    t = await mk(session, world, assignee="alice")  # created by alice, assigned to alice
    with pytest.raises(Forbidden):
        await TaskService.cancel(session, t.id, world["bob"])
    with pytest.raises(Forbidden):
        await TaskService.assign(session, t.id, world["bob"], world["bob"].id)
    with pytest.raises(Forbidden):
        await TaskService.complete(session, t.id, world["bob"], now=NOW)  # not assignee, not manager


async def test_assign_moves_notifications_to_new_assignee(session, world):
    t = await mk(session, world, assignee="alice")
    await TaskService.assign(session, t.id, world["alice"], world["bob"].id, now=NOW)
    await session.commit()
    rows = (await session.execute(select(Notification.user_id).where(Notification.task_id == t.id))).scalars().all()
    assert set(rows) == {world["bob"].id}


async def test_group_isolation_and_idor(session, world):
    t = await mk(session, world)
    for call in (TaskService.get_task, TaskService.cancel):
        with pytest.raises(TaskNotFound):  # carol is not in G1: same error as a non-existent id
            await call(session, t.id, world["carol"])
    with pytest.raises(TaskNotFound):
        await TaskService.complete(session, t.id, world["carol"], now=NOW)
    with pytest.raises(TaskNotFound):
        await TaskService.get_task(session, __import__("uuid").uuid4(), world["alice"])
    assert await TaskService.list_user_tasks(session, world["carol"]) == []


async def test_resolve_ref_scoped_to_user_groups(session, world):
    t = await mk(session, world)
    ref = str(t.id).replace("-", "")[:8]
    assert await TaskService.resolve_ref(session, "#" + ref, world["bob"]) == t.id
    with pytest.raises(TaskNotFound):
        await TaskService.resolve_ref(session, ref, world["carol"])


async def test_set_deadline_reschedules_and_reopens(session, world):
    t = await mk(session, world)
    t.status = "OVERDUE"
    new = NOW + timedelta(days=5)
    await TaskService.set_deadline(session, t.id, world["alice"], new, now=NOW)
    assert t.status == "TODO" and t.deadline == new
    exp = (await session.execute(select(Notification).where(
        Notification.task_id == t.id, Notification.notification_type == "DEADLINE_EXPIRED"))).scalar_one()
    assert exp.scheduled_at == new
