from datetime import datetime, timedelta
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.timeutils import utcnow
from app.database.models import Notification, Task

REMINDERS = (("DEADLINE_24H", timedelta(hours=24)), ("DEADLINE_3H", timedelta(hours=3)),
             ("DEADLINE_30M", timedelta(minutes=30)))


class NotificationService:
    @staticmethod
    async def schedule_for_task(session: AsyncSession, task: Task, now: datetime | None = None) -> list[Notification]:
        """Create missing notifications for the task assignee. Idempotent: the UNIQUE
        (task_id, user_id, notification_type) constraint plus the existence check prevent duplicates."""
        now = now or utcnow()
        if task.assignee_id is None:
            return []
        plan = [("TASK_ASSIGNED", now)]
        if task.deadline is not None:
            for ntype, delta in REMINDERS:
                at = task.deadline - delta
                if at > now:
                    plan.append((ntype, at))
            plan.append(("DEADLINE_EXPIRED", task.deadline))
        existing = set((await session.execute(select(Notification.notification_type).where(
            Notification.task_id == task.id, Notification.user_id == task.assignee_id))).scalars())
        created = []
        for ntype, at in plan:
            if ntype in existing:
                continue
            n = Notification(task_id=task.id, user_id=task.assignee_id, notification_type=ntype,
                             scheduled_at=at, status="PENDING", retry_count=0)
            session.add(n)
            created.append(n)
        await session.flush()
        return created

    @staticmethod
    async def cancel_pending(session: AsyncSession, task_id) -> None:
        await session.execute(delete(Notification).where(Notification.task_id == task_id,
                                                         Notification.status == "PENDING"))

    @staticmethod
    async def reset_deadline_notifications(session: AsyncSession, task_id) -> None:
        """Used when the deadline changes: drop all deadline notifications so they can be rescheduled."""
        await session.execute(delete(Notification).where(
            Notification.task_id == task_id, Notification.notification_type != "TASK_ASSIGNED"))
