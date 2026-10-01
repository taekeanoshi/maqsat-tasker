from datetime import datetime, timedelta
from sqlalchemy import String, and_, cast, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.errors import (DeadlineInPast, InvalidInput, TaskAlreadyDone, TaskCancelled, TaskNotFound,
                             UserNotRegistered)
from app.core.timeutils import utcnow
from app.database.models import GroupMember, Task, TaskHistory, User
from app.services.notification_service import NotificationService
from app.services.permission_service import PermissionService

ACTIVE = ("TODO", "IN_PROGRESS", "OVERDUE")
PRIORITIES = ("LOW", "MEDIUM", "HIGH", "URGENT")


def _snap(t: Task) -> dict:
    return {"status": t.status, "assignee_id": str(t.assignee_id) if t.assignee_id else None,
            "deadline": t.deadline.isoformat() if t.deadline else None, "title": t.title, "priority": t.priority}


class TaskService:
    @staticmethod
    async def _history(session, task: Task, user: User, action: str, old=None, new=None):
        session.add(TaskHistory(task_id=task.id, user_id=user.id, action=action, old_value=old, new_value=new))

    @staticmethod
    async def _assignee_in_group(session, group_id, assignee_id) -> None:
        ok = (await session.execute(select(GroupMember.id).where(
            GroupMember.group_id == group_id, GroupMember.user_id == assignee_id))).first()
        if not ok:
            raise UserNotRegistered()

    @classmethod
    async def create_task(cls, session: AsyncSession, group_id, creator: User, assignee_id, title: str,
                          deadline: datetime | None, priority: str = "MEDIUM", description: str | None = None,
                          now: datetime | None = None) -> Task:
        now = now or utcnow()
        title = (title or "").strip()
        if not title:
            raise InvalidInput("Название задачи не может быть пустым.")
        if priority not in PRIORITIES:
            raise InvalidInput("Неверный приоритет.")
        await PermissionService.get_membership(session, group_id, creator.id)
        await cls._assignee_in_group(session, group_id, assignee_id)
        if deadline is not None and deadline <= now:
            raise DeadlineInPast()
        task = Task(group_id=group_id, creator_id=creator.id, assignee_id=assignee_id, title=title[:255],
                    description=description, status="TODO", priority=priority, deadline=deadline)
        session.add(task)
        await session.flush()
        await cls._history(session, task, creator, "CREATED", None, _snap(task))
        await NotificationService.schedule_for_task(session, task, now)
        return task

    @classmethod
    async def get_task(cls, session, task_id, user: User) -> Task:
        task, _ = await PermissionService.load_task(session, task_id, user)
        return task

    @classmethod
    async def complete(cls, session: AsyncSession, task_id, actor: User, now: datetime | None = None) -> Task:
        now = now or utcnow()
        task, member = await PermissionService.load_task(session, task_id, actor)
        if task.status == "DONE":
            raise TaskAlreadyDone()
        if task.status == "CANCELLED":
            raise TaskCancelled()
        PermissionService.ensure_can_complete(task, member, actor)
        old = _snap(task)
        task.status, task.completed_at = "DONE", now
        await NotificationService.cancel_pending(session, task.id)
        await cls._history(session, task, actor, "COMPLETED", old, _snap(task))
        await session.flush()
        return task

    @classmethod
    async def cancel(cls, session: AsyncSession, task_id, actor: User) -> Task:
        task, member = await PermissionService.load_task(session, task_id, actor)
        if task.status == "CANCELLED":
            raise TaskCancelled()
        if task.status == "DONE":
            raise TaskAlreadyDone()
        PermissionService.ensure_manager(task, member, actor)
        old = _snap(task)
        task.status = "CANCELLED"
        await NotificationService.cancel_pending(session, task.id)
        await cls._history(session, task, actor, "CANCELLED", old, _snap(task))
        await session.flush()
        return task

    @classmethod
    async def assign(cls, session: AsyncSession, task_id, actor: User, new_assignee_id,
                     now: datetime | None = None) -> Task:
        now = now or utcnow()
        task, member = await PermissionService.load_task(session, task_id, actor)
        if task.status == "DONE":
            raise TaskAlreadyDone()
        if task.status == "CANCELLED":
            raise TaskCancelled()
        PermissionService.ensure_manager(task, member, actor)
        await cls._assignee_in_group(session, task.group_id, new_assignee_id)
        old = _snap(task)
        task.assignee_id = new_assignee_id
        await NotificationService.cancel_pending(session, task.id)
        await NotificationService.schedule_for_task(session, task, now)
        await cls._history(session, task, actor, "ASSIGNED", old, _snap(task))
        await session.flush()
        return task

    @classmethod
    async def set_deadline(cls, session: AsyncSession, task_id, actor: User, deadline: datetime,
                           now: datetime | None = None) -> Task:
        now = now or utcnow()
        task, member = await PermissionService.load_task(session, task_id, actor)
        if task.status == "DONE":
            raise TaskAlreadyDone()
        if task.status == "CANCELLED":
            raise TaskCancelled()
        PermissionService.ensure_manager(task, member, actor)
        if deadline <= now:
            raise DeadlineInPast()
        old = _snap(task)
        task.deadline = deadline
        if task.status == "OVERDUE":
            task.status = "TODO"
        await NotificationService.reset_deadline_notifications(session, task.id)
        await NotificationService.schedule_for_task(session, task, now)
        await cls._history(session, task, actor, "DEADLINE_CHANGED", old, _snap(task))
        await session.flush()
        return task

    @classmethod
    async def update_fields(cls, session: AsyncSession, task_id, actor: User, title=None, description=None,
                            priority=None, status=None) -> Task:
        task, member = await PermissionService.load_task(session, task_id, actor)
        if task.status in ("DONE", "CANCELLED"):
            raise TaskAlreadyDone() if task.status == "DONE" else TaskCancelled()
        PermissionService.ensure_can_complete(task, member, actor)  # assignee or manager
        old = _snap(task)
        if title is not None:
            if not title.strip():
                raise InvalidInput("Название задачи не может быть пустым.")
            PermissionService.ensure_manager(task, member, actor)
            task.title = title.strip()[:255]
        if description is not None:
            PermissionService.ensure_manager(task, member, actor)
            task.description = description
        if priority is not None:
            if priority not in PRIORITIES:
                raise InvalidInput("Неверный приоритет.")
            PermissionService.ensure_manager(task, member, actor)
            task.priority = priority
        if status is not None:
            if status not in ("TODO", "IN_PROGRESS"):
                raise InvalidInput("Статус можно сменить только на TODO или IN_PROGRESS.")
            task.status = status
        await cls._history(session, task, actor, "UPDATED", old, _snap(task))
        await session.flush()
        return task

    @staticmethod
    async def list_group_tasks(session: AsyncSession, group_id, statuses=None, assignee_id=None) -> list[Task]:
        q = select(Task).where(Task.group_id == group_id)
        if statuses:
            q = q.where(Task.status.in_(statuses))
        if assignee_id:
            q = q.where(Task.assignee_id == assignee_id)
        q = q.order_by(Task.deadline.is_(None), Task.deadline)
        return list((await session.execute(q)).scalars())

    @staticmethod
    async def list_user_tasks(session: AsyncSession, user: User, group_id=None) -> list[Task]:
        """Only tasks of groups where the user is a member."""
        q = (select(Task).join(GroupMember, and_(GroupMember.group_id == Task.group_id,
                                                 GroupMember.user_id == user.id))
             .where(Task.assignee_id == user.id))
        if group_id:
            q = q.where(Task.group_id == group_id)
        q = q.order_by(Task.deadline.is_(None), Task.deadline)
        return list((await session.execute(q)).scalars())

    @staticmethod
    async def resolve_ref(session: AsyncSession, ref: str, user: User):
        """Resolve '#ab12cd34' (uuid prefix) among tasks of the user's groups only."""
        ref = ref.strip().lstrip("#").lower()
        if len(ref) < 4 or not all(c in "0123456789abcdef-" for c in ref):
            raise TaskNotFound()
        rows = (await session.execute(
            select(Task.id).join(GroupMember, and_(GroupMember.group_id == Task.group_id,
                                                   GroupMember.user_id == user.id))
            .where(cast(Task.id, String).like(ref + "%")).limit(2))).scalars().all()
        if not rows:
            raise TaskNotFound()
        if len(rows) > 1:
            raise InvalidInput("Несколько задач подходят под этот номер, укажите больше символов.")
        return rows[0]

    @staticmethod
    async def mark_overdue(session: AsyncSession, now: datetime | None = None) -> list:
        now = now or utcnow()
        ids = list((await session.execute(select(Task.id).where(
            Task.status.in_(("TODO", "IN_PROGRESS")), Task.deadline.is_not(None), Task.deadline < now))).scalars())
        if ids:
            await session.execute(update(Task).where(Task.id.in_(ids)).values(status="OVERDUE"))
        return ids

    @staticmethod
    async def group_stats(session: AsyncSession, group_id, now: datetime | None = None) -> dict:
        now = now or utcnow()
        tasks = await TaskService.list_group_tasks(session, group_id)
        week = now - timedelta(days=7)
        end_day = now + timedelta(hours=24)
        return {
            "active": sum(t.status in ("TODO", "IN_PROGRESS") for t in tasks),
            "today": sum(t.status in ("TODO", "IN_PROGRESS") and t.deadline is not None and t.deadline <= end_day
                         for t in tasks),
            "overdue": sum(t.status == "OVERDUE" for t in tasks),
            "done_week": sum(t.status == "DONE" and t.completed_at is not None and t.completed_at >= week
                             for t in tasks),
        }
