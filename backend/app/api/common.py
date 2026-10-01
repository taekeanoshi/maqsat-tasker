from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.timeutils import get_zone
from app.database.models import GroupMember, Task, User
from app.schemas.task import TaskOut, UserOut
from app.services.permission_service import PermissionService
from app.services.subtask_service import SubtaskService


def normalize_deadline(dt: datetime, tz_name: str) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=get_zone(tz_name))
    return dt.astimezone(timezone.utc)


async def tasks_out(session: AsyncSession, tasks: list[Task], user: User, member: GroupMember) -> list[TaskOut]:
    ids = {t.creator_id for t in tasks} | {t.assignee_id for t in tasks if t.assignee_id}
    users = {}
    if ids:
        users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(ids)))).scalars()}
    counts = await SubtaskService.counts(session, [t.id for t in tasks])
    out = []
    for t in tasks:
        total, done = counts.get(t.id, (0, 0))
        open_ = t.status not in ("DONE", "CANCELLED")
        mgr = PermissionService.is_manager(t, member, user)
        out.append(TaskOut(
            id=t.id, short_id=str(t.id).replace("-", "")[:8], group_id=t.group_id, title=t.title,
            description=t.description, status=t.status, priority=t.priority, deadline=t.deadline,
            completed_at=t.completed_at, created_at=t.created_at,
            creator=UserOut.model_validate(users[t.creator_id]) if t.creator_id in users else None,
            assignee=UserOut.model_validate(users[t.assignee_id]) if t.assignee_id in users else None,
            can_complete=open_ and (t.assignee_id == user.id or mgr), can_manage=open_ and mgr,
            subtasks_total=total, subtasks_done=done))
    return out
