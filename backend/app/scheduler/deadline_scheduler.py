"""Deadline scheduler. All state lives in the DB, so it survives restarts.
`run_once` is safe to call from several workers: each notification is claimed with
SELECT ... FOR UPDATE SKIP LOCKED and the UNIQUE constraint prevents duplicate rows."""
import asyncio
import logging
from datetime import datetime, timedelta
from sqlalchemy import select
from app.core.timeutils import utcnow
from app.database.models import Group, Notification, Task, User
from app.services.task_service import TaskService
from app.services.telegram_service import (PermanentSendError, Sender, TemporarySendError, deep_link,
                                           format_group_overdue, format_notification)

log = logging.getLogger(__name__)
MAX_RETRIES = 5
BATCH_LIMIT = 200


def backoff(retry_count: int) -> timedelta:
    return timedelta(seconds=min(30 * 2 ** retry_count, 1800))


async def _process_next(session, sender: Sender, bot_username: str, short_name: str, now: datetime) -> bool:
    n = (await session.execute(
        select(Notification).where(Notification.status == "PENDING", Notification.scheduled_at <= now)
        .order_by(Notification.scheduled_at).limit(1).with_for_update(skip_locked=True))).scalar_one_or_none()
    if n is None:
        return False
    task = await session.get(Task, n.task_id)
    user = await session.get(User, n.user_id)
    if task is None or user is None or task.status in ("DONE", "CANCELLED") or \
            (n.notification_type != "DEADLINE_EXPIRED" and task.deadline is not None and task.deadline <= now) or \
            (n.notification_type == "TASK_ASSIGNED" and task.assignee_id != n.user_id):
        await session.delete(n)  # stale: task finished/cancelled/reassigned or reminder came too late
        await session.commit()
        return True
    group = await session.get(Group, task.group_id)
    link = deep_link(bot_username, short_name, task.id)
    final = False
    try:
        await sender.send(user.telegram_id, format_notification(n.notification_type, task, group.timezone), link)
        n.status, n.sent_at, n.last_error, final = "SENT", now, None, True
    except PermanentSendError as e:
        n.status, n.last_error, final = "FAILED", str(e)[:500], True  # no infinite retry loop
        log.warning("notification %s failed permanently: %s", n.id, e)
    except TemporarySendError as e:
        n.retry_count += 1
        n.last_error = str(e)[:500]
        if n.retry_count >= MAX_RETRIES:
            n.status, final = "FAILED", True
        else:
            n.scheduled_at = now + backoff(n.retry_count)
    if final and n.notification_type == "DEADLINE_EXPIRED":
        try:
            await sender.send(group.telegram_chat_id, format_group_overdue(task, user), link)
        except (PermanentSendError, TemporarySendError) as e:
            log.warning("group overdue message for task %s not sent: %s", task.id, e)
    await session.commit()
    return True


async def run_once(session_factory, sender: Sender, bot_username: str, short_name: str = "app",
                   now: datetime | None = None) -> dict:
    now = now or utcnow()
    async with session_factory() as s:
        overdue = await TaskService.mark_overdue(s, now)
        await s.commit()
    processed = 0
    while processed < BATCH_LIMIT:
        async with session_factory() as s:
            if not await _process_next(s, sender, bot_username, short_name, now):
                break
        processed += 1
    return {"overdue": len(overdue), "processed": processed}


async def run_forever(session_factory, sender: Sender, bot_username: str, short_name: str = "app",
                      interval: int = 30) -> None:
    while True:
        try:
            await run_once(session_factory, sender, bot_username, short_name)
        except Exception:  # keep the loop alive on DB/network hiccups
            log.exception("scheduler tick failed")
        await asyncio.sleep(interval)
