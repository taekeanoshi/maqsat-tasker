from datetime import datetime
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import Task


async def search_tasks(session: AsyncSession, group_id, statuses=None, assignee_id=None, priority=None,
                       q: str | None = None, due_from: datetime | None = None, due_to: datetime | None = None,
                       limit: int = 100, offset: int = 0) -> list[Task]:
    stmt = select(Task).where(Task.group_id == group_id)
    if statuses:
        stmt = stmt.where(Task.status.in_(statuses))
    if assignee_id:
        stmt = stmt.where(Task.assignee_id == assignee_id)
    if priority:
        stmt = stmt.where(Task.priority == priority)
    if q:
        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(Task.title.ilike(f"%{esc}%", escape="\\"))
    if due_from:
        stmt = stmt.where(Task.deadline >= due_from)
    if due_to:
        stmt = stmt.where(Task.deadline <= due_to)
    stmt = stmt.order_by(Task.deadline.is_(None), Task.deadline, Task.created_at).limit(limit).offset(offset)
    return list((await session.execute(stmt)).scalars())
