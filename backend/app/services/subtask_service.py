from datetime import datetime
from sqlalchemy import Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.errors import InvalidInput, TaskAlreadyDone, TaskCancelled, TaskNotFound
from app.core.timeutils import utcnow
from app.database.models import Subtask, Task, User
from app.services.permission_service import PermissionService

MAX_SUBTASKS = 50


class SubtaskService:
    @staticmethod
    async def list(session: AsyncSession, task_id, user: User) -> tuple[Task, list[Subtask]]:
        task, _ = await PermissionService.load_task(session, task_id, user)
        rows = (await session.execute(select(Subtask).where(Subtask.task_id == task.id)
                                      .order_by(Subtask.position, Subtask.created_at))).scalars().all()
        return task, list(rows)

    @staticmethod
    async def _writable(session, task_id, user):
        task, member = await PermissionService.load_task(session, task_id, user)
        if task.status == "DONE":
            raise TaskAlreadyDone()
        if task.status == "CANCELLED":
            raise TaskCancelled()
        PermissionService.ensure_can_complete(task, member, user)  # assignee or manager
        return task

    @classmethod
    async def add(cls, session: AsyncSession, task_id, user: User, title: str) -> Subtask:
        task = await cls._writable(session, task_id, user)
        title = (title or "").strip()
        if not title:
            raise InvalidInput("Пункт не может быть пустым.")
        count = (await session.execute(select(func.count()).select_from(Subtask)
                                       .where(Subtask.task_id == task.id))).scalar_one()
        if count >= MAX_SUBTASKS:
            raise InvalidInput(f"Не больше {MAX_SUBTASKS} пунктов в одной задаче.")
        sub = Subtask(task_id=task.id, title=title[:255], done=False, position=count)
        session.add(sub)
        await session.flush()
        return sub

    @classmethod
    async def _get(cls, session, task, subtask_id) -> Subtask:
        sub = await session.get(Subtask, subtask_id)
        if sub is None or sub.task_id != task.id:
            raise TaskNotFound("Пункт не найден.")
        return sub

    @classmethod
    async def update(cls, session: AsyncSession, task_id, subtask_id, user: User, done: bool | None = None,
                     title: str | None = None, now: datetime | None = None) -> Subtask:
        task = await cls._writable(session, task_id, user)
        sub = await cls._get(session, task, subtask_id)
        if title is not None:
            if not title.strip():
                raise InvalidInput("Пункт не может быть пустым.")
            sub.title = title.strip()[:255]
        if done is not None and done != sub.done:
            sub.done = done
            sub.done_at = (now or utcnow()) if done else None
        await session.flush()
        return sub

    @classmethod
    async def delete(cls, session: AsyncSession, task_id, subtask_id, user: User) -> None:
        task = await cls._writable(session, task_id, user)
        await session.delete(await cls._get(session, task, subtask_id))
        await session.flush()

    @staticmethod
    async def counts(session: AsyncSession, task_ids) -> dict:
        """{task_id: (total, done)} in one query (used for the '2/5' badge in task lists)."""
        if not task_ids:
            return {}
        rows = await session.execute(
            select(Subtask.task_id, func.count(), func.sum(cast(Subtask.done, Integer)))
            .where(Subtask.task_id.in_(list(task_ids))).group_by(Subtask.task_id))
        return {tid: (int(total), int(done or 0)) for tid, total, done in rows.all()}
